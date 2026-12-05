"""We Work Remotely collector — RSS feeds, no auth. Remote-only board.

Pulls multiple category feeds (programming is the default; more can be added in config).
"""

import html
import re
from datetime import UTC, datetime

import feedparser

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType

FEEDS = {
    "programming": "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    "devops": "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
}
_TAG_RE = re.compile(r"<[^>]+>")


class WeWorkRemotelyCollector(BaseCollector):
    name = "weworkremotely"

    def collect(self, config: dict) -> list[NormalizedJob]:
        feeds = config.get("limits", {}).get("wwr_feeds", ["programming", "devops"])
        jobs: list[NormalizedJob] = []
        for key in feeds:
            url = FEEDS.get(key)
            if not url:
                continue
            parsed = feedparser.parse(self.fetch(url).content)
            for entry in parsed.entries:
                raw_title = (entry.get("title") or "").strip()
                company, _, role = raw_title.partition(":")
                jobs.append(
                    NormalizedJob(
                        external_id=self.make_external_id(self.name, entry.get("id") or entry.get("link", "")),
                        source=self.name,
                        title=(role.strip() or raw_title),
                        company=company.strip() if role else "",
                        url=entry.get("link", ""),
                        description=_strip(entry.get("summary", "")),
                        location=entry.get("region", "") or "Remote",
                        remote_type=RemoteType.FULLY_REMOTE,
                        posted_at=_from_struct(entry.get("published_parsed")),
                        raw={"feed": key},
                    )
                )
        return jobs


def _strip(raw: str) -> str:
    return re.sub(r"\s+\n", "\n", html.unescape(_TAG_RE.sub(" ", raw or ""))).strip()


def _from_struct(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime(*value[:6], tzinfo=UTC)
    except (TypeError, ValueError):
        return None
