"""Bulldogjob, Polish IT board. Reads the remote listing pages
(https://bulldogjob.com/companies/jobs/s/city,Remote) from their embedded
Next.js data, 50 jobs a page; the job page's JobPosting JSON-LD supplies the
description, posted date and the countries a remote hire must live in.
"""

import json
import re

from jobtrawl.collectors.base import BaseCollector, html_to_text
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

SITE = "https://bulldogjob.com"
LISTING = f"{SITE}/companies/jobs/s/city,Remote"
_NEXT_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.DOTALL)
_LD_RE = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.DOTALL)
_EMPLOYMENT = {"full_time": "full-time", "part_time": "part-time", "contract": "contract", "internship": "intern"}


def _monthly_range(money: str | None) -> tuple[int | None, int | None]:
    """'5 500 - 6 500' (a monthly range) -> yearly (66000, 78000)."""
    nums = [int(re.sub(r"\D", "", n)) for n in re.findall(r"\d[\d  ]*", money or "")]
    if not nums:
        return None, None
    return nums[0] * 12, nums[-1] * 12


class BulldogjobCollector(BaseCollector):
    name = "bulldogjob"
    rate_limit_seconds = 0.5
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        pages = config.get("limits", {}).get("bulldogjob_pages", 3)
        jobs: list[NormalizedJob] = []
        for page in range(1, pages + 1):
            url = LISTING if page == 1 else f"{LISTING}/page,{page}"
            m = _NEXT_RE.search(self.fetch(url).text)
            props = json.loads(m.group(1))["props"]["pageProps"] if m else {}
            items = props.get("jobs") or []
            jobs += [self._parse(it) for it in items]
            if len(items) < 50 or len(jobs) >= int(props.get("totalCount") or 0):
                break
        return jobs

    def _parse(self, it: dict) -> NormalizedJob:
        salary = it.get("denominatedSalaryLong") or {}
        lo, hi = _monthly_range(salary.get("money"))
        return NormalizedJob(
            external_id=self.make_external_id(self.name, it["id"]),
            source=self.name,
            title=(it.get("position") or "").strip(),
            company=((it.get("company") or {}).get("name") or "").strip(),
            url=f"{SITE}/companies/jobs/{it['id']}",
            location=it.get("city") or "",
            remote_type=RemoteType.FULLY_REMOTE if it.get("remote") else RemoteType.UNKNOWN,
            seniority=it.get("experienceLevel") or "unknown",
            job_type=_EMPLOYMENT.get(it.get("employmentType") or "", "unknown"),
            salary_min=lo,
            salary_max=hi,
            salary_currency=salary.get("currency") if lo else None,
            tags=list(it.get("technologyTags") or []),
            language_hint=it.get("locale") or "",
            raw={"id": it["id"]},
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        for m in _LD_RE.finditer(self.fetch(job.url).text):
            try:
                d = json.loads(m.group(1))
            except json.JSONDecodeError:
                continue
            if d.get("@type") != "JobPosting":
                continue
            job.description = html_to_text(d.get("description") or "")
            job.posted_at = parse_date(d.get("datePosted")) or job.posted_at
            req = d.get("applicantLocationRequirements") or []
            countries = [c.get("name", "") for c in (req if isinstance(req, list) else [req]) if isinstance(c, dict)]
            if countries and not job.location:
                job.location = ", ".join(filter(None, countries))
            return bool(job.description)
        return False
