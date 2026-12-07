"""Hirify collector — public JSON API at api.hirify.me, RU + EN aggregator.

Strategy: don't crawl all 99K listings; instead iterate ?search=<keyword> over our
vibe-coding tool list. ~10 queries per cycle, ~5-30 vibe-qualified rows yield.
List items have title/tags/source/language; the description lives in the detail
endpoint, fetched by fetch_detail() only for rows new to the DB.
"""

import logging

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")

LIST_API = "https://api.hirify.me/api/vacancies?search={q}"
DETAIL_API = "https://api.hirify.me/api/vacancies/{id}"
PUBLIC_URL = "https://hirify.me/jobs/{slug}"

# Keywords to query — match our vibeFilter tool set + a few title patterns.
SEARCH_TERMS = [
    "claude code",
    "cursor",
    "codex",
    "copilot",
    "windsurf",
    "aider",
    "agentic",
    "vibe coding",
    "ai engineer",
    "llm engineer",
]

# Map hirify's `remote_type` field to ours. Their column is loose/often null,
# so we fall back on `work_format` (list of {"name": ...}).
_REMOTE_MAP = {
    "remote": RemoteType.FULLY_REMOTE,
    "fully_remote": RemoteType.FULLY_REMOTE,
    "hybrid": RemoteType.HYBRID,
    "office": RemoteType.ONSITE,
    "onsite": RemoteType.ONSITE,
}


def _classify_remote(item: dict) -> RemoteType:
    rt = (item.get("remote_type") or "").lower()
    if rt in _REMOTE_MAP:
        return _REMOTE_MAP[rt]
    # work_format may be a list of dicts OR a list of strings
    for wf in item.get("work_format") or []:
        name = (wf.get("name") if isinstance(wf, dict) else wf) or ""
        name = name.lower()
        if "remote" in name:
            return RemoteType.FULLY_REMOTE
        if "hybrid" in name:
            return RemoteType.HYBRID
    return RemoteType.UNKNOWN


def _salary_usd(item: dict) -> tuple[int | None, int | None]:
    """hirify enriches each row with salary_stats.vacancy_salary_usd: { min, max }."""
    stats = item.get("salary_stats") or {}
    usd = stats.get("vacancy_salary_usd") or {}
    if isinstance(usd, dict):
        lo, hi = usd.get("min"), usd.get("max")
        if isinstance(lo, int) and lo > 0:
            return lo, (hi if isinstance(hi, int) and hi >= lo else None)
    return None, None


class HirifyCollector(BaseCollector):
    name = "hirify"
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        max_per_term = config.get("limits", {}).get("hirify_max_per_term", 30)
        seen_ids: set[int] = set()
        out: list[NormalizedJob] = []

        for term in SEARCH_TERMS:
            url = LIST_API.format(q=term.replace(" ", "+")) + f"&per_page={max_per_term}"
            try:
                payload = self.fetch(url).json()
            except Exception as exc:
                log.warning("hirify %r: %s", term, exc)
                continue
            for item in payload.get("data") or []:
                vid = item.get("id")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                out.append(self._to_job(item))
        return out

    def fetch_detail(self, job: NormalizedJob) -> bool:
        payload = self.fetch(DETAIL_API.format(id=job.raw["id"])).json()
        full = self._to_job(payload.get("data") or payload)
        if not full.description:
            return False
        job.description = full.description
        job.tags = job.tags or full.tags
        job.location = job.location or full.location
        if job.remote_type == RemoteType.UNKNOWN:
            job.remote_type = full.remote_type
        if job.salary_min is None and job.salary_max is None:
            job.salary_min, job.salary_max = full.salary_min, full.salary_max
        return True

    def _to_job(self, d: dict) -> NormalizedJob:
        vid = d.get("id")
        slug = d.get("slug") or str(vid)
        salary_min, salary_max = _salary_usd(d)
        tags = [t.get("name") for t in (d.get("tags") or []) if t.get("name")]
        location_parts = [r.get("name_en") or r.get("name") for r in (d.get("regions") or [])]
        company = (d.get("company_title") or "").strip()
        # description: detail returns HTML in `text` (sometimes `clear_text` for plain)
        desc = (d.get("text") or d.get("clear_text") or d.get("seo_description") or "").strip()
        desc = desc.replace("%hirify_global%", "The company")

        return NormalizedJob(
            external_id=self.make_external_id(self.name, str(vid)),
            source=self.name,
            title=(d.get("title") or d.get("original_title") or "").strip()[:250],
            # Hidden employers come as a "%hirify_global%" placeholder.
            company="" if company.startswith("%") else company,
            url=PUBLIC_URL.format(slug=slug),
            description=desc[:8000],
            location=", ".join(filter(None, location_parts)),
            remote_type=_classify_remote(d),
            job_type=(d.get("employee_type") or "unknown"),
            seniority=", ".join(g.get("name") for g in (d.get("grades") or []) if g.get("name")) or "unknown",
            salary_min=salary_min,
            salary_max=salary_max,
            tags=tags[:20],
            posted_at=parse_date(d.get("created_at")),
            language=(d.get("vacancy_language") or "en").lower(),
            raw={"id": vid, "source": d.get("source"), "slug": slug},
        )
