"""NoFluffJobs collector — Polish IT board with transparent salaries.

Public JSON API at https://nofluffjobs.com/api/posting (no auth). The list
omits the description, so fetch_detail() pulls /api/posting/<slug> for rows
the pipeline is about to store: role description, requirements, must/nice
skills, daily tasks, and the real remote mode (`location.remote` = remote
days per week, 5 = fully remote).

Salaries are converted to a yearly range in the posting's own currency.
"""

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import PERIODS_PER_YEAR, NormalizedJob, RemoteType, parse_date

API = "https://nofluffjobs.com/api/posting"
DETAIL = "https://nofluffjobs.com/api/posting/{slug}"


class NoFluffJobsCollector(BaseCollector):
    name = "nofluffjobs"
    rate_limit_seconds = 0.5
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = config.get("limits", {}).get("nofluffjobs_max", 200)
        # The API ignores paging and sorting and returns the whole board in no
        # order, one row per city, so newest-first and the per-city merge are ours.
        postings = sorted(self.fetch(API).json().get("postings") or [], key=_posted, reverse=True)
        merged: dict[tuple[str, str], dict] = {}
        for it in postings:
            key = ((it.get("title") or "").strip().lower(), (it.get("name") or "").strip().lower())
            if key in merged:
                places = merged[key].setdefault("location", {}).setdefault("places", [])
                places += (it.get("location") or {}).get("places") or []
            elif len(merged) < cap:
                merged[key] = {**it, "location": {**(it.get("location") or {})}}
                merged[key]["location"]["places"] = list(merged[key]["location"].get("places") or [])
        return [self._parse(it) for it in merged.values()]

    def _parse(self, it: dict) -> NormalizedJob:
        loc = it.get("location") or {}
        places = loc.get("places") or []
        fully_remote = bool(loc.get("fullyRemote"))
        cities = ", ".join(dict.fromkeys(p.get("city") for p in places if p.get("city")))
        url_slug = (places[0].get("url") if places else "") or it.get("id", "")

        seniority = it.get("seniority")
        if isinstance(seniority, list):
            seniority = ", ".join(str(s) for s in seniority) or "unknown"

        tags = [t for t in (it.get("technology"), it.get("category")) if t]

        if fully_remote:
            remote_type = RemoteType.FULLY_REMOTE
        elif loc.get("hybridDesc"):
            remote_type = RemoteType.HYBRID
        elif cities:
            remote_type = RemoteType.ONSITE
        else:
            remote_type = RemoteType.UNKNOWN

        salary = it.get("salary") or {}
        factor = PERIODS_PER_YEAR.get(str(salary.get("period") or "").lower())
        lo, hi = (salary.get("from"), salary.get("to")) if factor else (None, None)

        return NormalizedJob(
            external_id=self.make_external_id(self.name, it.get("id", "")),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=(it.get("name") or "").strip(),
            url=f"https://nofluffjobs.com/job/{url_slug}",
            location=cities or ("Remote" if fully_remote else ""),
            remote_type=remote_type,
            seniority=seniority or "unknown",
            salary_min=round(lo * factor) if lo else None,
            salary_max=round(hi * factor) if hi else None,
            salary_currency=salary.get("currency") if lo or hi else None,
            tags=tags,
            posted_at=parse_date(it.get("posted")),
            raw={"id": it.get("id")},
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        slug = job.url.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            return False
        j = self.fetch(DETAIL.format(slug=slug), headers={"Accept": "application/json"}).json()
        req = j.get("requirements") or {}
        parts: list[str] = []
        about = (j.get("details") or {}).get("description")
        if about:
            parts.append(html_to_text(about))
        if req.get("description"):
            parts.append("Requirements:\n" + html_to_text(str(req["description"])))
        for label, key in (("Must have", "musts"), ("Nice to have", "nices")):
            names = [(m.get("value") if isinstance(m, dict) else str(m)) for m in (req.get(key) or [])]
            names = [n for n in names if n]
            if names:
                parts.append(f"{label}: " + ", ".join(names))
        tasks = (j.get("specs") or {}).get("dailyTasks") or []
        if tasks:
            parts.append("Daily tasks:\n" + "\n".join(f"- {t}" for t in tasks if t))
        if not parts:
            return False
        job.description = "\n\n".join(parts)
        remote_days = (j.get("location") or {}).get("remote")
        if isinstance(remote_days, int):
            if remote_days >= 5:
                job.remote_type = RemoteType.FULLY_REMOTE
            elif remote_days > 0:
                job.remote_type = RemoteType.HYBRID
            elif job.location:
                job.remote_type = RemoteType.ONSITE
        return True


def _posted(it: dict) -> float:
    value = it.get("posted")
    return value if isinstance(value, int | float) else 0
