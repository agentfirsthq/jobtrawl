"""4 Day Week collector — public v2 JSON API, no auth, 60 req/min per IP.

Remote engineering jobs only (server-side `work_arrangement=remote`); `country` matches
office or remote-allowed country. Salaries come in cents with a period.
"""

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://4dayweek.io/api/v2/jobs"
_PERIODS_PER_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


class FourDayWeekCollector(BaseCollector):
    name = "fourdayweek"
    rate_limit_seconds = 1.1

    def collect(self, config: dict) -> list[NormalizedJob]:
        country = (config.get("remote") or {}).get("country")
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        params = {"category": "engineering", "work_arrangement": "remote", "limit": min(cap, 100)}
        if country:
            params["country"] = country

        jobs: list[NormalizedJob] = []
        page = 1
        while len(jobs) < cap:
            body = self.fetch(API, params={**params, "page": page}).json()
            jobs.extend(self._job(item) for item in body.get("data", []))
            if not body.get("has_more"):
                break
            page += 1
        return jobs[:cap]

    def _job(self, item: dict) -> NormalizedJob:
        locations = [loc for loc in item.get("locations") or [] if loc.get("work_arrangement") == "remote"]
        countries = list(dict.fromkeys(loc["country"] for loc in locations if loc.get("country")))
        salary_min, salary_max = _yearly(item)
        return NormalizedJob(
            external_id=self.make_external_id(self.name, item.get("id") or item.get("url", "")),
            source=self.name,
            title=(item.get("title") or "").strip(),
            company=((item.get("company") or {}).get("name") or "").strip(),
            url=item.get("url", ""),
            description=item.get("description") or "",
            location=", ".join(countries) or "Remote",
            remote_type=RemoteType.FULLY_REMOTE,
            job_type=item.get("contract_type") or "unknown",
            seniority=item.get("level") or "unknown",
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=item.get("salary_currency") if salary_max else None,
            tags=[t["name"] for key in ("stack", "tools", "skills") for t in item.get(key) or []],
            posted_at=parse_date(item.get("posted_at")),
        )


def _yearly(item: dict) -> tuple[int | None, int | None]:
    factor = _PERIODS_PER_YEAR.get(item.get("salary_period") or "")
    if not factor:
        return None, None
    lo, hi = item.get("salary_min"), item.get("salary_max")
    return (round(lo / 100 * factor) if lo else None, round(hi / 100 * factor) if hi else None)
