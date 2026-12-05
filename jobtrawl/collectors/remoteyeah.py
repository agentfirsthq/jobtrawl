"""RemoteYeah collector — RSS feed (~190 items), no auth. All jobs are remote.

The description starts with a bullet list ("Skills:", "Experiences:", "Locations: Canada (Remote), ...");
the `<location>` element is only a fallback for items without a Locations line.
"""

import re

import feedparser

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.collectors.weworkremotely import _from_struct, _strip
from jobtrawl.models import NormalizedJob, RemoteType

FEED = "https://remoteyeah.com/rss.xml"


class RemoteYeahCollector(BaseCollector):
    name = "remoteyeah"

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = int(config.get("limits", {}).get(f"{self.name}_max", 200))
        parsed = feedparser.parse(self.fetch(FEED).content)

        jobs: list[NormalizedJob] = []
        for entry in parsed.entries[:cap]:
            summary = entry.get("summary", "")
            company = (entry.get("company") or "").strip()
            title = re.sub(r"^Remote\s+", "", (entry.get("title") or "").strip())
            if company and title.endswith(f" at {company}"):
                title = title[: -len(f" at {company}")]
            location = re.sub(r"\s*\((?:Remote|Hybrid|Onsite)\)", "", _field(summary, "Locations"))
            jobs.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, entry.get("id") or entry.get("link", "")),
                    source=self.name,
                    title=title,
                    company=company,
                    url=entry.get("link", "").split("?")[0],
                    description=_strip(summary),
                    location=location or entry.get("location") or "Remote",
                    remote_type=RemoteType.FULLY_REMOTE,
                    job_type=_field(summary, "Employments") or "unknown",
                    seniority=_field(summary, "Experiences") or "unknown",
                    tags=[s.strip() for s in _field(summary, "Skills").split(",") if s.strip()],
                    posted_at=_from_struct(entry.get("published_parsed")),
                )
            )
        return jobs


def _field(summary: str, label: str) -> str:
    m = re.search(rf"{label}:\s*([^<]*)", summary)
    return m.group(1).strip() if m else ""
