"""Read side of the store: search, job detail, stats, run diff and source
health. The CLI, the HTTP API and the MCP server all go through here."""

import re
import sqlite3
from datetime import UTC, datetime
from statistics import median

from jobtrawl.detect.country import _COUNTRY_NAMES

# A posting still listed this long after its posted date is a ghost-job signal.
LONG_OPEN_DAYS = 45

_LIST_COLS = (
    "dedup_hash, title, company, url, source, location, country, remote_type, "
    "salary_min, salary_max, salary_currency, tags, skills, posted_at, scraped_at, last_seen_at, "
    "closed_at, score, score_reason, repost_count, first_run"
)
_SORTS = {
    "new": "COALESCE(posted_at, scraped_at) DESC",
    "score": "score IS NULL, score DESC, COALESCE(posted_at, scraped_at) DESC",
}
# Column weights for bm25 (title, company, tags, description): a word in the
# title says far more about the job than the same word deep in the description.
_RANK = "bm25(jobs_fts, 10.0, 6.0, 4.0, 1.0)"
_WORD_RE = re.compile(r"\w+")


def fts_query(q: str) -> str:
    """Every word must match as a whole word; words of 4+ letters also as a prefix.

    "rust" finds "Rust" and "Rustacean", never "trust"; "ai" and "go" stay exact
    so they skip "aim" and "google".
    """
    return " ".join(f'"{word}"*' if len(word) >= 4 else f'"{word}"' for word in _WORD_RE.findall(q))


_LONG_OPEN_SQL = (
    f"julianday(COALESCE(last_seen_at, scraped_at)) - julianday(COALESCE(posted_at, scraped_at)) >= {LONG_OPEN_DAYS}"
)


def connect(db_path: str) -> sqlite3.Connection:
    """Open the DB (creating and migrating it if needed) with dict-like rows."""
    from jobtrawl.store import Store

    return Store(db_path).conn


def latest_run(conn: sqlite3.Connection) -> dict | None:
    r = conn.execute(
        "SELECT id, started_at, finished_at, new, seen, gone FROM runs "
        "WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return dict(r) if r else None


def ghost_signals(row) -> list[str]:
    """Reasons to doubt a posting is a real, open vacancy."""
    out = []
    if row["closed_at"]:
        out.append("closed")
    if row["repost_count"]:
        out.append("reposted")
    posted = _dt(row["posted_at"]) or _dt(row["scraped_at"])
    last = _dt(row["last_seen_at"]) or _dt(row["scraped_at"])
    if posted and last and (last - posted).days >= LONG_OPEN_DAYS:
        out.append("long_open")
    if row["salary_min"] is None and row["salary_max"] is None:
        out.append("no_salary")
    return out


def job_dict(row, latest_run_id: int | None, with_description: bool = False) -> dict:
    d = {
        "id": row["dedup_hash"],
        "title": row["title"],
        "company": row["company"],
        "url": row["url"],
        "source": row["source"],
        "location": row["location"],
        "country": row["country"],
        "remote_type": row["remote_type"] or "unknown",
        "salary_min": row["salary_min"],
        "salary_max": row["salary_max"],
        "salary_currency": row["salary_currency"],
        "tags": [t for t in (row["tags"] or "").split(",") if t],
        "skills": [s for s in (row["skills"] or "").split(",") if s],
        "posted_at": row["posted_at"],
        "first_seen_at": row["scraped_at"],
        "last_seen_at": row["last_seen_at"],
        "closed_at": row["closed_at"],
        "score": row["score"],
        "score_reason": row["score_reason"],
        "ghost": ghost_signals(row),
        "is_new": latest_run_id is not None and row["first_run"] == latest_run_id,
    }
    if with_description:
        d["description"] = row["description"]
    return d


def search_jobs(
    conn: sqlite3.Connection,
    *,
    q: str = "",
    country: str = "",
    remote: str = "",
    source: str = "",
    skill: str = "",
    days: int = 0,
    min_score: int | None = None,
    hide_ghost: bool = False,
    include_closed: bool = False,
    new_only: bool = False,
    sort: str = "",
    limit: int | None = 50,
    offset: int = 0,
    with_description: bool = False,
) -> tuple[int, list[dict]]:
    where, params = ["1=1"], []
    match = fts_query(q)
    if match:
        where.append("jobs.rowid IN (SELECT rowid FROM jobs_fts WHERE jobs_fts MATCH ?)")
        params.append(match)
    if country:
        # Stored values are names ("Germany"); accept codes and aliases too.
        where.append("country = ? COLLATE NOCASE")
        params.append(_COUNTRY_NAMES.get(country.strip().lower(), country.strip()))
    if remote:
        where.append("remote_type = ?")
        params.append(remote)
    if source:
        where.append("(source = ? OR source LIKE ?)")
        params += [source, f"{source}:%"]
    if skill:
        # Whole entry of the comma-joined list, so "Java" does not match "JavaScript".
        where.append("instr(',' || lower(skills) || ',', ',' || lower(?) || ',') > 0")
        params.append(skill.strip())
    if days:
        where.append("COALESCE(posted_at, scraped_at) >= datetime('now', ?)")
        params.append(f"-{int(days)} days")
    if min_score is not None:
        where.append("score >= ?")
        params.append(min_score)
    if not include_closed:
        where.append("closed_at IS NULL")
    if hide_ghost:
        where.append(f"repost_count = 0 AND NOT ({_LONG_OPEN_SQL})")
    run = latest_run(conn)
    if new_only:
        where.append("first_run = ?")
        params.append(run["id"] if run else -1)
    sql_where = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) FROM jobs WHERE {sql_where}", params).fetchone()[0]
    cols = _LIST_COLS + (", description" if with_description else "")
    page = "" if limit is None else f" LIMIT {int(limit)} OFFSET {int(offset)}"
    if match and sort in ("", "relevance"):
        rows = conn.execute(
            f"SELECT {cols} FROM jobs JOIN (SELECT rowid AS hit, {_RANK} AS rank FROM jobs_fts "
            f"WHERE jobs_fts MATCH ?) ON hit = jobs.rowid WHERE {sql_where} "
            f"ORDER BY rank, {_SORTS['new']}{page}",
            [match, *params],
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT {cols} FROM jobs WHERE {sql_where} ORDER BY {_SORTS.get(sort, _SORTS['new'])}{page}",
            params,
        ).fetchall()
    run_id = run["id"] if run else None
    return total, [job_dict(r, run_id, with_description) for r in rows]


def get_job(conn: sqlite3.Connection, job_id: str) -> dict | None:
    r = conn.execute(f"SELECT {_LIST_COLS}, description FROM jobs WHERE dedup_hash = ?", (job_id,)).fetchone()
    if r is None:
        return None
    run = latest_run(conn)
    return job_dict(r, run["id"] if run else None, with_description=True)


def stats(conn: sqlite3.Connection) -> dict:
    def facet(col: str) -> list[dict]:
        return [
            {"value": v, "count": n}
            for v, n in conn.execute(
                f"SELECT {col}, COUNT(*) n FROM jobs WHERE closed_at IS NULL AND {col} IS NOT NULL "
                f"GROUP BY 1 ORDER BY n DESC"
            )
        ]

    sources = facet("CASE WHEN instr(source, ':') THEN substr(source, 1, instr(source, ':') - 1) ELSE source END")
    return {
        "total_open": conn.execute("SELECT COUNT(*) FROM jobs WHERE closed_at IS NULL").fetchone()[0],
        "sources": len(sources),
        "last_run": latest_run(conn),
        "countries": facet("country"),
        "source_names": sources,
    }


def diff(conn: sqlite3.Connection, run_id: int | None = None) -> dict:
    """Jobs first stored by a run, and jobs it found gone (latest run by default)."""
    run = (
        latest_run(conn)
        if run_id is None
        else (
            dict(r)
            if (
                r := conn.execute(
                    "SELECT id, started_at, finished_at, new, seen, gone FROM runs WHERE id = ?", (run_id,)
                ).fetchone()
            )
            else None
        )
    )
    if run is None:
        return {"run": None, "new": [], "gone": []}
    latest = latest_run(conn)
    latest_id = latest["id"] if latest else None

    def rows(col: str) -> list[dict]:
        return [
            job_dict(r, latest_id)
            for r in conn.execute(
                f"SELECT {_LIST_COLS} FROM jobs WHERE {col} = ? ORDER BY company, title", (run["id"],)
            )
        ]

    return {"run": run, "new": rows("first_run"), "gone": rows("gone_run")}


def source_health(conn: sqlite3.Connection, runs: int = 10) -> dict:
    """Per-source status over the last `runs` runs.

    failing  — the latest run raised an error;
    empty    — returned nothing although it usually returns jobs;
    degraded — returned under a third of its usual count, or some boards failed;
    ok       — otherwise.
    """
    recent = [
        dict(r)
        for r in conn.execute(
            "SELECT id, started_at, finished_at, new, seen, gone FROM runs "
            "WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT ?",
            (runs,),
        )
    ][::-1]
    if not recent:
        return {"runs": [], "sources": []}
    ids = [r["id"] for r in recent]
    history: dict[str, dict[int, sqlite3.Row]] = {}
    for r in conn.execute(f"SELECT * FROM run_sources WHERE run_id IN ({', '.join('?' * len(ids))})", ids):
        history.setdefault(r["source"], {})[r["run_id"]] = r
    out = []
    for source, by_run in sorted(history.items()):
        if ids[-1] not in by_run:
            continue  # disabled or removed since: its old error is no longer news
        counts = [by_run[i]["jobs"] for i in ids if i in by_run]
        last = by_run[max(by_run)]
        earlier = [c for c in counts[:-1] if c > 0]
        typical = int(median(earlier)) if earlier else last["jobs"]
        if last["error"]:
            status = "failing"
        elif last["jobs"] == 0 and typical > 0:
            status = "empty"
        elif last["warnings"] or (typical and last["jobs"] < typical / 3):
            status = "degraded"
        else:
            status = "ok"
        out.append(
            {
                "source": source,
                "status": status,
                "last_count": last["jobs"],
                "typical_count": typical,
                "history": counts,
                "last_error": last["error"] or last["warnings"],
                "seconds": last["seconds"],
            }
        )
    order = {"failing": 0, "empty": 1, "degraded": 2, "ok": 3}
    out.sort(key=lambda s: (order[s["status"]], s["source"]))
    return {"runs": recent, "sources": out}


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
