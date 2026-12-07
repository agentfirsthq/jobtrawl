"""StepStone.de collector — DACH-dominant private board.

StepStone is server-rendered; job data is embedded in the HTML as
`window.__PRELOADED_STATE__["app-unifiedResultlist"] = {...}`. We GET the
search page, walk balanced braces to extract that JSON object, and parse 25
items per page.

Uses a dedicated httpx client (browser-like headers, short timeout, single
attempt) — StepStone is known to slow-roll non-browser UAs; we'd rather a
search term fail fast than block the whole pipeline.

Configured by a list of search terms in config.yaml:

    stepstone:
      searches: ["machine-learning", "ai-engineer", "data-engineer"]
      pages: 2
"""

import json
import logging

import httpx

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")
BASE = "https://www.stepstone.de"
NEEDLE = 'window.__PRELOADED_STATE__["app-unifiedResultlist"] = '

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}


class StepStoneCollector(BaseCollector):
    name = "stepstone"
    rate_limit_seconds = 1.0

    def collect(self, config: dict) -> list[NormalizedJob]:
        ss = config.get("stepstone") or {}
        searches = ss.get("searches") or ["machine-learning", "ai-engineer", "data-engineer"]
        pages = ss.get("pages", 2)

        jobs: list[NormalizedJob] = []
        # Single client to reuse the connection / cookies the first response sets.
        with httpx.Client(headers=_HEADERS, follow_redirects=True, timeout=15.0, proxy=self.proxy) as client:
            for term in searches:
                for page in range(1, pages + 1):
                    self._throttle()
                    url = f"{BASE}/jobs/{term}" + (f"?page={page}" if page > 1 else "")
                    try:
                        html = client.get(url).text
                    except httpx.TimeoutException:
                        log.warning("stepstone %s page %d: timed out, skipping rest of this term", term, page)
                        break
                    except Exception as exc:
                        log.warning("stepstone %s page %d: %s", term, page, exc)
                        break
                    items = _extract_items(html)
                    if not items:
                        if "Challenge Validation" in html and not jobs:
                            # Bot wall: report it in source health instead of a silent 0.
                            raise RuntimeError("blocked by a bot challenge page; set a proxy to retry")
                        break
                    for it in items:
                        jobs.append(self._parse(it))
                    if len(items) < 25:
                        break
        return jobs

    def _parse(self, it: dict) -> NormalizedJob:
        path = it.get("url") or ""
        url = (BASE + path) if path.startswith("/") else path
        remote = bool(it.get("workFromHome"))
        salary = it.get("salary") or {}
        smin = salary.get("from") if isinstance(salary, dict) else None
        smax = salary.get("to") if isinstance(salary, dict) else None

        return NormalizedJob(
            external_id=self.make_external_id(self.name, str(it.get("id") or path)),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=(it.get("companyName") or "").strip(),
            url=url,
            location=str(it.get("location") or ""),
            remote_type=RemoteType.FULLY_REMOTE if remote else RemoteType.UNKNOWN,
            salary_min=int(smin) if isinstance(smin, (int, float)) else None,
            salary_max=int(smax) if isinstance(smax, (int, float)) else None,
            posted_at=parse_date(it.get("datePosted")),
            raw={"id": it.get("id"), "harmonisedId": it.get("harmonisedId")},
        )


def _extract_items(html: str) -> list[dict]:
    """Pull the JSON object after `[\"app-unifiedResultlist\"] = ` by balancing braces."""
    i = html.find(NEEDLE)
    if i < 0:
        return []
    start = i + len(NEEDLE)
    depth = 0
    j = start
    while j < len(html):
        c = html[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    try:
        data = json.loads(html[start : j + 1])
    except json.JSONDecodeError:
        return []
    return (data.get("searchResults") or {}).get("items") or []
