"""RemoteOK collector — public JSON API, no auth. All jobs are remote."""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://remoteok.com/api"


class RemoteOKCollector(BaseCollector):
    name = "remoteok"

    def collect(self, config: dict) -> list[NormalizedJob]:
        pages = config.get("limits", {}).get("remoteok_pages", 3)
        jobs: list[NormalizedJob] = []

        for page in range(1, pages + 1):
            url = API if page == 1 else f"{API}?page={page}"
            data = self.fetch(url).json()
            if not isinstance(data, list):
                break

            found = 0
            for item in data:
                # First element is API legal/legend metadata, not a job.
                if not isinstance(item, dict) or "position" not in item:
                    continue
                found += 1
                job_url = item.get("url") or f"https://remoteok.com/remote-jobs/{item.get('id', '')}"
                jobs.append(
                    NormalizedJob(
                        external_id=self.make_external_id(self.name, str(item.get("id", job_url))),
                        source=self.name,
                        title=item.get("position", "").strip(),
                        company=(item.get("company") or "").strip(),
                        url=job_url,
                        description=item.get("description", "") or "",
                        location=item.get("location") or "Worldwide",
                        remote_type=RemoteType.FULLY_REMOTE,
                        salary_min=item.get("salary_min") or None,
                        salary_max=item.get("salary_max") or None,
                        tags=list(item.get("tags", []) or []),
                        posted_at=parse_date(item.get("date")),
                        raw=item,
                    )
                )
            if found == 0:
                break
        return jobs
