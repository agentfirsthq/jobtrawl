"""Pull seniority / employment type / visa stance out of free-form text."""

import logging
import re
import sqlite3

log = logging.getLogger("enrich.metadata")

# --- Seniority -----------------------------------------------------------------
# Order matters: principal/staff captured before "senior", senior before "mid".
_SENIORITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("executive", re.compile(r"\b(?:vp|cto|cpo|ceo|cmo|cfo|chief)\b", re.IGNORECASE)),
    ("principal", re.compile(r"\b(?:principal|staff|director|head[\s-]of)\b", re.IGNORECASE)),
    ("senior",    re.compile(r"\b(?:senior|sr\.?|lead|tech\s+lead)\b", re.IGNORECASE)),
    ("mid",       re.compile(r"\b(?:mid[\s-]?level|mid[\s-]?senior|intermediate)\b", re.IGNORECASE)),
    ("junior",    re.compile(r"\b(?:junior|jr\.?|jnr|entry[\s-]?level|graduate|intern\w*)\b", re.IGNORECASE)),
]


def extract_seniority(title: str, description: str = "") -> str | None:
    """Title wins; description is a fallback. Returns canonical band or None."""
    for source in (title or "", (description or "")[:400]):
        for band, pat in _SENIORITY_PATTERNS:
            if pat.search(source):
                return band
    return None


# --- Employment type -----------------------------------------------------------
_EMPLOYMENT_RE = re.compile(
    r"\b(full[\s-]?time|part[\s-]?time|contract(?:or)?|freelanc(?:e|er)|"
    r"internship|temporary|permanent)\b",
    re.IGNORECASE,
)
_EMP_MAP = {
    "full time": "full-time", "fulltime": "full-time", "full-time": "full-time",
    "part time": "part-time", "parttime": "part-time", "part-time": "part-time",
    "contract": "contract", "contractor": "contract",
    "freelance": "freelance", "freelancer": "freelance",
    "internship": "intern", "temporary": "contract", "permanent": "full-time",
}


def extract_employment(text: str) -> str | None:
    m = _EMPLOYMENT_RE.search(text or "")
    if not m:
        return None
    return _EMP_MAP.get(m.group(1).lower().strip())


# --- Visa sponsorship ----------------------------------------------------------
_VISA_POS_RE = re.compile(
    r"\b(?:visa[\s-]?sponsorship(?:\s+(?:available|offered|provided))?|"
    r"will\s+sponsor|h[-]?1b[\s-]?(?:welcome|sponsor)|"
    r"open\s+to\s+visa|relocation\s+(?:support|assistance|package))\b",
    re.IGNORECASE,
)
_VISA_NEG_RE = re.compile(
    r"\b(?:no\s+visa[\s-]?sponsorship|unable\s+to\s+sponsor|"
    r"cannot\s+sponsor|sponsorship\s+(?:is\s+)?not\s+(?:available|offered)|"
    r"must\s+(?:be|have)\s+(?:authorized|authoriz?ation|eligible)\s+to\s+work)\b",
    re.IGNORECASE,
)


def extract_visa_friendly(text: str) -> bool | None:
    """True if visa-friendly, False if explicitly not, None if not mentioned."""
    if not text:
        return None
    if _VISA_NEG_RE.search(text):
        return False
    if _VISA_POS_RE.search(text):
        return True
    return None


# --- Backfill driver -----------------------------------------------------------

def backfill_metadata(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    existing = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    if "visa_friendly" not in existing:
        conn.execute("ALTER TABLE jobs ADD COLUMN visa_friendly INTEGER")
        conn.commit()
    rows = conn.execute(
        "SELECT dedup_hash, title, description, seniority, job_type FROM jobs "
        "WHERE description IS NOT NULL OR title IS NOT NULL"
    ).fetchall()
    upd_sen: list[tuple[str, str]] = []
    upd_emp: list[tuple[str, str]] = []
    upd_vis: list[tuple[int, str]] = []
    for h, title, desc, sen, jt in rows:
        blob = (title or "") + " " + (desc or "")[:1500]
        if not sen or sen == "unknown":
            s = extract_seniority(title or "", desc or "")
            if s:
                upd_sen.append((s, h))
        if not jt or jt == "unknown":
            e = extract_employment(blob)
            if e:
                upd_emp.append((e, h))
        v = extract_visa_friendly(blob)
        if v is not None:
            upd_vis.append((1 if v else 0, h))
    if upd_sen:
        conn.executemany("UPDATE jobs SET seniority = ? WHERE dedup_hash = ?", upd_sen)
    if upd_emp:
        conn.executemany("UPDATE jobs SET job_type = ? WHERE dedup_hash = ?", upd_emp)
    if upd_vis:
        conn.executemany("UPDATE jobs SET visa_friendly = ? WHERE dedup_hash = ?", upd_vis)
    conn.commit()
    conn.close()
    stats = {"seniority": len(upd_sen), "employment": len(upd_emp), "visa": len(upd_vis)}
    log.info("metadata backfill: %s", stats)
    return stats
