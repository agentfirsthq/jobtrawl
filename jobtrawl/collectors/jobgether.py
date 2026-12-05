"""Jobgether, public AI-agent JSON API (https://jobgether.com/astroapi/ai/jobs/docs).
Full-remote jobs, 25 a page; `page` is capped at 10 by the API, so one keyword
yields at most 250 jobs. A country slug also returns Europe/EMEA-wide jobs. There
is no description (offer pages answer 403 to scripts). An unknown slug is a 400.
"""

import re

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://jobgether.com/api/v1/jobs"
_CONTRACT = {"full time": "full-time", "part time": "part-time", "fixed term": "contract",
             "freelance": "contract", "internship": "intern", "internships": "intern"}
_SALARY_RE = re.compile(r"(\d+)\s*-\s*(\d+)\s*([A-Z]{3})")


class JobgetherCollector(BaseCollector):
    name = "jobgether"
    rate_limit_seconds = 0.5

    def collect(self, config: dict) -> list[NormalizedJob]:
        remote = config.get("remote") or {}
        country = remote.get("country")
        keywords = remote.get("keywords") or ["software engineer", "developer", "machine learning"]
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        slug = re.sub(r"\s+", "-", country.strip().lower()) if country else "anywhere"

        seen: set[str] = set()
        jobs: list[NormalizedJob] = []
        for kw in keywords:
            found = 0
            for page in range(1, 11):
                params = {"keyword": kw, "locations": slug, "remoteType": "full-remote",
                          "limit": 25, "page": page}
                data = self.fetch(API, params=params).json()
                for it in data.get("jobs") or []:
                    if it["id"] in seen:
                        continue
                    seen.add(it["id"])
                    jobs.append(self._parse(it))
                    found += 1
                if found >= cap or not (data.get("pagination") or {}).get("hasMore"):
                    break
        return jobs

    def _parse(self, it: dict) -> NormalizedJob:
        m = _SALARY_RE.search(it.get("salaryRange") or "")
        return NormalizedJob(
            external_id=self.make_external_id(self.name, it["id"]),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=(it.get("company") or "").strip(),
            url=it.get("url") or "",
            location=it.get("location") or "Worldwide",
            remote_type=RemoteType.FULLY_REMOTE,
            job_type=_CONTRACT.get((it.get("contractType") or "").lower(), "unknown"),
            seniority=it.get("experience") or "unknown",
            salary_min=int(m.group(1)) if m else None,
            salary_max=int(m.group(2)) if m else None,
            salary_currency=m.group(3) if m else None,
            tags=list(it.get("jobFunctions") or []),
            posted_at=parse_date(it.get("postedAt")),
        )
