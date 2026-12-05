"""Shared collector for Group One job boards (justjoin.it, rocketjobs.pl).

Both run on the same backend with identical schema, differing only by host
and public URL prefix. Since 2026-09 the JSON API is served same-origin:
    GET https://{host}/api/candidate-api/offers?sortBy=publishedAt&orderBy=descending
        &from={offset}&itemsCount={n}                    → {"data": [...], "meta": {...}}
    GET https://{host}/api/candidate-api/offers/{slug}   → full offer incl. HTML `body`
(the old api.{host}/v2/user-panel/... host answers 503 for everything).
"""

import logging

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")

_WORKPLACE = {
    "remote": RemoteType.FULLY_REMOTE,
    "hybrid": RemoteType.HYBRID,
    "office": RemoteType.ONSITE,
}


class GroupOneCollector(BaseCollector):
    host = ""            # e.g. "justjoin.it"
    url_prefix = ""      # public offer URL prefix, slug appended
    limit_key = ""       # config.limits key for the per-run cap
    rate_limit_seconds = 0.5
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get(self.limit_key, 200)
        return [self._parse(item) for item in self._iter_offers(limit)]

    def _iter_offers(self, max_items: int, per_page: int = 100):
        offset = 0
        fetched = 0
        while fetched < max_items:
            url = (
                f"https://{self.host}/api/candidate-api/offers"
                f"?sortBy=publishedAt&orderBy=descending&from={offset}&itemsCount={per_page}"
            )
            data = self.fetch(url, headers=self._headers()).json()
            items = data.get("data") or []
            if not items:
                break
            for item in items:
                yield item
                fetched += 1
                if fetched >= max_items:
                    return
            offset += len(items)

    def _headers(self) -> dict:
        return {"Accept": "application/json", "Referer": f"https://{self.host}/"}

    def _parse(self, item: dict) -> NormalizedJob:
        skills = _flatten_skills(item.get("requiredSkills")) + _flatten_skills(item.get("niceToHaveSkills"))
        salary_min = salary_max = None
        # One employmentTypes entry per currency (originals + conversions); take USD.
        for et in item.get("employmentTypes") or []:
            if (et.get("currency") or "").upper() != "USD":
                continue
            mult = 12 if (et.get("unit") or "").lower() == "month" else 1
            if et.get("from"):
                salary_min = round(float(et["from"]) * mult)
            if et.get("to"):
                salary_max = round(float(et["to"]) * mult)
            break

        workplace = (item.get("workplaceType") or "").lower()
        remote_type = _WORKPLACE.get(workplace, RemoteType.UNKNOWN)
        cities = [loc.get("city") for loc in (item.get("locations") or []) if loc.get("city")]
        location = ", ".join(dict.fromkeys(cities)) or (item.get("city") or "")

        return NormalizedJob(
            external_id=self.make_external_id(self.name, item.get("guid") or item.get("slug", "")),
            source=self.name,
            title=(item.get("title") or "").strip(),
            company=(item.get("companyName") or "").strip(),
            url=f"{self.url_prefix}{item.get('slug', '')}",
            location=location,
            remote_type=remote_type,
            job_type=_humanize(item.get("workingTime")),
            seniority=_humanize(item.get("experienceLevel")),
            salary_min=salary_min,
            salary_max=salary_max,
            tags=skills,
            posted_at=parse_date(item.get("publishedAt")),
            raw={"guid": item.get("guid"), "slug": item.get("slug")},
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        slug = job.raw.get("slug") or job.url.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            return False
        d = self.fetch(
            f"https://{self.host}/api/candidate-api/offers/{slug}", headers=self._headers(),
        ).json()
        body = html_to_text(d.get("body") or "")
        if not body:
            return False
        parts = [body]
        about = (d.get("companyProfileShortDescription") or "").strip()
        if about:
            parts.append("About the company:\n" + html_to_text(about))
        job.description = "\n\n".join(parts)
        return True


def _flatten_skills(value) -> list[str]:
    if not value:
        return []
    out: list[str] = []
    if isinstance(value, list):
        for v in value:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, dict):
                name = v.get("name") or v.get("skill") or v.get("value")
                if name:
                    out.append(str(name))
    return out


def _humanize(value) -> str:
    if not value:
        return "unknown"
    return str(value).replace("_", " ").replace("-", " ").title()
