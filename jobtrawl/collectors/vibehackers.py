"""vibehackers.io — open JSON API, Indeed-scraped across 6 countries.

Endpoint: https://vibehackers.io/api/jobs?page=N&limit=50  (27 pages, 1340 jobs)

Aggregation pattern: they run "vibe coding" (and a few adjacent terms like
"cursor", "claude code", "lovable ai") as a search query against Indeed across
US / IN / DE / CA / GB / AU and import the results. Each row carries the
upstream `searchInput` (country + position), surfaced here as `via:indeed-<cc>`.

Caveat: Indeed's keyword match for "vibe coding" is loose, so the board mixes
real Vibe Coder titles (~70) with generic WordPress / BIM / Tech Lead postings
that happen to mention AI tools. Our dev_only filter trims most of the worst.

Bonus: each row has an LLM-generated `aiSummary.short_description` — we
prepend it to the description so heuristic scoring picks up the AI angle even
when the raw Indeed copy is generic.
"""


from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://vibehackers.io/api/jobs"


class VibeHackersCollector(BaseCollector):
    name = "vibehackers"
    rate_limit_seconds = 0.7

    def collect(self, config: dict) -> list[NormalizedJob]:
        max_pages = config.get("limits", {}).get("vibehackers_max_pages", 30)
        per = 50
        jobs: list[NormalizedJob] = []
        page = 1
        while page <= max_pages:
            r = self.fetch(f"{API}?page={page}&limit={per}")
            d = r.json()
            for it in d.get("jobs") or []:
                jobs.append(self._normalize(it))
            pag = d.get("pagination") or {}
            if page >= (pag.get("totalPages") or 0):
                break
            page += 1
        return jobs

    def _normalize(self, it: dict) -> NormalizedJob:
        si = it.get("searchInput") or {}
        cc = (si.get("country") or it.get("parsedCountry") or "").upper()
        position = (si.get("position") or "").strip()
        tags = ["vibe-coding"]
        if cc:
            tags.append(f"via:indeed-{cc.lower()}")
        if position and position != "vibe coding":
            tags.append(f"q:{position}")
        # Add LLM summary on top of the raw description so scoring sees the AI angle
        ai = it.get("aiSummary") or {}
        summary = ai.get("short_description") if isinstance(ai, dict) else ""
        desc = "\n\n".join(filter(None, [summary, it.get("description") or ""]))
        # Salary string like "₹10,000 a month" — too noisy to parse reliably here
        is_remote = bool(it.get("isRemote"))
        rt = RemoteType.FULLY_REMOTE if is_remote else RemoteType.UNKNOWN
        # Prepend country code so detect_country prefers it
        loc_parts = [cc] if cc else []
        if it.get("parsedCity"):
            loc_parts.append(it["parsedCity"])
        if it.get("location"):
            loc_parts.append(it["location"])
        location = ", ".join(loc_parts)
        job = NormalizedJob(
            external_id=self.make_external_id(self.name, it.get("id") or it.get("slug", "")),
            source=self.name,
            title=(it.get("positionName") or "").strip(),
            company=(it.get("company") or "").strip(),
            url=it.get("url") or it.get("externalApplyLink") or "",
            description=desc,
            location=location,
            remote_type=rt,
            job_type=(it.get("jobType") or [""])[0] if isinstance(it.get("jobType"), list) else "unknown",
            tags=list(dict.fromkeys(tags)),
            posted_at=parse_date(it.get("postingDateParsed") or it.get("scrapedAt")),
            raw=it,
        )
        job.language = "en"
        return job
