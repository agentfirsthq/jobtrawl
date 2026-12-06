"""LLM scoring: profile-aware narrative scoring via any OpenAI-compatible endpoint.

Slow + rate-limited. Cheap pre-filter (us_only, non-tech) skips obvious mismatches.
"""

import logging
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from jobtrawl.llm import LLM, LLMError
from jobtrawl.scorer.prompts import AI_KEYWORDS_RE, SYSTEM_TEMPLATE, TECH_KEYWORDS_RE

log = logging.getLogger("scorer.llm")


def _profile_text(path: Path) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return (
        "EU-based AI/ML engineer targeting REMOTE roles at SMALL startups. "
        "Stack: Python, LLM, PyTorch. Strong dealbreaker: US-only."
    )


def _is_obviously_irrelevant(row: sqlite3.Row) -> tuple[bool, str]:
    if row["us_only"]:
        return True, "us_only"
    text = " ".join(filter(None, (row["title"], row["company"], row["tags"] or "", (row["description"] or "")[:400])))
    if not TECH_KEYWORDS_RE.search(text) and not AI_KEYWORDS_RE.search(text):
        return True, "non-technical"
    return False, ""


def _job_blob(row: sqlite3.Row) -> str:
    pieces = [
        f"Title: {row['title']}",
        f"Company: {row['company'] or '—'}",
        f"Source: {row['source']}",
        f"Location: {row['location'] or '—'} (remote: {row['remote_type']})",
    ]
    if row["salary_min"] or row["salary_max"]:
        pieces.append(f"Salary: {row['salary_min']}–{row['salary_max']}")
    if row["tags"]:
        pieces.append(f"Tags: {row['tags']}")
    desc = (row["description"] or "")[:1500]
    if desc:
        desc = re.sub(r"\s+", " ", desc).strip()
        pieces.append(f"Description: {desc}")
    return "\n".join(pieces)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _band(score: int) -> str:
    return "90+" if score >= 90 else "70-89" if score >= 70 else "40-69" if score >= 40 else "<40"


def score_jobs(db_path: str, profile_path: Path, *, limit: int = 100, rescore: bool = False) -> dict:
    """Score up to `limit` unscored jobs. Returns summary stats."""
    system = SYSTEM_TEMPLATE.format(profile=_profile_text(profile_path))
    llm = LLM()
    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row

        where = "WHERE scored_at IS NULL" if not rescore else "WHERE 1=1"
        rows = conn.execute(
            f"SELECT dedup_hash, source, title, company, location, remote_type, tags, "
            f"description, salary_min, salary_max, us_only, language FROM jobs {where} "
            f"ORDER BY COALESCE(posted_at, scraped_at) DESC LIMIT ?",
            (limit,),
        ).fetchall()

        stats = {
            "total": len(rows),
            "skipped": 0,
            "scored": 0,
            "failed": 0,
            "by_band": {"<40": 0, "40-69": 0, "70-89": 0, "90+": 0},
        }

        for row in rows:
            skip, why = _is_obviously_irrelevant(row)
            if skip:
                conn.execute(
                    "UPDATE jobs SET score = ?, score_reason = ?, scored_at = ? WHERE dedup_hash = ?",
                    (10, f"skipped: {why}", _now(), row["dedup_hash"]),
                )
                stats["skipped"] += 1
                continue
            if llm.exhausted:
                log.warning(
                    "LLM rate-limited %d times in a row — stopping, rest stays unscored", llm.rate_limited_streak
                )
                break
            try:
                # Prefill the JSON opener so small OSS models can't prepend prose.
                result = llm.chat_json(system, _job_blob(row), max_tokens=300, assistant_prefill='{"signals":')
                # The model returns 0-5; we store 0-100 so the rest of the
                # stack (DB column, frontend bands, sort order) keeps working.
                raw = int(result.get("score", 0))
                score = max(0, min(100, raw * 20))
                # Reason becomes "<signals> — <one-sentence reason>" so the
                # /jobs/* page surfaces both the facts and the verdict.
                signals = str(result.get("signals", "")).strip()
                rsn = str(result.get("reason", "")).strip()
                reason = (f"{signals} — {rsn}" if signals and rsn else rsn or signals)[:300]
            except (LLMError, ValueError, TypeError) as exc:
                log.warning("score failed for %s: %s", row["title"][:40], exc)
                stats["failed"] += 1
                continue
            conn.execute(
                "UPDATE jobs SET score = ?, score_reason = ?, scored_at = ? WHERE dedup_hash = ?",
                (score, reason, _now(), row["dedup_hash"]),
            )
            stats["scored"] += 1
            stats["by_band"][_band(score)] += 1
            if (stats["scored"] + stats["failed"]) % 25 == 0:
                conn.commit()
                log.info(
                    "progress: %d scored, %d failed, tokens in=%d out=%d",
                    stats["scored"],
                    stats["failed"],
                    llm.tokens_in,
                    llm.tokens_out,
                )

        conn.commit()
    finally:
        conn.close()
        llm.close()
    stats["tokens_in"] = llm.tokens_in
    stats["tokens_out"] = llm.tokens_out
    return stats
