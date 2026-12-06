"""Heuristic remote-mode detection for rows whose collector left it unknown.

Structured board fields (workplaceType, remote flags) always win — this only
runs when the collector produced RemoteType.UNKNOWN. Location and title are
trusted more than the description, and an explicit "no remote" beats a
generic "remote" mention.

Returns RemoteType values as plain strings; models.py wraps them (importing
RemoteType here would be circular).
"""

import re

FULLY_REMOTE, HYBRID, ONSITE, UNKNOWN = "fully_remote", "hybrid", "onsite", "unknown"

_TAG_RE = re.compile(r"<[^>]+>")

# Short strings: location field, title, HN "|"-segments.
_SHORT_REMOTE = re.compile(
    r"\b(remote|anywhere|worldwide|work[\s-]?from[\s-]?home|wfh|distributed|home[\s-]?office"
    r"|zdalnie|zdalna|t[ée]l[ée]travail|teletrabajo)\b",
    re.IGNORECASE,
)
_SHORT_HYBRID = re.compile(r"\bhybrid|hybryd|\bh[íi]brid|\bpartial(ly)?\s+remote\b", re.IGNORECASE)
_SHORT_ONSITE = re.compile(
    r"\b(on[\s-]?site|in[\s-]?office|office[\s-]?based|in[\s-]?person|stacjonarn|pr[ée]sentiel)",
    re.IGNORECASE,
)

# Description patterns — ordered: negation > hybrid > remote > onsite.
_NO_REMOTE = re.compile(
    r"\b(no|not|non|without|zero)\s+(a\s+)?(fully\s+)?remote\b"
    r"|\bremote\s+(work(ing)?\s+)?(is\s+)?(not|un)\s*(available|possible|offered|an\s+option)\b"
    r"|\bnot\s+(a\s+)?remote\s+(role|position|job|opportunity)\b"
    r"|\bnot\s+open\s+to\s+remote\b|\bremote\s+work\s+is\s+not\b",
    re.IGNORECASE,
)
_DESC_REMOTE = re.compile(
    r"\b(fully|100\s?%|completely|entirely|permanently|truly)[\s-]?remote\b"
    r"|\bremote[\s-]?(first|only|native|friendly)\b"
    r"|\bwork\s+from\s+anywhere\b|\bwork\s+remotely\b"
    r"|\bremote\s+(position|role|job|opportunity|team|company|contract)\b"
    r"|\b(this|the)\s+(role|position|job)\s+is\s+(fully\s+)?remote\b"
    r"|\b(role|position|job)\s+is\s+(fully\s+)?remote\b"
    r"|\bremote\s*\(\s*(us|usa|eu|europe|uk|emea|latam|apac|worldwide|global|anywhere)"
    r"|\bremote\s+work(ing)?\s+(is\s+)?(possible|available|allowed|welcome|ok)\b"
    r"|\bcan\s+(work|be)\s+(fully\s+)?remote\b"
    r"|\bpraca\s+(w\s+pełni\s+)?zdalna\b|\b100\s?%\s+zdaln",
    re.IGNORECASE,
)
_DESC_HYBRID = re.compile(
    r"\bhybrid\b|\bhybryd|\bh[íi]brid|\bpartial(ly)?\s+remote\b"
    r"|\b\d\s*(days?|dni)\s+(a\s+|per\s+)?(week\s+)?(in\s+(the\s+)?)?(office|on[\s-]?site|biur)"
    r"|\b(one|two|three|four|1|2|3|4)\s+days?\s+(a\s+|per\s+)?week\s+(in|at|from)\s+(the\s+)?office"
    r"|\b(one|two|three|four|1|2|3|4)\s+(office|on[\s-]?site)\s+days?\b",
    re.IGNORECASE,
)
_DESC_ONSITE = re.compile(
    r"\bon[\s-]?site\s+(only|role|position|required|presence|work\s+required)\b"
    r"|\b(fully|100\s?%|strictly)\s+(on[\s-]?site|in[\s-]?office|in[\s-]?person)\b"
    r"|\bin[\s-]?office\s+(only|role|position|required)\b"
    r"|\bmust\s+(be\s+)?(able\s+to\s+)?(work|commute)\s+(on[\s-]?site|in[\s-]?office|from\s+(our|the)\s+office)\b"
    r"|\b(this|the)\s+(role|position|job)\s+is\s+(on[\s-]?site|in[\s-]?office|office[\s-]?based)\b"
    r"|\boffice[\s-]?based\s+(role|position)\b|\bpraca\s+stacjonarna\b",
    re.IGNORECASE,
)
_BARE_REMOTE = re.compile(r"\bremote\b", re.IGNORECASE)


def _short(text: str) -> str:
    if not text:
        return UNKNOWN
    if _SHORT_HYBRID.search(text):
        return HYBRID
    remote, onsite = _SHORT_REMOTE.search(text), _SHORT_ONSITE.search(text)
    if remote:  # "ONSITE or REMOTE" — remote is an option, so it counts
        return FULLY_REMOTE
    if onsite:
        return ONSITE
    return UNKNOWN


def detect_remote(location: str, title: str, description: str, current: str = UNKNOWN) -> str:
    """Best-effort remote mode. `current` is returned untouched unless UNKNOWN."""
    if current and current != UNKNOWN:
        return current
    for short in (location, title):
        r = _short(short or "")
        if r != UNKNOWN:
            return r
    desc = _TAG_RE.sub(" ", (description or "")[:8000])
    if not desc.strip():
        return UNKNOWN
    if _NO_REMOTE.search(desc):
        return HYBRID if _DESC_HYBRID.search(desc) else ONSITE
    if _DESC_HYBRID.search(desc):
        return HYBRID
    if _DESC_REMOTE.search(desc):
        return FULLY_REMOTE
    if _DESC_ONSITE.search(desc):
        return ONSITE
    if len(_BARE_REMOTE.findall(desc)) >= 2:
        return FULLY_REMOTE
    return UNKNOWN
