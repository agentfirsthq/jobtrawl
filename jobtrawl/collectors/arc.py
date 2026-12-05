"""Arc.dev remote jobs. The /remote-jobs page embeds its listing in __NEXT_DATA__:
`arcJobs` (Arc's own, company hidden) and `externalJobs` (aggregated, company
named), ~30 of each. The site has no pagination or search API, so this reads
that one page; the full description comes from the job page's __NEXT_DATA__.
"""

import json
import re

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.detect.country import detect_country
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

SITE = "https://arc.dev"
_NEXT_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
_CONTRACT = {"permanent": "full-time", "fulltime": "full-time", "contract": "contract"}
# Arc lists the ISO codes of every eligible country; a list this long means a whole continent or more.
_WORLDWIDE_AT = 40


def _page_props(html: str) -> dict:
    m = _NEXT_RE.search(html)
    return json.loads(m.group(1))["props"]["pageProps"] if m else {}


class ArcCollector(BaseCollector):
    name = "arc"
    rate_limit_seconds = 0.5
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        country = (config.get("remote") or {}).get("country")
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        props = _page_props(self.fetch(f"{SITE}/remote-jobs", headers={"Accept": "text/html"}).text)

        jobs: list[NormalizedJob] = []
        seen: set[str] = set()
        for path, key in (("details", "arcJobs"), ("j", "externalJobs")):
            for it in props.get(key) or []:
                codes = it.get("requiredCountries") or []
                if it["randomKey"] in seen or len(jobs) >= cap:
                    continue
                if country and codes and not any(detect_country(c) == country for c in codes):
                    continue
                seen.add(it["randomKey"])
                jobs.append(self._parse(it, path, codes, country))
        return jobs

    def _parse(self, it: dict, path: str, codes: list[str], country: str | None) -> NormalizedJob:
        if not codes or len(codes) >= _WORLDWIDE_AT:
            location = country or "Worldwide"
        else:
            names = [n if (n := detect_country(c)) != "Unknown" else c for c in codes]
            location = country or ", ".join(names)
        tags = [c["name"] for c in it.get("categories") or []]
        if it.get("timeZone"):
            tags.append(f"tz:{it['timeZone']}")
        if it.get("overlapHours"):
            tags.append(f"overlap:{it['overlapHours']}h")
        level = it.get("experienceLevel") or next(iter(it.get("experienceLevels") or []), None)
        return NormalizedJob(
            external_id=self.make_external_id(self.name, it["randomKey"]),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=((it.get("company") or {}).get("name") or "Arc").strip(),
            url=f"{SITE}/remote-jobs/{path}/{it['urlString']}-{it['randomKey']}",
            location=location,
            remote_type=RemoteType.FULLY_REMOTE,
            job_type=_CONTRACT.get(it.get("jobType") or "", "unknown"),
            seniority=level or "unknown",
            salary_min=it.get("minAnnualSalary") or None,
            salary_max=it.get("maxAnnualSalary") or None,
            salary_currency="USD" if it.get("minAnnualSalary") or it.get("maxAnnualSalary") else None,
            tags=tags,
            posted_at=parse_date(it.get("postedAt")),
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        detail = _page_props(self.fetch(job.url, headers={"Accept": "text/html"}).text).get("job") or {}
        job.description = html_to_text(detail.get("description") or "")
        return bool(job.description)
