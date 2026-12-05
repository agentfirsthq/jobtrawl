"""Remotive collector — public JSON API, no auth. All jobs are remote."""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://remotive.com/api/remote-jobs?category=software-dev"


class RemotiveCollector(BaseCollector):
    name = "remotive"

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("remotive_max", 200)
        data = self.fetch(API).json()
        items = data.get("jobs", []) if isinstance(data, dict) else []

        jobs: list[NormalizedJob] = []
        for item in items[:limit]:
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(item.get("id", item.get("url", "")))),
                    source=self.name,
                    title=(item.get("title") or "").strip(),
                    company=(item.get("company_name") or "").strip(),
                    url=item.get("url", ""),
                    description=item.get("description", "") or "",
                    location=item.get("candidate_required_location") or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    job_type=(item.get("job_type") or "unknown"),
                    tags=list(item.get("tags", []) or []),
                    posted_at=parse_date(item.get("publication_date")),
                    raw=item,
                )
            )
        return jobs
