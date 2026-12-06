"""Hiring-region restrictions stated in a posting's title or description.

Location strings on aggregator boards are often just "Anywhere" or "Remote",
while the posting itself says "(Remote - U.S.)" or "open only to candidates
based in Latin America". This module reads those statements so such roles
are not listed as Worldwide.
"""

import re

# Region phrase → stored country/region value. Order matters: longer phrases first.
_REGIONS: list[tuple[str, str]] = [
    (r"the united states(?: of america)?|united states(?: of america)?|u\.s\.a\.?|u\.s\.|usa|(?-i:US)", "USA"),
    (r"latin america|latam|south america", "Latin America"),
    (r"north america", "North America"),
    (r"canada", "Canada"),
    (r"the united kingdom|united kingdom|(?-i:UK)", "UK"),
    (r"the european union|european union|the eu|(?-i:EU)|europe", "Europe"),
    (r"emea", "EMEA"),
    (r"apac|asia[- ]pacific", "APAC"),
    (r"india", "India"),
    (r"brazil", "Brazil"),
    (r"mexico", "Mexico"),
    (r"australia", "Australia"),
    (r"the philippines|philippines", "Philippines"),
]
_REGION_RE = "|".join(f"(?:{p})" for p, _ in _REGIONS)
_REGION_COMPILED = [(re.compile(rf"^(?:{p})$", re.IGNORECASE), name) for p, name in _REGIONS]

_PEOPLE = r"(?:candidates?|applicants?|people|residents?|individuals?|talent|engineers?|developers?)"
_BASED = r"(?:based|located|residing|living|who (?:live|reside|are based|are located))"

_TITLE_PATTERNS = [
    # "(Remote - U.S.)", "(US Only)", "(Remote, LATAM)", "[Canada]"
    re.compile(rf"[(\[](?:[^)\]]*?[\s,/-])?(?P<r>{_REGION_RE})(?:\s+only|\s+remote|\s+based)?\s*[)\]]", re.IGNORECASE),
    # "Remote - US", "Remote, LatAm", "Remote: Europe" — the region ends the title or a segment
    re.compile(rf"\bremote\s*[-–—,:|]\s*(?P<r>{_REGION_RE})(?:\s+only)?\s*(?:$|[-–—|,(])", re.IGNORECASE),
    re.compile(rf"\b(?P<r>{_REGION_RE})[\s-]+(?:only|based)\b", re.IGNORECASE),
]

_DESC_PATTERNS = [
    # "open only to candidates based in Latin America", "only available to US residents"
    re.compile(
        rf"\b(?:open|available)\s+(?:only\s+)?to\s+(?:{_PEOPLE}\s+)?(?:{_BASED}\s+)?(?:in|from)\s+(?P<r>{_REGION_RE})\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\bonly\s+(?:open|available)\s+to\s+(?:{_PEOPLE}\s+)?(?:{_BASED}\s+)?(?:in|from)\s+(?P<r>{_REGION_RE})\b",
        re.IGNORECASE,
    ),
    re.compile(rf"\b(?:open|available)\s+only\s+to\s+(?P<r>{_REGION_RE})[\s-]+(?:based\s+)?{_PEOPLE}", re.IGNORECASE),
    # "must be based in the US", "you must reside in Canada"
    re.compile(
        rf"\bmust\s+(?:be\s+)?(?:based|located|residing|reside|live)\s+in\s+(?P<r>{_REGION_RE})\b", re.IGNORECASE
    ),
    # "candidates must be located in Europe", "applicants based in LATAM only"
    re.compile(rf"\b{_PEOPLE}\s+(?:must\s+be\s+)?{_BASED}\s+in\s+(?P<r>{_REGION_RE})\s+only\b", re.IGNORECASE),
    # "US-based candidates only", "LATAM candidates only"
    re.compile(rf"\b(?P<r>{_REGION_RE})[\s-]+(?:based\s+)?{_PEOPLE}\s+only\b", re.IGNORECASE),
    # "we are only hiring in the US", "only accepting applicants from LATAM"
    re.compile(
        rf"\bonly\s+(?:hiring|accepting|considering|recruiting)\s+(?:{_PEOPLE}\s+)?(?:{_BASED}\s+)?(?:in|from)\s+(?P<r>{_REGION_RE})\b",
        re.IGNORECASE,
    ),
    # "this role is remote within the US"
    re.compile(rf"\bremote\s+(?:with)?in\s+(?P<r>{_REGION_RE})\s+only\b", re.IGNORECASE),
]


def _region_name(phrase: str) -> str | None:
    phrase = phrase.strip()
    for rx, name in _REGION_COMPILED:
        if rx.match(phrase):
            return name
    return None


def detect_region_restriction(title: str | None, description: str | None) -> str | None:
    """Returns the region a posting is restricted to, or None if it states none.

    The title wins over the description: it is short and written deliberately,
    while a description may name several regions (offices, customers).
    """
    for text, patterns in ((title or "", _TITLE_PATTERNS), ((description or "")[:20000], _DESC_PATTERNS)):
        for rx in patterns:
            m = rx.search(text)
            if m:
                name = _region_name(m.group("r"))
                if name:
                    return name
    return None
