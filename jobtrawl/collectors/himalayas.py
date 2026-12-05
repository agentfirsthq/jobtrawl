"""Himalayas collector — public JSON API, no auth. Remote-only board."""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://himalayas.app/jobs/api?limit={limit}&offset=0"


class HimalayasCollector(BaseCollector):
    name = "himalayas"

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("himalayas_max", 100)
        data = self.fetch(API.format(limit=limit)).json()
        items = data.get("jobs", []) if isinstance(data, dict) else []

        jobs: list[NormalizedJob] = []
        for item in items:
            guid = item.get("guid") or item.get("applicationLink", "")
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(guid)),
                    source=self.name,
                    title=(item.get("title") or "").strip(),
                    company=(item.get("companyName") or "").strip(),
                    url=item.get("applicationLink", ""),
                    description=item.get("description") or item.get("excerpt", "") or "",
                    location=", ".join(item.get("locationRestrictions", []) or []) or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    job_type=(item.get("employmentType") or "unknown"),
                    seniority=(item.get("seniority") or "unknown"),
                    salary_min=item.get("minSalary") or None,
                    salary_max=item.get("maxSalary") or None,
                    tags=list(item.get("categories", []) or []),
                    posted_at=parse_date(item.get("pubDate")),
                    raw=item,
                )
            )
        return jobs
