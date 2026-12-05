"""Jobspresso collector — WordPress RSS feed (~20 items), no auth. All jobs are remote.

`dc:creator` (feedparser `author`) is "Company<br>⚲&nbsp;Location"; the full description is in content:encoded.
"""

import html

import feedparser

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.collectors.weworkremotely import _from_struct, _strip
from jobtrawl.models import NormalizedJob, RemoteType

FEED = "https://jobspresso.co/feed/?post_type=job_listing"


class JobspressoCollector(BaseCollector):
    name = "jobspresso"

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        parsed = feedparser.parse(self.fetch(FEED).content)

        jobs: list[NormalizedJob] = []
        for entry in parsed.entries[:cap]:
            company, _, location = html.unescape(entry.get("author", "")).partition("<br>")
            content = entry.content[0].value if entry.get("content") else entry.get("summary", "")
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, entry.get("id") or entry.get("link", "")),
                    source=self.name,
                    title=(entry.get("title") or "").strip(),
                    company=company.strip(),
                    url=entry.get("link", ""),
                    description=_strip(content),
                    location=location.replace("⚲", "").replace("\xa0", " ").strip() or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    posted_at=_from_struct(entry.get("published_parsed")),
                )
            )
        return jobs
