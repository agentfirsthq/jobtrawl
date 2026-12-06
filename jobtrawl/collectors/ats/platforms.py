"""Public job-board APIs of applicant tracking systems, one function per platform.

Each `list_<platform>(c, board)` returns the board's open postings as
NormalizedJob. `c` is the ATSCollector, used only for its rate-limited,
retrying `fetch()`. A board is a company slug, except Workday, which needs the
career-site URL (https://<tenant>.<wdN>.myworkdayjobs.com/<site>).

Platforms whose list endpoint omits the description have a `detail_<platform>`
that fills it in; the pipeline calls it only for rows new to the database.
"""

import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import feedparser

from jobtrawl.collectors.base import html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date


@dataclass(frozen=True)
class Board:
    platform: str
    slug: str
    # Free-text filter for platforms with server-side search (Workday,
    # SmartRecruiters), so huge corporate boards are not paged in full.
    search: str = ""


def _job(
    c,
    board: Board,
    *,
    ext,
    title,
    url,
    company=None,
    desc="",
    location="",
    remote: RemoteType = RemoteType.UNKNOWN,
    posted=None,
    salary=(None, None),
    currency=None,
    detail_ref=None,
) -> NormalizedJob:
    return NormalizedJob(
        external_id=c.make_external_id("ats", f"{board.platform}:{board.slug}:{ext}"),
        source=f"ats:{board.platform}",
        title=(title or "").strip(),
        company=(company or board.slug).strip(),
        url=url or "",
        description=desc or "",
        location=location or "",
        remote_type=remote if remote != RemoteType.UNKNOWN else _remote_from_text(location),
        salary_min=salary[0],
        salary_max=salary[1],
        salary_currency=currency,
        posted_at=posted if isinstance(posted, datetime) else parse_date(posted),
        raw={"platform": board.platform, "board": board.slug, "detail": detail_ref},
    )


def _remote_from_text(text: str) -> RemoteType:
    t = (text or "").lower()
    if "hybrid" in t:
        return RemoteType.HYBRID
    if "remote" in t or "anywhere" in t:
        return RemoteType.FULLY_REMOTE
    return RemoteType.UNKNOWN


def _remote(remote: bool = False, hybrid: bool = False, onsite: bool = False) -> RemoteType:
    if remote:
        return RemoteType.FULLY_REMOTE
    if hybrid:
        return RemoteType.HYBRID
    if onsite:
        return RemoteType.ONSITE
    return RemoteType.UNKNOWN


def _int(v) -> int | None:
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _join(*parts) -> str:
    return ", ".join(p for p in parts if p)


# slug-based boards


def list_greenhouse(c, b: Board) -> list[NormalizedJob]:
    data = c.fetch(f"https://boards-api.greenhouse.io/v1/boards/{b.slug}/jobs?content=true").json()
    return [
        _job(
            c,
            b,
            ext=it.get("id"),
            title=it.get("title"),
            url=it.get("absolute_url"),
            company=it.get("company_name"),
            desc=html_to_text(html.unescape(it.get("content") or "")),
            location=(it.get("location") or {}).get("name", ""),
            posted=it.get("first_published") or it.get("updated_at"),
        )
        for it in data.get("jobs", [])
    ]


def list_lever(c, b: Board) -> list[NormalizedJob]:
    items = c.fetch(f"https://api.lever.co/v0/postings/{b.slug}?mode=json").json()
    out = []
    for it in items:
        cats = it.get("categories") or {}
        loc = cats.get("location") or ""
        workplace = (it.get("workplaceType") or "").lower()
        rng = it.get("salaryRange") or {}
        out.append(
            _job(
                c,
                b,
                ext=it.get("id"),
                title=it.get("text"),
                url=it.get("hostedUrl"),
                desc="\n".join(
                    filter(
                        None,
                        [
                            it.get("descriptionPlain") or html_to_text(it.get("description") or ""),
                            *(html_to_text(l.get("content") or "") for l in it.get("lists") or []),
                            it.get("additionalPlain") or "",
                        ],
                    )
                ),
                location=loc,
                remote=_remote(workplace == "remote", workplace == "hybrid", workplace == "onsite"),
                posted=it.get("createdAt"),
                salary=(_int(rng.get("min")), _int(rng.get("max"))),
                currency=rng.get("currency"),
            )
        )
    return out


def list_ashby(c, b: Board) -> list[NormalizedJob]:
    data = c.fetch(f"https://api.ashbyhq.com/posting-api/job-board/{b.slug}?includeCompensation=true").json()
    out = []
    for it in data.get("jobs", []):
        workplace = (it.get("workplaceType") or "").lower()
        out.append(
            _job(
                c,
                b,
                ext=it.get("id"),
                title=it.get("title"),
                url=it.get("jobUrl") or it.get("applyUrl"),
                desc=it.get("descriptionPlain") or html_to_text(it.get("descriptionHtml") or ""),
                location=it.get("location") or "",
                remote=_remote(
                    bool(it.get("isRemote")) or workplace == "remote", workplace == "hybrid", workplace == "onsite"
                ),
                posted=it.get("publishedAt") or it.get("publishedDate"),
            )
        )
    return out


def list_workable(c, b: Board) -> list[NormalizedJob]:
    data = c.fetch(f"https://apply.workable.com/api/v1/widget/accounts/{b.slug}?details=true").json()
    return [
        _job(
            c,
            b,
            ext=it.get("shortcode"),
            title=it.get("title"),
            url=it.get("shortlink") or it.get("url"),
            company=data.get("name"),
            desc=html_to_text(it.get("description") or ""),
            location=_join(it.get("city"), it.get("state"), it.get("country")),
            remote=_remote(bool(it.get("telecommuting"))),
            posted=it.get("published_on") or it.get("created_at"),
        )
        for it in data.get("jobs", [])
    ]


def list_recruitee(c, b: Board) -> list[NormalizedJob]:
    data = c.fetch(f"https://{b.slug}.recruitee.com/api/offers/").json()
    out = []
    for it in data.get("offers", []):
        if it.get("status", "published") != "published":
            continue
        sal = it.get("salary") or {}
        out.append(
            _job(
                c,
                b,
                ext=it.get("id"),
                title=it.get("title"),
                url=it.get("careers_url"),
                company=it.get("company_name"),
                desc=html_to_text((it.get("description") or "") + (it.get("requirements") or "")),
                location=it.get("location") or _join(it.get("city"), it.get("country")),
                remote=_remote(bool(it.get("remote")), bool(it.get("hybrid")), bool(it.get("on_site"))),
                posted=it.get("published_at") or it.get("created_at"),
                salary=(_int(sal.get("min")), _int(sal.get("max"))),
                currency=sal.get("currency"),
            )
        )
    return out


def list_personio(c, b: Board) -> list[NormalizedJob]:
    # Accounts live on either TLD; .de is the older and more common one.
    try:
        host = f"{b.slug}.jobs.personio.de"
        resp = c.fetch(f"https://{host}/xml")
    except Exception:
        host = f"{b.slug}.jobs.personio.com"
        resp = c.fetch(f"https://{host}/xml")
    root = ET.fromstring(resp.content)
    out = []
    for pos in root.iter("position"):

        def t(tag: str, pos=pos) -> str:
            return (pos.findtext(tag) or "").strip()

        desc = "\n".join(
            f"{t_name}\n{html_to_text(val)}"
            for jd in pos.iter("jobDescription")
            for t_name, val in [((jd.findtext("name") or "").strip(), jd.findtext("value") or "")]
        )
        offices = [t("office")] + [(o.text or "").strip() for o in pos.findall("additionalOffices/office")]
        out.append(
            _job(
                c,
                b,
                ext=t("id"),
                title=t("name"),
                url=t("applyUrl") or f"https://{host}/job/{t('id')}",
                company=t("subcompany") or None,
                desc=desc.strip(),
                location=", ".join(o for o in offices if o),
                posted=t("createdAt"),
            )
        )
    return out


def list_teamtailor(c, b: Board) -> list[NormalizedJob]:
    # A slug with a dot is a custom career-site domain (careers.example.com).
    host = b.slug if "." in b.slug else f"{b.slug}.teamtailor.com"
    feed = feedparser.parse(c.fetch(f"https://{host}/jobs.rss").content)
    company = feed.feed.get("title")
    out = []
    for e in feed.entries:
        status = (e.get("remotestatus") or "").lower()
        out.append(
            _job(
                c,
                b,
                ext=e.get("id") or e.get("link"),
                title=e.get("title"),
                url=e.get("link"),
                company=company,
                desc=html_to_text(e.get("summary") or ""),
                location=_join(e.get("tt_city"), e.get("tt_country")),
                remote=_remote(status in ("fully", "remote", "temporary"), status == "hybrid", status == "none"),
                posted=e.get("published"),
            )
        )
    return out


def list_breezy(c, b: Board) -> list[NormalizedJob]:
    items = c.fetch(f"https://{b.slug}.breezy.hr/json").json()
    out = []
    for it in items:
        loc = it.get("location") or {}
        out.append(
            _job(
                c,
                b,
                ext=it.get("id"),
                title=it.get("name"),
                url=it.get("url"),
                company=(it.get("company") or {}).get("name"),
                location=loc.get("name") or "",
                remote=_remote(bool(loc.get("is_remote"))),
                posted=it.get("published_date"),
            )
        )
    return out


def list_rippling(c, b: Board) -> list[NormalizedJob]:
    items = c.fetch(f"https://api.rippling.com/platform/api/ats/v1/board/{b.slug}/jobs").json()
    return [
        _job(
            c,
            b,
            ext=it.get("uuid"),
            title=it.get("name"),
            url=it.get("url"),
            location=(it.get("workLocation") or {}).get("label", ""),
            detail_ref=it.get("uuid"),
        )
        for it in items
    ]


def detail_rippling(c, job: NormalizedJob) -> bool:
    raw = job.raw
    d = c.fetch(f"https://api.rippling.com/platform/api/ats/v1/board/{raw['board']}/jobs/{raw['detail']}").json()
    parts = d.get("description") or {}
    job.description = html_to_text((parts.get("company") or "") + (parts.get("role") or ""))
    job.company = d.get("companyName") or job.company
    job.posted_at = job.posted_at or parse_date(d.get("createdOn"))
    if d.get("workLocations"):
        job.location = ", ".join(d["workLocations"])
    return bool(job.description)


def list_smartrecruiters(c, b: Board, cap: int = 200) -> list[NormalizedJob]:
    out: list[NormalizedJob] = []
    offset = 0
    while len(out) < cap:
        params: dict[str, int | str] = {"limit": 100, "offset": offset}
        if b.search:
            params["q"] = b.search
        data = c.fetch(f"https://api.smartrecruiters.com/v1/companies/{b.slug}/postings", params=params).json()
        page = data.get("content") or []
        for it in page:
            loc = it.get("location") or {}
            out.append(
                _job(
                    c,
                    b,
                    ext=it.get("id"),
                    title=it.get("name"),
                    url=f"https://jobs.smartrecruiters.com/{b.slug}/{it.get('id')}",
                    company=(it.get("company") or {}).get("name"),
                    location=loc.get("fullLocation") or _join(loc.get("city"), loc.get("country")),
                    remote=_remote(bool(loc.get("remote")), bool(loc.get("hybrid"))),
                    posted=it.get("releasedDate"),
                    detail_ref=it.get("id"),
                )
            )
        offset += len(page)
        if not page or offset >= data.get("totalFound", 0):
            break
    return out[:cap]


def detail_smartrecruiters(c, job: NormalizedJob) -> bool:
    raw = job.raw
    d = c.fetch(f"https://api.smartrecruiters.com/v1/companies/{raw['board']}/postings/{raw['detail']}").json()
    sections = (d.get("jobAd") or {}).get("sections") or {}
    job.description = "\n".join(
        html_to_text(sections.get(k, {}).get("text") or "")
        for k in ("jobDescription", "qualifications", "additionalInformation", "companyDescription")
    ).strip()
    job.url = d.get("postingUrl") or job.url
    return bool(job.description)


# Workday

_WD_HOST_RE = re.compile(r"^(?P<tenant>[\w-]+)\.(?P<dc>wd\d+)\.myworkdayjobs\.com$", re.IGNORECASE)
_WD_LOCALE_RE = re.compile(r"^[a-z]{2}-[A-Z]{2}$")
_WD_AGE_RE = re.compile(r"(\d+)\+?\s+days?\s+ago", re.IGNORECASE)


def workday_parts(board: str) -> tuple[str, str, str]:
    """`https://acme.wd5.myworkdayjobs.com/en-US/External` → (host, tenant, site)."""
    u = urlparse(board if "://" in board else f"https://{board}")
    m = _WD_HOST_RE.match(u.netloc)
    segs = [s for s in u.path.split("/") if s and not _WD_LOCALE_RE.match(s)]
    if not m or not segs:
        raise ValueError(f"not a Workday career-site URL: {board!r}")
    return u.netloc, m["tenant"], segs[0]


def _workday_posted(text: str) -> datetime | None:
    t = (text or "").lower()
    now = datetime.now(UTC)
    if "today" in t:
        return now
    if "yesterday" in t:
        return now - timedelta(days=1)
    m = _WD_AGE_RE.search(t)
    return now - timedelta(days=int(m[1])) if m else None


def list_workday(c, b: Board, cap: int = 200) -> list[NormalizedJob]:
    host, tenant, site = workday_parts(b.slug)
    api = f"https://{host}/wday/cxs/{tenant}/{site}"
    out: list[NormalizedJob] = []
    offset = 0
    while len(out) < cap:
        data = c.fetch(
            f"{api}/jobs",
            method="POST",
            json={
                "appliedFacets": {},
                "limit": 20,
                "offset": offset,
                "searchText": b.search,
            },
        ).json()
        page = data.get("jobPostings") or []
        for it in page:
            path = it.get("externalPath") or ""
            out.append(
                _job(
                    c,
                    b,
                    ext=path,
                    title=it.get("title"),
                    url=f"https://{host}/{site}{path}",
                    company=tenant,
                    location=it.get("locationsText") or "",
                    posted=_workday_posted(it.get("postedOn")),
                    detail_ref=f"{api}{path}",
                )
            )
        offset += len(page)
        # Workday reports `total` only on the first page.
        if not page or (offset >= data["total"] if data.get("total") else len(page) < 20):
            break
    return out[:cap]


def detail_workday(c, job: NormalizedJob) -> bool:
    info = c.fetch(job.raw["detail"]).json().get("jobPostingInfo") or {}
    job.description = html_to_text(info.get("jobDescription") or "")
    job.url = info.get("externalUrl") or job.url
    if info.get("startDate"):
        job.posted_at = parse_date(info["startDate"])
    remote = (info.get("remoteType") or "").lower()
    if "remote" in remote:
        job.remote_type = RemoteType.FULLY_REMOTE
    elif "hybrid" in remote or "flexible" in remote:
        job.remote_type = RemoteType.HYBRID
    return bool(job.description)


LISTERS: dict[str, Callable] = {
    "greenhouse": list_greenhouse,
    "lever": list_lever,
    "ashby": list_ashby,
    "workable": list_workable,
    "recruitee": list_recruitee,
    "personio": list_personio,
    "teamtailor": list_teamtailor,
    "breezy": list_breezy,
    "rippling": list_rippling,
    "smartrecruiters": list_smartrecruiters,
    "workday": list_workday,
}

DETAILERS: dict[str, Callable] = {
    "rippling": detail_rippling,
    "smartrecruiters": detail_smartrecruiters,
    "workday": detail_workday,
}

# Workday boards are URLs, not guessable from a company name.
SLUG_PLATFORMS = [p for p in LISTERS if p != "workday"]
