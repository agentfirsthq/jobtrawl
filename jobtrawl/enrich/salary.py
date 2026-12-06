"""Salary regex extractor.

For boards that don't return salary_min/max in their API but do print it
into the description ("$80k - $120k", "Compensation: €100,000–€150,000",
"USD 200-300K", etc.), parse the description and backfill the columns.

Conservative by design — only match clear range patterns and require the
parsed amount to fall in a sensible band (10k–600k after normalisation).
A wrong salary on the public site is worse than a missing one.
"""

import logging
import re
import sqlite3
from typing import NamedTuple

log = logging.getLogger("enrich.salary")

_CURRENCY_MAP: dict[str, str] = {
    "$": "USD",
    "USD": "USD",
    "US$": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "CHF": "CHF",
    "CAD": "CAD",
    "AUD": "AUD",
    "PLN": "PLN",
    "ZŁ": "PLN",
    "ZL": "PLN",
    "SEK": "SEK",
    "NOK": "NOK",
    "DKK": "DKK",
    "INR": "INR",
    "₹": "INR",
}

# Strip HTML tags before parsing — descriptions often arrive as HTML.
_TAG_RE = re.compile(r"<[^>]+>")

# Reject when the surrounding context suggests it's not a real salary range:
# - funding round ("$5M Series A", "raised $20M")
# - product price ("starting at $99/mo")
# - credits / discounts
_NEGATIVE_CONTEXT_RE = re.compile(
    r"\b(series\s+[A-D]|raised|funding|valuation|revenue|arr\b|mrr\b|"
    r"credits?|discount|trial|tier|/?(month|mo|hour|hr)\b)",
    re.IGNORECASE,
)

# Main range pattern. Captures:
#   1 leading currency  2 low number  3 low k-suffix
#   4 high number       5 high k-suffix  6 explicit period
_RANGE_RE = re.compile(
    r"(\$|€|£|US\$|USD|EUR|GBP|CHF|CAD|AUD|PLN|zł|SEK|NOK|DKK|INR|₹)\s*"
    r"(\d{1,3}(?:[,.\s]\d{3})+|\d{2,4})\s*(k|K)?"
    r"\s*(?:-|–|—|to)\s*"
    r"(?:\$|€|£|US\$|USD|EUR|GBP|CHF|CAD|AUD|PLN|zł|SEK|NOK|DKK|INR|₹)?\s*"
    r"(\d{1,3}(?:[,.\s]\d{3})+|\d{2,4})\s*(k|K)?"
    r"\s*(/\s*(?:year|yr|yearly|annum|month|mo|hour|hr))?",
    re.IGNORECASE,
)


class SalaryRange(NamedTuple):
    min: int
    max: int
    currency: str


def _to_int(raw: str, k_suffix: str | None) -> int:
    n = int(raw.replace(",", "").replace(".", "").replace(" ", ""))
    if k_suffix or n < 1000:
        n *= 1000
    return n


def extract_salary(text: str) -> SalaryRange | None:
    if not text:
        return None
    plain = _TAG_RE.sub(" ", text)
    for m in _RANGE_RE.finditer(plain):
        cur_raw, n1, k1, n2, k2, period = m.groups()
        # Reject hourly/monthly numbers — we're after annual ranges.
        if period and re.search(r"(month|mo|hour|hr)", period, re.IGNORECASE):
            continue
        # Check 60 chars of context for funding/credits/etc.
        ctx = plain[max(0, m.start() - 30) : m.end() + 30]
        if _NEGATIVE_CONTEXT_RE.search(ctx):
            continue
        try:
            lo = _to_int(n1, k1)
            hi = _to_int(n2, k2)
        except ValueError:
            continue
        if lo > hi:
            lo, hi = hi, lo
        # Sanity band: 10k–800k (covers junior intern to staff comp).
        if lo < 10_000 or hi > 800_000 or hi - lo > 500_000:
            continue
        cur = _CURRENCY_MAP.get((cur_raw or "").upper(), "USD")
        return SalaryRange(lo, hi, cur)
    return None


def backfill_salary(db_path: str) -> int:
    """Run extract_salary against every row with NULL salary and update in place."""
    conn = sqlite3.connect(db_path)
    # Add salary_currency column on first run — schema migration in place.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    if "salary_currency" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN salary_currency TEXT")
        conn.commit()
    rows = conn.execute(
        "SELECT dedup_hash, title, description FROM jobs "
        "WHERE (salary_min IS NULL AND salary_max IS NULL) "
        "AND description IS NOT NULL AND length(description) > 50"
    ).fetchall()
    updates: list[tuple[int, int, str, str]] = []
    for h, title, desc in rows:
        s = extract_salary(f"{title or ''}\n\n{desc or ''}")
        if s:
            updates.append((s.min, s.max, s.currency, h))
    if updates:
        conn.executemany(
            "UPDATE jobs SET salary_min = ?, salary_max = ?, salary_currency = ? WHERE dedup_hash = ?",
            updates,
        )
        conn.commit()
    conn.close()
    log.info("salary backfill: examined %d, enriched %d", len(rows), len(updates))
    return len(updates)
