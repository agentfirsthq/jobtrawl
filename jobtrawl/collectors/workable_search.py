"""Workable global job search, public JSON API, no auth.
https://jobs.workable.com/api/v1/jobs?query=<kw>&workplace=remote[&location=<country>]
returns 20 jobs a page with the full description; the next page is requested
with `pageToken=<nextPageToken>`. One query per keyword; the cap applies per keyword.
"""

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://jobs.workable.com/api/v1/jobs"
_EMPLOYMENT = {
    "full-time": "full-time",
    "part-time": "part-time",
    "contract": "contract",
    "temporary": "contract",
    "internship": "intern",
}


class WorkableSearchCollector(BaseCollector):
    name = "workable_search"
    rate_limit_seconds = 0.5

    def collect(self, config: dict) -> list[NormalizedJob]:
        remote = config.get("remote") or {}
        country = remote.get("country")
        keywords = remote.get("keywords") or ["software engineer", "developer", "machine learning"]
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))

        seen: set[str] = set()
        jobs: list[NormalizedJob] = []
        for kw in keywords:
            params = {"query": kw, "workplace": "remote"}
            if country:
                params["location"] = country
            found = 0
            while found < cap:
                data = self.fetch(API, params=params).json()
                items = data.get("jobs") or []
                for it in items:
                    if it["id"] in seen:
                        continue
                    seen.add(it["id"])
                    jobs.append(self._parse(it))
                    found += 1
                token = data.get("nextPageToken")
                if not items or not token:
                    break
                params["pageToken"] = token
        return jobs

    def _parse(self, it: dict) -> NormalizedJob:
        loc = it.get("location") or {}
        description = it.get("description") or ""
        if it.get("requirementsSection"):
            description += "\n" + it["requirementsSection"]
        return NormalizedJob(
            external_id=self.make_external_id(self.name, it["id"]),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=((it.get("company") or {}).get("title") or "").strip(),
            url=it.get("url") or "",
            description=html_to_text(description),
            location=loc.get("countryName") or loc.get("city") or "Worldwide",
            remote_type=RemoteType.FULLY_REMOTE,
            job_type=_EMPLOYMENT.get((it.get("employmentType") or "").lower(), "unknown"),
            tags=[it["department"]] if it.get("department") else [],
            posted_at=parse_date(it.get("created")),
            language_hint=it.get("language") or "",
        )
