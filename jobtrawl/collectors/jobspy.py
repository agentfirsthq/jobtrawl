"""JobSpy collector — LinkedIn / Indeed / Glassdoor / Google across EU regions.

This is the single biggest coverage gap-closer: Indeed dominates volume across
DE/FR/UK/NL/ES/IT (~77% UK market share), LinkedIn is #1 for sourcing,
Glassdoor strong in UK/FR/NL. JobSpy normalizes them all behind one library
(speedyapply/JobSpy on PyPI as `python-jobspy`).

Configured by a list of search/location/site queries in config.yaml:

    jobspy:
      results_per: 25
      hours_old: 168
      searches:
        - { term: "machine learning", location: "United Kingdom", country: "UK" }
        - { term: "ml engineer",      location: "Germany",        country: "Germany" }
        - { term: "ai engineer",      location: "Netherlands",    country: "Netherlands" }
        - { term: "data engineer",    location: "France",         country: "France" }
"""

import logging

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")


class JobSpyCollector(BaseCollector):
    name = "jobspy"
    rate_limit_seconds = 1.0  # JobSpy itself handles per-site rate limits

    def collect(self, config: dict) -> list[NormalizedJob]:
        js = config.get("jobspy") or {}
        searches = js.get("searches") or []
        if not searches:
            return []

        # Imported lazily so the module load isn't tied to pandas being installed.
        import pandas as pd
        from jobspy import scrape_jobs

        results_per = js.get("results_per", 25)
        hours_old = js.get("hours_old", 168)
        jobs: list[NormalizedJob] = []

        for s in searches:
            term = s.get("term", "")
            location = s.get("location", "")
            sites = s.get("sites") or ["indeed"]
            try:
                df = scrape_jobs(
                    site_name=sites,
                    search_term=term,
                    location=location,
                    country_indeed=s.get("country", "USA"),
                    results_wanted=results_per,
                    hours_old=hours_old,
                    description_format="markdown",
                    proxies=[self.proxy] if self.proxy else None,
                )
            except Exception as exc:
                log.warning("jobspy %s/%s failed: %s", location, term, exc)
                continue
            for _, row in df.iterrows():
                try:
                    jobs.append(self._parse(row, s, pd))
                except Exception as exc:
                    log.warning("jobspy parse failed: %s", exc)
        return jobs

    def _parse(self, r, query, pd) -> NormalizedJob:
        def n(key):
            v = r.get(key)
            return None if v is None or (hasattr(pd, "isna") and pd.isna(v)) else v

        site = n("site") or "indeed"
        url = n("job_url") or n("job_url_direct") or ""
        is_remote = bool(n("is_remote") or False)
        smin, smax = n("min_amount"), n("max_amount")

        return NormalizedJob(
            external_id=self.make_external_id(self.name, f"{site}-{n('id') or url}"),
            source=f"jobspy:{site}",
            title=str(n("title") or "").strip(),
            company=str(n("company") or "").strip(),
            url=url,
            description=str(n("description") or ""),
            location=str(n("location") or query.get("location", "")),
            remote_type=RemoteType.FULLY_REMOTE if is_remote else RemoteType.UNKNOWN,
            job_type=str(n("job_type") or "unknown"),
            salary_min=int(smin) if smin is not None else None,
            salary_max=int(smax) if smax is not None else None,
            posted_at=parse_date(n("date_posted")),
            raw={"site": site, "query": query.get("term"), "location": query.get("location")},
        )
