"""RSS 2.0 feed of the newest open jobs."""

from datetime import UTC, datetime
from email.utils import format_datetime
from xml.sax.saxutils import escape

from jobtrawl.query import search_jobs


def rss(conn, *, days: int = 3, limit: int = 200, title: str = "jobtrawl: new jobs", link: str = "", **filters) -> str:
    _, jobs = search_jobs(conn, days=days, limit=limit, sort="new", with_description=True, **filters)
    items = []
    for j in jobs:
        when = _rfc822(j["first_seen_at"])
        meta = " · ".join(
            filter(
                None,
                [
                    j["company"],
                    j["location"],
                    j["remote_type"].replace("_", " "),
                    ", ".join(j["ghost"]) and f"signals: {', '.join(j['ghost'])}",
                ],
            )
        )
        body = (meta + "\n\n" + (j.get("description") or ""))[:4000]
        items.append(
            "<item>"
            f"<title>{escape(j['title'])}{escape(' — ' + j['company']) if j['company'] else ''}</title>"
            f"<link>{escape(j['url'] or '')}</link>"
            f'<guid isPermaLink="false">{j["id"]}</guid>'
            f"<category>{escape(j['source'])}</category>"
            + (f"<pubDate>{when}</pubDate>" if when else "")
            + f"<description>{escape(body)}</description>"
            "</item>"
        )
    now = format_datetime(datetime.now(UTC))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>{escape(title)}</title><link>{escape(link)}</link>"
        f"<description>Jobs first seen in the last {days} days</description>"
        f"<lastBuildDate>{now}</lastBuildDate>{''.join(items)}</channel></rss>\n"
    )


def _rfc822(iso: str | None) -> str:
    if not iso:
        return ""
    dt = datetime.fromisoformat(iso)
    return format_datetime(dt if dt.tzinfo else dt.replace(tzinfo=UTC))
