"""Public Telegram channels collector via the t.me/s/<channel> web preview.

No auth: Telegram exposes a static HTML preview of every public channel that
lists recent messages. We parse messages with bs4 and treat each as a job
posting candidate (raw text → needs_enrichment=True; the LLM will properly
extract title/company/role in Phase 1, same pattern as HN).

Channel list lives in a plain text file (one channel per line; @handle,
https://t.me/handle, or bare handle all accepted; # = comment).
"""

import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")
PREVIEW = "https://t.me/s/{channel}"
_HANDLE_RE = re.compile(r"^https?://t\.me/(?:s/)?", re.IGNORECASE)
_REMOTE_RE = re.compile(r"\bremote\b|\banywhere\b|\bwfh\b", re.IGNORECASE)


class TelegramCollector(BaseCollector):
    name = "telegram"
    rate_limit_seconds = 1.0

    def collect(self, config: dict) -> list[NormalizedJob]:
        tg = config.get("telegram", {}) or {}
        path_str = tg.get("channels_file")
        if not path_str:
            return []
        path = Path(path_str).resolve()
        # Raised, not logged: run() records it as the source error, so a wrong
        # path shows up in run history instead of as a silent zero.
        text = path.read_text(encoding="utf-8")

        channels = list(_iter_channels(text))
        if not channels:
            return []

        jobs: list[NormalizedJob] = []
        for ch in channels:
            try:
                jobs += self._parse_channel(ch)
            except Exception as exc:
                log.warning("telegram: %s failed: %s", ch, exc)
        return jobs

    def _parse_channel(self, channel: str) -> list[NormalizedJob]:
        if not re.match(r"^[a-zA-Z0-9_]{3,64}$", channel):
            log.warning("telegram: invalid channel handle: %s", channel)
            return []
        html = self.fetch(PREVIEW.format(channel=channel)).text
        soup = BeautifulSoup(html, "html.parser")

        out: list[NormalizedJob] = []
        for msg in soup.select(".tgme_widget_message"):
            post_id = msg.get("data-post") or ""  # "channel/123"
            text_el = msg.select_one(".tgme_widget_message_text")
            if not text_el:
                continue
            for br in text_el.find_all("br"):
                br.replace_with("\n")
            text = text_el.get_text().strip()
            if not text:
                continue

            first_line = text.splitlines()[0][:140]
            link = next(
                (a["href"] for a in text_el.find_all("a") if a.get("href", "").startswith("http")),
                None,
            )
            permalink = f"https://t.me/{post_id}" if post_id else f"https://t.me/{channel}"
            time_el = msg.select_one("time[datetime]")
            posted = parse_date(time_el["datetime"]) if time_el else None

            out.append(
                NormalizedJob(
                    external_id=self.make_external_id(self.name, post_id or f"{channel}/{first_line}"),
                    source=f"telegram:{channel}",
                    title=first_line,
                    company="",
                    url=link or permalink,
                    description=text,
                    location="",
                    remote_type=RemoteType.FULLY_REMOTE if _REMOTE_RE.search(text) else RemoteType.UNKNOWN,
                    posted_at=posted,
                    needs_enrichment=True,
                    raw={"channel": channel, "post_id": post_id, "permalink": permalink},
                )
            )
        return out


def _iter_channels(text: str):
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()  # strip inline comments
        if not line:
            continue
        handle = _HANDLE_RE.sub("", line).lstrip("@").rstrip("/")
        if handle:
            yield handle
