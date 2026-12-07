"""Normalized job schema shared by all collectors."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any

# Detectors live in jobtrawl/detect/* — re-exported here so collectors can keep
# their `from jobtrawl.models import detect_us_only` style imports.
from jobtrawl.detect import (
    detect_country,
    detect_job_country,
    detect_language,
    detect_remote,
    detect_us_only,
    extract_skills,
    is_dev_role,
    skill_text,
)
from jobtrawl.textfmt import format_description

__all__ = [
    "NormalizedJob",
    "RemoteType",
    "detect_country",
    "detect_job_country",
    "detect_language",
    "detect_remote",
    "detect_us_only",
    "is_dev_role",
    "parse_date",
]

_URL_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)
_SAFE_URL_RE = re.compile(r"^https?://[a-zA-Z0-9][-a-zA-Z0-9.]*", re.IGNORECASE)


# Multipliers that turn a salary per period into a yearly figure.
PERIODS_PER_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


class RemoteType(str, Enum):
    FULLY_REMOTE = "fully_remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


def parse_date(value: Any) -> datetime | None:
    """Best-effort date parser: epoch (s/ms), ISO 8601, common API/RSS formats."""
    if value in (None, ""):
        return None
    try:
        n = float(value)
        if n > 1e12:
            n /= 1000.0
        return datetime.fromtimestamp(n, tz=UTC)
    except (ValueError, TypeError):
        pass
    s = re.sub(r"\s*(?:Z|UTC|GMT)$", "+00:00", str(value).strip())
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _normalize(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _to_text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) or "unknown"
    return str(value) if value not in (None, "") else "unknown"


@dataclass
class NormalizedJob:
    # Core
    external_id: str
    source: str
    title: str
    company: str
    url: str

    # Details
    description: str = ""
    location: str = ""
    remote_type: RemoteType = RemoteType.UNKNOWN
    job_type: str = "unknown"
    seniority: str = "unknown"
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    tags: list[str] = field(default_factory=list)

    # Metadata
    posted_at: datetime | None = None
    scraped_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    # Quality / lifecycle
    needs_enrichment: bool = False
    us_only: bool = False
    country: str = "Unknown"
    language: str = "en"
    # ISO-639-1 code when the board states the posting language; beats
    # statistical detection (short English titles on Polish/French postings
    # fool langdetect, and rows without a description have nothing else).
    language_hint: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    # Internal cache
    _dedup_hash: str | None = field(default=None, repr=False, compare=False)

    def __repr__(self) -> str:
        return (
            f"NormalizedJob(title={self.title!r}, company={self.company!r}, "
            f"source={self.source!r}, dedup_hash={self.dedup_hash!r})"
        )

    def __post_init__(self) -> None:
        if "://" in self.url and not _URL_SCHEME_RE.match(self.url):
            self.url = "http://" + self.url.split("://", 1)[1]
        if self.url and not _SAFE_URL_RE.match(self.url):
            self.url = ""
        self._dedup_hash = None

    def _compute_detectors(self) -> None:
        self.us_only = detect_us_only(self.title, self.location, self.description)
        self.country = detect_job_country(self.title, self.location, self.description)
        if self.us_only and self.country in ("Worldwide", "Unknown"):
            self.country = "USA"
        self.language = (self.language_hint or "").lower()[:2] or detect_language(self.title, self.description)
        if self.remote_type == RemoteType.UNKNOWN:
            self.remote_type = RemoteType(
                detect_remote(self.location, self.title, self.description, self.remote_type.value)
            )

    @property
    def dedup_hash(self) -> str:
        """Stable signature: normalized title + company only."""
        if self._dedup_hash is None:
            sig = f"{_normalize(self.title)}|{_normalize(self.company)}"
            self._dedup_hash = hashlib.sha256(sig.encode()).hexdigest()[:16]
        return self._dedup_hash

    def to_row(self) -> dict[str, Any]:
        return {
            "dedup_hash": self.dedup_hash,
            "external_id": self.external_id,
            "source": self.source,
            "title": self.title,
            "company": self.company,
            "url": self.url,
            "description": format_description(self.description),
            "location": self.location,
            "remote_type": self.remote_type.value,
            "job_type": _to_text(self.job_type),
            "seniority": _to_text(self.seniority),
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "salary_currency": self.salary_currency,
            "board": self.raw.get("board"),
            "tags": ",".join(str(t) for t in self.tags),
            "skills": ",".join(extract_skills(self.title, skill_text(self.tags), self.description)),
            "posted_at": self.posted_at.isoformat() if self.posted_at else None,
            "scraped_at": self.scraped_at.isoformat(),
            "needs_enrichment": self.needs_enrichment,
            "us_only": self.us_only,
            "country": self.country,
            "language": self.language,
        }
