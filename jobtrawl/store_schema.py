"""SQLite schema + one-shot migrations. Imported by Store on connect."""

import logging
import sqlite3

from jobtrawl.detect.skills import extract_skills, skill_text
from jobtrawl.models import detect_country, detect_language
from jobtrawl.textfmt import format_description

log = logging.getLogger("store.schema")
_BATCH_SIZE = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    dedup_hash      TEXT PRIMARY KEY,
    external_id     TEXT,
    source          TEXT NOT NULL,
    title           TEXT NOT NULL,
    company         TEXT,
    url             TEXT,
    description     TEXT,
    location        TEXT,
    remote_type     TEXT,
    job_type        TEXT,
    seniority       TEXT,
    salary_min      INTEGER,
    salary_max      INTEGER,
    salary_currency TEXT,
    visa_friendly   INTEGER,
    tags            TEXT,
    -- Comma-joined detect.skills vocabulary hits; tags stay as the board sent them.
    skills          TEXT,
    posted_at       TEXT,
    scraped_at      TEXT,
    needs_enrichment INTEGER DEFAULT 0,
    us_only         INTEGER DEFAULT 0,
    country         TEXT DEFAULT 'Unknown',
    language        TEXT DEFAULT 'en',
    status          TEXT DEFAULT 'new',
    notified_at     TEXT,
    score           INTEGER,
    score_reason    TEXT,
    scored_at       TEXT,
    -- ATS board slug the row came from; lets a run tell "closed" (gone from
    -- a board that answered) from "unknown" (board failed this run).
    board           TEXT,
    first_run       INTEGER,
    last_seen_run   INTEGER,
    last_seen_at    TEXT,
    gone_run        INTEGER,
    repost_count    INTEGER DEFAULT 0,
    closed_at       TEXT,
    checked_at      TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    seen            INTEGER DEFAULT 0,
    new             INTEGER DEFAULT 0,
    gone            INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS run_sources (
    run_id          INTEGER NOT NULL,
    source          TEXT NOT NULL,
    jobs            INTEGER NOT NULL,
    error           TEXT,
    warnings        TEXT,
    seconds         REAL,
    PRIMARY KEY (run_id, source)
);
-- Hashes the pipeline saw and deliberately did not store (non-kept language
-- found only after a detail fetch). Lets the next run skip them instead of
-- paying for the same detail request again. Pruned with the age filter.
CREATE TABLE IF NOT EXISTS rejected (
    dedup_hash      TEXT PRIMARY KEY,
    reason          TEXT,
    seen_at         TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_scored_at ON jobs(scored_at);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
CREATE INDEX IF NOT EXISTS idx_jobs_sort ON jobs(score, posted_at, scraped_at);
"""

COLUMNS = [
    "dedup_hash",
    "external_id",
    "source",
    "title",
    "company",
    "url",
    "description",
    "location",
    "remote_type",
    "job_type",
    "seniority",
    "salary_min",
    "salary_max",
    "salary_currency",
    "tags",
    "skills",
    "posted_at",
    "scraped_at",
    "needs_enrichment",
    "us_only",
    "country",
    "language",
    "board",
]

_LIFECYCLE = {
    "board": "TEXT",
    "first_run": "INTEGER",
    "last_seen_run": "INTEGER",
    "last_seen_at": "TEXT",
    "gone_run": "INTEGER",
    "repost_count": "INTEGER DEFAULT 0",
    "closed_at": "TEXT",
    "checked_at": "TEXT",
}


def migrate(conn: sqlite3.Connection) -> None:
    """Idempotent schema migrations for existing DBs."""
    existing = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    if "us_only" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN us_only INTEGER DEFAULT 0")
        log.info("migrated: added jobs.us_only")
    if "score" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN score INTEGER")
        conn.execute("ALTER TABLE jobs ADD COLUMN score_reason TEXT")
        conn.execute("ALTER TABLE jobs ADD COLUMN scored_at TEXT")
        log.info("migrated: added jobs.score/score_reason/scored_at")
    if "country" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN country TEXT DEFAULT 'Unknown'")
        log.info("migrated: added jobs.country")
        _backfill(conn, "country", "location", lambda r: detect_country(r["location"] or ""))
    if "language" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN language TEXT DEFAULT 'en'")
        log.info("migrated: added jobs.language")
        _backfill(
            conn, "language", "title, description", lambda r: detect_language(r["title"] or "", r["description"] or "")
        )
    for col, decl in _LIFECYCLE.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {decl}")
    for col in ("us_only", "score", "country", "language", "scored_at", "last_seen_run", "first_run", "gone_run"):
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_jobs_{col} ON jobs({col})")
    if "skills" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN skills TEXT")
        log.info("migrated: added jobs.skills")
    _backfill_skills(conn)
    _ensure_fts(conn)
    _reformat_descriptions(conn)


def _backfill_skills(conn: sqlite3.Connection) -> None:
    """Fill skills on rows that have none yet (NULL; a row with no hits holds '').
    note: vocabulary changes do not reach old rows; to redo them, set skills = NULL."""
    rows = conn.execute("SELECT rowid, title, tags, description FROM jobs WHERE skills IS NULL").fetchall()
    if not rows:
        return
    conn.executemany(
        "UPDATE jobs SET skills = ? WHERE rowid = ?",
        [(",".join(extract_skills(r[1] or "", skill_text((r[2] or "").split(",")), r[3] or "")), r[0]) for r in rows],
    )
    log.info("migrated: detected skills on %d rows", len(rows))


# Bump when format_description changes so stored rows are rewritten once.
_DESCRIPTION_FORMAT = 1


def _reformat_descriptions(conn: sqlite3.Connection) -> None:
    """Rewrite stored descriptions with the current formatter, once per format version."""
    if conn.execute("PRAGMA user_version").fetchone()[0] >= _DESCRIPTION_FORMAT:
        return
    rows = conn.execute("SELECT rowid, description FROM jobs WHERE description != ''").fetchall()
    updates = [(new, r[0]) for r in rows if (new := format_description(r[1])) != r[1]]
    conn.executemany("UPDATE jobs SET description = ? WHERE rowid = ?", updates)
    conn.execute(f"PRAGMA user_version = {_DESCRIPTION_FORMAT}")
    log.info("migrated: reformatted %d descriptions", len(updates))


# External-content FTS5 index over jobs; triggers keep it in step with the table.
_FTS = """
CREATE VIRTUAL TABLE jobs_fts USING fts5(
    title, company, tags, description,
    content='jobs', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER jobs_fts_ai AFTER INSERT ON jobs BEGIN
    INSERT INTO jobs_fts(rowid, title, company, tags, description)
    VALUES (new.rowid, new.title, new.company, new.tags, new.description);
END;
CREATE TRIGGER jobs_fts_ad AFTER DELETE ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, title, company, tags, description)
    VALUES ('delete', old.rowid, old.title, old.company, old.tags, old.description);
END;
CREATE TRIGGER jobs_fts_au AFTER UPDATE OF title, company, tags, description ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, title, company, tags, description)
    VALUES ('delete', old.rowid, old.title, old.company, old.tags, old.description);
    INSERT INTO jobs_fts(rowid, title, company, tags, description)
    VALUES (new.rowid, new.title, new.company, new.tags, new.description);
END;
"""


def _ensure_fts(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'jobs_fts'").fetchone():
        return
    conn.executescript(_FTS)
    conn.execute("INSERT INTO jobs_fts(jobs_fts) VALUES ('rebuild')")
    conn.commit()
    log.info("migrated: built jobs_fts")


def _backfill(conn: sqlite3.Connection, column: str, source_cols: str, fn) -> int:
    total = 0
    offset = 0
    while True:
        rows = conn.execute(
            f"SELECT dedup_hash, {source_cols} FROM jobs LIMIT ? OFFSET ?",
            (_BATCH_SIZE, offset),
        ).fetchall()
        if not rows:
            break
        updates = [(fn(r), r["dedup_hash"]) for r in rows]
        conn.executemany(f"UPDATE jobs SET {column} = ? WHERE dedup_hash = ?", updates)
        conn.commit()
        total += len(updates)
        offset += _BATCH_SIZE
    log.info("backfilled %s for %d rows", column, total)
    return total
