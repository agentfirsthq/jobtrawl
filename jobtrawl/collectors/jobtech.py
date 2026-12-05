"""JobTech / Platsbanken — Swedish public job board, free open API.

Run by Arbetsförmedlingen. No auth, no rate limit specified; we use `remote=true`
to scope to remote-friendly listings (~700/day vs ~150k onsite).
"""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://jobsearch.api.jobtechdev.se/search"


class JobTechCollector(BaseCollector):
    name = "jobtech"
    rate_limit_seconds = 0.5

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("jobtech_max", 200)
        per_page = 100
        offset = 0
        jobs: list[NormalizedJob] = []

        while len(jobs) < limit:
            url = f"{API}?remote=true&limit={per_page}&offset={offset}"
            data = self.fetch(url).json()
            hits = data.get("hits") or []
            if not hits:
                break
            for h in hits:
                jobs.append(self._parse(h))
                if len(jobs) >= limit:
                    break
            offset += len(hits)
            if len(hits) < per_page:
                break
        return jobs

    def _parse(self, h: dict) -> NormalizedJob:
        addr = h.get("workplace_address") or {}
        location = ", ".join(p for p in (addr.get("municipality"), addr.get("region"), addr.get("country")) if p)
        employer = (h.get("employer") or {}).get("name") or ""
        desc = (h.get("description") or {}).get("text") or ""
        emp_type = (h.get("employment_type") or {}).get("label") or "unknown"
        tags = [t for t in ((h.get("occupation") or {}).get("label"),
                            (h.get("occupation_field") or {}).get("label")) if t]
        return NormalizedJob(
            external_id=self.make_external_id(self.name, str(h.get("id", ""))),
            source=self.name,
            title=(h.get("headline") or "").strip(),
            company=employer.strip(),
            url=h.get("webpage_url") or "",
            description=desc,
            location=location,
            remote_type=RemoteType.FULLY_REMOTE,  # API-level remote=true filter
            job_type=emp_type,
            tags=tags,
            posted_at=parse_date(h.get("publication_date")),
            raw={"id": h.get("id")},
        )
