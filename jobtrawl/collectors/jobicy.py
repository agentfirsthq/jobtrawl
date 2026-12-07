"""Jobicy collector — public JSON API, no auth. Remote-only board."""

from urllib.parse import quote

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://jobicy.com/api/v2/remote-jobs?count=100&industry=dev"


class JobicyCollector(BaseCollector):
    name = "jobicy"

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("jobicy_max", 50)
        items: list[dict] = []
        cursor = ""
        while len(items) < limit:
            data = self.fetch(API + (f"&cursor={quote(cursor)}" if cursor else "")).json()
            page = data.get("jobs", []) if isinstance(data, dict) else []
            items += page
            cursor = data.get("nextCursor") if isinstance(data, dict) and data.get("hasMore") else ""
            if not page or not cursor:
                break
        items = items[:limit]

        jobs: list[NormalizedJob] = []
        for item in items:
            industry = item.get("jobIndustry")
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, str(item.get("id", item.get("url", "")))),
                    source=self.name,
                    title=(item.get("jobTitle") or "").strip(),
                    company=(item.get("companyName") or "").strip(),
                    url=item.get("url", ""),
                    description=item.get("jobDescription") or item.get("jobExcerpt", "") or "",
                    location=item.get("jobGeo") or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    job_type=_as_str(item.get("jobType")),
                    seniority=_as_str(item.get("jobLevel")),
                    salary_min=item.get("salaryMin") or None,
                    salary_max=item.get("salaryMax") or None,
                    tags=industry if isinstance(industry, list) else [industry] if industry else [],
                    posted_at=parse_date(item.get("pubDate")),
                    raw=item,
                )
            )
        return jobs


def _as_str(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "unknown"
    return str(value) if value else "unknown"
