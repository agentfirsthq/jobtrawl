"""Detect explicitly US-restricted postings."""

import re

from jobtrawl.detect.country import detect_country
from jobtrawl.detect.region import detect_region_restriction

_US_ONLY_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bus[\s-]?only\b",
        r"\busa[\s-]?only\b",
        r"\bu\.s\.[\s-]?only\b",
        r"\bunited states[\s-]?only\b",
        r"\bmust be (?:a |an )?us (?:citizen|resident|national)\b",
        r"\bus citizenship (?:is )?required\b",
        r"\bauthoriz(?:ed|ation) to work in the (?:us|usa|united states)\b",
        # "REMOTE (US ONLY, …)", "Remote (US East Coast)", but not "Remote (US/Canada)"
        r"\bremote\s*\(\s*(?:us|usa|u\.s\.?)(?![^)]*\b(?:canada|eu|europe|uk|latam|emea|mexico)\b)[\s,)/]",
        r"\bonly.{0,30}\b(?:us|usa|united states)\b.{0,20}\b(?:applicants?|candidates?|residents?)\b",
    )
]
# Weak global words count only in the title and location: almost every
# description says "global team" or "customers worldwide".
_GLOBAL_SHORT = re.compile(r"\b(?:worldwide|global(?:ly)?|anywhere|remote\s*\(\s*world)", re.IGNORECASE)
# Strong global statements count anywhere.
_GLOBAL_STRONG = re.compile(
    r"\b(?:anywhere in the world|work from anywhere|from any country|in any country|any time ?zone)\b",
    re.IGNORECASE,
)


def detect_us_only(title: str | None, location: str | None, description: str | None) -> bool:
    """Returns True if the posting is explicitly US-restricted.

    A stated hiring region ("(Remote - U.S.)", "must be based in the US") is
    decisive. Otherwise an explicit worldwide statement beats the softer
    US-only phrases, so we err toward keeping genuine global roles visible.
    """
    # A location in another country ("Hybrid - Japan", "Canada, UK, USA") beats
    # US phrases in the description, which are often boilerplate for other roles.
    if detect_country(location or "") not in ("USA", "Unknown", "Worldwide", "North America"):
        return detect_region_restriction(title, None) == "USA"
    if detect_region_restriction(title, description) == "USA":
        return True
    short = f"{title or ''} {location or ''}"
    if _GLOBAL_SHORT.search(short) or _GLOBAL_STRONG.search(description or ""):
        return False
    text = f"{short} {description or ''}"
    return any(p.search(text) for p in _US_ONLY_PATTERNS)
