"""SQLite persistence: dedup-aware upsert + unsent-job queries."""

import logging
import os
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from jobtrawl.models import NormalizedJob, detect_job_country, detect_us_only
from jobtrawl.store_schema import COLUMNS, SCHEMA, migrate

log = logging.getLogger("store")

_BATCH_SIZE = 500
# A known posting whose posted date jumps forward by this much was reposted.
_REPOST_GAP = timedelta(days=7)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _aware(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class Store:
    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        migrate(self.conn)
        self.conn.commit()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def delete_stale(self, max_age_days: int) -> int:
        # ATS rows age from when they closed or were last listed, not from posting:
        # the age filter keeps long-open ATS postings, so pruning must too.
        cur = self.conn.execute(
            "DELETE FROM jobs WHERE CASE WHEN source LIKE 'ats:%' THEN COALESCE(closed_at, last_seen_at, scraped_at) "
            "ELSE COALESCE(posted_at, scraped_at) END < datetime('now', ?)",
            (f"-{int(max_age_days)} days",),
        )
        self.conn.execute("DELETE FROM rejected WHERE seen_at < datetime('now', ?)", (f"-{int(max_age_days)} days",))
        self.conn.commit()
        return cur.rowcount

    def redetect_regions(self) -> int:
        """Re-run country / us_only detection on stored rows, so detector fixes
        reach rows inserted before them. Returns the number of rows changed."""
        updates = []
        for r in self.conn.execute("SELECT dedup_hash, title, location, description, country, us_only FROM jobs"):
            country = detect_job_country(r["title"], r["location"], r["description"])
            us_only = int(detect_us_only(r["title"], r["location"], r["description"]))
            if us_only and country in ("Worldwide", "Unknown"):
                country = "USA"
            if country != r["country"] or us_only != r["us_only"]:
                updates.append((country, us_only, r["dedup_hash"]))
        if updates:
            self.conn.executemany("UPDATE jobs SET country = ?, us_only = ? WHERE dedup_hash = ?", updates)
            self.conn.commit()
        return len(updates)

    def existing_hashes(self, hashes: Iterable[str]) -> set[str]:
        """Subset of `hashes` already stored or already rejected — lets the
        pipeline spend detail fetches only on rows it is about to insert."""
        return self._select_hashes(
            "SELECT dedup_hash FROM jobs WHERE dedup_hash IN ({marks}) "
            "UNION SELECT dedup_hash FROM rejected WHERE dedup_hash IN ({marks})",
            hashes,
            copies=2,
        )

    def without_description(self, hashes: Iterable[str]) -> set[str]:
        """Subset of `hashes` stored with an empty description: rows whose detail
        fetch was skipped by the per-run cap or a rate limit, to retry later."""
        return self._select_hashes(
            "SELECT dedup_hash FROM jobs WHERE dedup_hash IN ({marks}) AND COALESCE(description, '') = ''",
            hashes,
        )

    def fill_details(self, jobs: Iterable[NormalizedJob]) -> int:
        """Write fetched details onto stored rows that still lack a description."""
        rows = [job.to_row() for job in jobs if job.description]
        if not rows:
            return 0
        cur = self.conn.executemany(
            "UPDATE jobs SET description = :description, "
            "remote_type = CASE WHEN remote_type = 'unknown' THEN :remote_type ELSE remote_type END, "
            "posted_at = COALESCE(posted_at, :posted_at) "
            "WHERE dedup_hash = :dedup_hash AND COALESCE(description, '') = ''",
            rows,
        )
        self.conn.commit()
        return cur.rowcount

    def _select_hashes(self, sql: str, hashes: Iterable[str], copies: int = 1) -> set[str]:
        wanted = list(set(hashes))
        found: set[str] = set()
        for i in range(0, len(wanted), _BATCH_SIZE):
            chunk = wanted[i : i + _BATCH_SIZE]
            marks = ", ".join("?" * len(chunk))
            found.update(r[0] for r in self.conn.execute(sql.format(marks=marks), chunk * copies))
        return found

    def remember_rejected(self, hashes: Iterable[str], reason: str) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO rejected (dedup_hash, reason) VALUES (?, ?)",
            [(h, reason) for h in hashes],
        )
        self.conn.commit()

    def upsert_many(self, jobs: Iterable[NormalizedJob], run_id: int | None = None) -> int:
        now = _now()
        rows = []
        for job in jobs:
            row = job.to_row()
            row["needs_enrichment"] = int(row["needs_enrichment"])
            row["us_only"] = int(row["us_only"])
            rows.append(
                {**{c: row.get(c) for c in COLUMNS}, "first_run": run_id, "last_seen_run": run_id, "last_seen_at": now}
            )
        if not rows:
            return 0
        cols = [*COLUMNS, "first_run", "last_seen_run", "last_seen_at"]
        cur = self.conn.executemany(
            f"INSERT OR IGNORE INTO jobs ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})",
            rows,
        )
        self.conn.commit()
        return cur.rowcount

    # run lifecycle

    def start_run(self) -> int:
        cur = self.conn.execute("INSERT INTO runs (started_at) VALUES (?)", (_now(),))
        self.conn.commit()
        return int(cur.lastrowid)

    def record_source(
        self, run_id: int, source: str, jobs: int, error: str | None, warnings: list[str], seconds: float
    ) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO run_sources (run_id, source, jobs, error, warnings, seconds) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, source, jobs, error, "\n".join(warnings) or None, round(seconds, 2)),
        )
        self.conn.commit()

    def finish_run(self, run_id: int, seen: int, new: int, gone: int) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = ?, seen = ?, new = ?, gone = ? WHERE id = ?",
            (_now(), seen, new, gone, run_id),
        )
        self.conn.commit()

    def mark_seen(self, jobs: Iterable[NormalizedJob], run_id: int) -> int:
        """Stamp stored rows that this run saw again. A row counts as reposted
        when it comes back after being closed, or when its posted date jumps
        forward by a week or more. Returns the number of reposts."""
        by_hash = {j.dedup_hash: j for j in jobs}
        hashes = list(by_hash)
        now = _now()
        seen, reposts = [], []
        for i in range(0, len(hashes), _BATCH_SIZE):
            chunk = hashes[i : i + _BATCH_SIZE]
            rows = self.conn.execute(
                f"SELECT dedup_hash, posted_at, closed_at FROM jobs "
                f"WHERE dedup_hash IN ({', '.join('?' * len(chunk))})",
                chunk,
            ).fetchall()
            for r in rows:
                seen.append((run_id, now, r["dedup_hash"]))
                old = _aware(r["posted_at"])
                new_dt = by_hash[r["dedup_hash"]].posted_at
                new = new_dt if new_dt is None or new_dt.tzinfo else new_dt.replace(tzinfo=UTC)
                if r["closed_at"] or (old and new and new - old >= _REPOST_GAP):
                    reposts.append(((new or old).isoformat() if (new or old) else None, r["dedup_hash"]))
        self.conn.executemany(
            "UPDATE jobs SET last_seen_run = ?, last_seen_at = ?, gone_run = NULL WHERE dedup_hash = ?", seen
        )
        self.conn.executemany(
            "UPDATE jobs SET repost_count = repost_count + 1, posted_at = COALESCE(?, posted_at), "
            "closed_at = NULL WHERE dedup_hash = ?",
            reposts,
        )
        self.conn.commit()
        return len(reposts)

    def mark_gone(self, run_id: int, ok_sources: set[str], ok_boards: set[tuple[str, str]]) -> int:
        """Flag rows seen last run but not this one. Only sources that answered
        count: a failed source says nothing about its postings. Rows missing
        from an ATS board that answered are closed (boards list every open
        posting); rows missing from a job board may just have scrolled out of
        its result window, so they are only marked gone."""
        prev = self.conn.execute(
            "SELECT MAX(id) FROM runs WHERE id < ? AND finished_at IS NOT NULL", (run_id,)
        ).fetchone()[0]
        if prev is None:
            return 0
        gone, closed = [], []
        for r in self.conn.execute(
            "SELECT dedup_hash, source, board FROM jobs WHERE last_seen_run = ? AND closed_at IS NULL", (prev,)
        ):
            if r["source"].startswith("ats:"):
                if (r["source"], r["board"]) in ok_boards:
                    gone.append(r["dedup_hash"])
                    closed.append(r["dedup_hash"])
            elif r["source"].split(":", 1)[0] in ok_sources:
                gone.append(r["dedup_hash"])
        now = _now()
        self.conn.executemany("UPDATE jobs SET gone_run = ? WHERE dedup_hash = ?", [(run_id, h) for h in gone])
        self.conn.executemany("UPDATE jobs SET closed_at = ? WHERE dedup_hash = ?", [(now, h) for h in closed])
        self.conn.commit()
        return len(gone)

    def mark_checked(self, results: Iterable[tuple[str, bool]]) -> None:
        """Store liveness results as (dedup_hash, is_open)."""
        now = _now()
        self.conn.executemany(
            "UPDATE jobs SET checked_at = ?, closed_at = CASE WHEN ? THEN NULL ELSE COALESCE(closed_at, ?) END "
            "WHERE dedup_hash = ?",
            [(now, int(is_open), now, h) for h, is_open in results],
        )
        self.conn.commit()

    def get_unnotified(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM jobs WHERE status = 'new' AND notified_at IS NULL ORDER BY scraped_at DESC LIMIT ?",
            (limit,),
        ).fetchall()

    def mark_notified(self, hashes: Iterable[str]) -> None:
        self.conn.executemany(
            "UPDATE jobs SET notified_at = datetime('now') WHERE dedup_hash = ?",
            [(h,) for h in hashes],
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
