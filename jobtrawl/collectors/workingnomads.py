"""Working Nomads collector — undocumented Elasticsearch endpoint behind the site, no auth.

`locations` is free text ("USA", "Anywhere", "EMEA", ...) and carries the eligibility.
`annual_salary_usd` is the top of `salary_range`; the bottom is derived from the range ratio.
"""

import re

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://www.workingnomads.com/jobsapi/_search"
_SENIORITY = {"SENIOR_LEVEL": "senior", "MID_LEVEL": "mid", "ENTRY_LEVEL": "junior"}
_JOB_TYPE = {"ft": "full-time", "pt": "part-time", "fr": "freelance"}
_RANGE_RE = re.compile(r"([\d.]+)k\D+([\d.]+)k")


class WorkingNomadsCollector(BaseCollector):
    name = "workingnomads"

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        params = {"q": "category_name:Development", "size": cap, "sort": "pub_date:desc"}
        hits = self.fetch(API, params=params).json().get("hits", {}).get("hits", [])

        jobs: list[NormalizedJob] = []
        for hit in hits:
            item = hit.get("_source") or {}
            if item.get("expired"):
                continue
            locations = item.get("locations") or []
            location = ", ".join("Worldwide" if loc == "Anywhere" else loc for loc in locations)
            salary_max = int(item["annual_salary_usd"]) if item.get("annual_salary_usd") else None
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(item.get("id", ""))),
                    source=self.name,
                    title=(item.get("title") or "").strip(),
                    company=(item.get("company") or "").strip(),
                    url=item.get("apply_url") or f"https://www.workingnomads.com/jobs/{item.get('slug', '')}",
                    description=html_to_text(item.get("description") or ""),
                    location=location or item.get("location_base") or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    job_type=_JOB_TYPE.get(item.get("position_type"), "unknown"),
                    seniority=_SENIORITY.get(item.get("experience_level"), "unknown"),
                    salary_min=_salary_min(item.get("salary_range") or "", salary_max),
                    salary_max=salary_max,
                    salary_currency="USD" if salary_max else None,
                    tags=list(item.get("tags") or []),
                    posted_at=parse_date(item.get("pub_date")),
                )
            )
        return jobs


def _salary_min(salary_range: str, salary_max: int | None) -> int | None:
    m = _RANGE_RE.search(salary_range)
    if not m or not salary_max or "year" not in salary_range:
        return None
    return round(salary_max * float(m.group(1)) / float(m.group(2)))
