"""Arbeitnow collector — public JSON API, no auth. EU-leaning, mixed remote/onsite."""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowCollector(BaseCollector):
    name = "arbeitnow"

    def collect(self, config: dict) -> list[NormalizedJob]:
        data = self.fetch(API).json()
        items = data.get("data", []) if isinstance(data, dict) else []

        jobs: list[NormalizedJob] = []
        for item in items:
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(item.get("slug", item.get("url", "")))),
                    source=self.name,
                    title=(item.get("title") or "").strip(),
                    company=(item.get("company_name") or "").strip(),
                    url=item.get("url", ""),
                    description=item.get("description", "") or "",
                    location=item.get("location") or "",
                    remote_type=RemoteType.FULLY_REMOTE if item.get("remote") else RemoteType.UNKNOWN,
                    job_type=", ".join(item.get("job_types", []) or []) or "unknown",
                    tags=list(item.get("tags", []) or []),
                    posted_at=parse_date(item.get("created_at")),
                    raw=item,
                )
            )
        return jobs
