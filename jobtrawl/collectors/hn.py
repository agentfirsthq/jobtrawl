"""Hacker News 'Who is hiring?' collector via the free Algolia API.

Founders of small startups post directly here, so it's the highest-signal source
for this project. Posts are freeform text, but the first line follows a strong
convention — "Company | Role | Location | REMOTE/ONSITE | Full-time | …" — which
we split into title / company / location / remote mode. Anything that doesn't
fit the convention keeps the whole first line as the title.
"""

import html
import re
from datetime import UTC, datetime

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, detect_country

SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
STORY_QUERY = f"{SEARCH}?tags=story,author_whoishiring&query=who%20is%20hiring&hitsPerPage=5"
COMMENTS = "https://hn.algolia.com/api/v1/search?tags=comment,story_{story_id}&hitsPerPage={n}"

_TAG_RE = re.compile(r"<[^>]+>")
_HREF_RE = re.compile(r'href="(https?://[^"]+)"')
_URL_RE = re.compile(r"https?://[^\s<>\"]+")
_MODE_RE = re.compile(r"\b(remote|onsite|on-site|hybrid|in[\s-]?person|wfh)\b", re.IGNORECASE)
_ROLE_RE = re.compile(
    r"\b(engineer(ing)?|developer|dev|founder|founding|cto|cpo|ceo|scientist|designer|manager|lead|"
    r"architect|roles?|positions?|swe|sre|sde|devops|research(er)?|intern|ml|ai|backend|frontend|"
    r"full[\s-]?stack|staff|principal|head\s+of|vp|director|analyst|pm|product|marketer|sales|"
    r"recruiter|ops|support|qa|security|data|platform|infra|mobile|ios|android|web|software|"
    r"programmer|hacker|generalist|hiring|openings?)\b",
    re.IGNORECASE,
)
_REGION_RE = re.compile(
    r"\b(us|usa|u\.s\.|eu|europe|emea|amer(icas)?|apac|latam|uk|canada|india|germany|worldwide|"
    r"global|anywhere|time\s?zones?|tz|pst|est|cet|gmt|utc|in[\s-]?person|onsite|on-site|remote|hybrid)\b",
    re.IGNORECASE,
)
_NOISE_RE = re.compile(
    r"\b(full[\s-]?time|part[\s-]?time|contract(or)?|freelance|intern(ship)?|visa|salary|equity|"
    r"https?://|\.com\b|\.io\b|\.ai\b|\d{2,3}k\b)|[$€£]\s?\d",
    re.IGNORECASE,
)


class HNCollector(BaseCollector):
    name = "hn"
    rate_limit_seconds = 0.5

    def collect(self, config: dict) -> list[NormalizedJob]:
        story_id = self._latest_thread_id()
        if not story_id:
            return []

        n = config.get("limits", {}).get("hn_max_comments", 400)
        data = self.fetch(COMMENTS.format(story_id=story_id, n=n)).json()

        jobs: list[NormalizedJob] = []
        for hit in data.get("hits", []):
            # Only top-level comments are job postings.
            if str(hit.get("parent_id")) != str(story_id):
                continue
            raw_html = hit.get("comment_text") or ""
            text = _strip_html(raw_html)
            if not text:
                continue

            title, company, location, remote_type = _parse_header(text.splitlines()[0])
            if remote_type == RemoteType.UNKNOWN and _looks_remote(text):
                remote_type = RemoteType.FULLY_REMOTE
            comment_id = hit.get("objectID", "")
            url = _first_url(raw_html) or f"https://news.ycombinator.com/item?id={comment_id}"

            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(comment_id)),
                    source=self.name,
                    title=title,
                    company=company,
                    url=url,
                    description=text,
                    location=location,
                    remote_type=remote_type,
                    posted_at=_from_epoch(hit.get("created_at_i")),
                    needs_enrichment=True,
                    raw={"objectID": comment_id},
                )
            )
        return jobs

    def _latest_thread_id(self) -> str | None:
        data = self.fetch(STORY_QUERY).json()
        for hit in data.get("hits", []):
            if "who is hiring" in (hit.get("title") or "").lower():
                return hit.get("objectID")
        return None


def _parse_header(first_line: str) -> tuple[str, str, str, RemoteType]:
    """Split the conventional "Company | Role | Location | Mode | …" first line.

    Returns (title, company, location, remote_type). Falls back to the whole
    line as title when there is no "|" convention to lean on.
    """
    line = first_line.strip()[:200]
    segs = [s.strip(" -–—") for s in line.split("|")]
    segs = [s for s in segs if s]
    if len(segs) < 2:
        return line[:140], "", "", RemoteType.UNKNOWN

    company = segs[0][:80]
    # Title: first segment after the company that reads like a role; the
    # convention is loose ("Company | Full-Time | Role | …" happens).
    title_seg = next(
        (s for s in segs[1:] if _ROLE_RE.search(s) and not _MODE_RE.fullmatch(s)),
        None,
    )
    if title_seg is None:
        # No role-like segment: take the first that is not mode / noise /
        # location, else keep the whole line (roles are on a later line).
        title_seg = next(
            (
                s
                for s in segs[1:]
                if not _MODE_RE.search(s)
                and not _NOISE_RE.search(s)
                and not _REGION_RE.search(s)
                and detect_country(s) == "Unknown"
            ),
            None,
        )
        if title_seg is None:
            return line[:140], company, "", RemoteType.UNKNOWN
    title = title_seg[:140]
    mode_segs, loc_segs = [], []
    for seg in segs[1:]:
        if seg is title_seg:
            continue
        if _MODE_RE.search(seg):
            mode_segs.append(seg)
            # "REMOTE (EU timezones)" / "Stockholm, London (in-person)": whatever
            # is left after the mode words is usually a location hint.
            rest = re.sub(r"\s+", " ", re.sub(r"[()]", " ", _MODE_RE.sub(" ", seg)))
            rest = re.sub(r"^\W*(and|or)\b|\b(and|or)\W*$", "", rest, flags=re.IGNORECASE).strip(" ,;-–—")
            if rest and not _NOISE_RE.search(rest) and (_REGION_RE.search(rest) or detect_country(rest) != "Unknown"):
                loc_segs.append(rest)
        elif (
            len(seg) <= 60
            and not _NOISE_RE.search(seg)
            and (_REGION_RE.search(seg) or detect_country(seg) != "Unknown")
        ):
            loc_segs.append(seg)
    mode = " ".join(mode_segs)
    if re.search(r"\bhybrid\b", mode, re.IGNORECASE) and not re.search(r"\bremote\b", mode, re.IGNORECASE):
        remote_type = RemoteType.HYBRID
    elif re.search(r"\bremote\b|\bwfh\b", mode, re.IGNORECASE):
        remote_type = RemoteType.FULLY_REMOTE  # "ONSITE or REMOTE": remote is an option
    elif re.search(r"\bhybrid\b", mode, re.IGNORECASE):
        remote_type = RemoteType.HYBRID
    elif mode:
        remote_type = RemoteType.ONSITE
    else:
        remote_type = RemoteType.UNKNOWN
    return title, company, ", ".join(dict.fromkeys(loc_segs[:3])), remote_type


def _strip_html(raw: str) -> str:
    raw = raw.replace("<p>", "\n").replace("</p>", "")
    text = html.unescape(_TAG_RE.sub("", raw))
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _first_url(raw_html: str) -> str | None:
    m = _HREF_RE.search(raw_html)
    if m:
        return m.group(1)
    m = _URL_RE.search(html.unescape(raw_html))
    return m.group(0) if m else None


def _looks_remote(text: str) -> bool:
    return bool(re.search(r"\bremote\b|\banywhere\b|\bwork from home\b|\bwfh\b", text, re.IGNORECASE))


def _from_epoch(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (ValueError, TypeError):
        return None
