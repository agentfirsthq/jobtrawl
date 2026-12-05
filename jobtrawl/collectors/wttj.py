"""Welcome to the Jungle collector — pan-EU startup-focused IT board.

Uses WTTJ's public Algolia index (app id + read-only API key are exposed in
the frontend bundle and intended for browser use). The API key can be set
via the WTTJ_ALGOLIA_KEY env var (for deployments). The default is the
public read-only key from the frontend bundle.

Algolia hits carry no description; fetch_detail() reads the public JSON at
api.welcometothejungle.com/api/v1/organizations/<org>/jobs/<slug> for rows
the pipeline is about to store. Hits do carry `language`, which we pass as a
hint so French/German postings are dropped before any detail request.
"""

import logging
import os
import re

import httpx

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")

ORIGIN = "https://www.welcometothejungle.com"
API_HOST = "https://csekhvms53-dsn.algolia.net"
INDEX = "wk_cms_jobs_production"
DETAIL_API = "https://api.welcometothejungle.com/api/v1/organizations/{org}/jobs/{slug}"
_JOB_URL_RE = re.compile(r"/companies/([^/]+)/jobs/([^/?#]+)")
APP_ID = "CSEKHVMS53"
API_KEY = os.getenv("WTTJ_ALGOLIA_KEY") or "4bd8f6215d0cc52b26430765769e65a0"

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0 Safari/537.36"
)

_REMOTE = {
    "full": RemoteType.FULLY_REMOTE,
    "fulltime": RemoteType.FULLY_REMOTE,
    "partial": RemoteType.HYBRID,
    "punctual": RemoteType.HYBRID,
    "none": RemoteType.ONSITE,
    "no": RemoteType.ONSITE,
}


class WelcomeToTheJungleCollector(BaseCollector):
    name = "wttj"
    rate_limit_seconds = 0.5
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("wttj_max", 200)
        per_page = 50
        jobs: list[NormalizedJob] = []
        headers = {
            "User-Agent": UA,
            "Referer": ORIGIN + "/",
            "Origin": ORIGIN,
            "Content-Type": "application/x-www-form-urlencoded",
            "x-algolia-api-key": API_KEY,
            "x-algolia-application-id": APP_ID,
        }
        with httpx.Client(timeout=30, headers=headers, proxy=self.proxy) as client:
            page = 0
            while len(jobs) < limit:
                self._throttle()
                resp = client.post(
                    f"{API_HOST}/1/indexes/{INDEX}/query",
                    json={"query": "", "hitsPerPage": per_page, "page": page},
                )
                if resp.status_code != 200:
                    log.warning("wttj page %d: HTTP %d", page, resp.status_code)
                    break
                hits = (resp.json() or {}).get("hits") or []
                if not hits:
                    break
                for h in hits:
                    jobs.append(self._parse(h))
                    if len(jobs) >= limit:
                        break
                if len(hits) < per_page:
                    break
                page += 1
        return jobs

    def _parse(self, h: dict) -> NormalizedJob:
        org = h.get("organization") or {}
        company = (org.get("name") or "").strip()
        org_slug = org.get("slug", "")
        slug = h.get("slug", "")
        url = (
            f"{ORIGIN}/en/companies/{org_slug}/jobs/{slug}"
            if org_slug and slug else ORIGIN
        )
        office = h.get("office") or {}
        location = ", ".join(p for p in (office.get("city"), office.get("country")) if p)

        remote_type = _REMOTE.get(str(h.get("remote") or "").lower(), RemoteType.UNKNOWN)

        ctn = h.get("contract_type_names")
        job_type = (ctn.get("en") if isinstance(ctn, dict) else None) or "unknown"

        # Sectors describe the company ("AI / Machine Learning"), not the role,
        # and used to let non-dev titles through the dev-only filter — keep only
        # the profession.
        tags: list[str] = []
        prof = h.get("profession_name")
        if isinstance(prof, dict):
            # multilingual dict — pick English then any other usable value
            pname = prof.get("en") or next(
                (v for v in prof.values() if isinstance(v, str) and v.strip()), None,
            )
            if pname:
                tags.append(str(pname))
        elif isinstance(prof, str) and prof.strip():
            tags.append(prof.strip())

        return NormalizedJob(
            external_id=self.make_external_id(
                self.name, str(h.get("objectID") or h.get("reference") or slug)
            ),
            source=self.name,
            title=(h.get("name") or "").strip(),
            company=company,
            url=url,
            location=location,
            remote_type=remote_type,
            job_type=job_type,
            tags=tags,
            posted_at=parse_date(h.get("published_at")),
            language_hint=str(h.get("language") or ""),
            raw={"objectID": h.get("objectID"), "slug": slug, "org_slug": org_slug},
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        org, slug = job.raw.get("org_slug"), job.raw.get("slug")
        if not (org and slug):
            m = _JOB_URL_RE.search(job.url or "")
            if not m:
                return False
            org, slug = m.group(1), m.group(2)
        d = self.fetch(DETAIL_API.format(org=org, slug=slug), headers={"Accept": "application/json"}).json()
        j = d.get("job") if isinstance(d, dict) else None
        if not isinstance(j, dict):
            return False
        parts = []
        for label, key in (("", "description"), ("Preferred experience:", "profile"), ("About the company:", "company_summary")):
            text = html_to_text(j.get(key) or "")
            if text:
                parts.append(f"{label}\n{text}" if label else text)
        if not parts:
            return False
        job.description = "\n\n".join(parts)
        if j.get("language"):
            job.language_hint = str(j["language"])
        rt = _REMOTE.get(str(j.get("remote") or "").lower())
        if rt is not None:
            job.remote_type = rt
        skills = [s.get("name", {}).get("en") if isinstance(s, dict) else s for s in (j.get("skills") or [])]
        job.tags = list(dict.fromkeys([*job.tags, *[s for s in skills if isinstance(s, str) and s]]))
        return True
