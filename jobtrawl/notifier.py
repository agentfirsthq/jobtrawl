"""Telegram notifications via the Bot API (one-shot, no long-running bot yet).

"""

import html
import logging
import os
import sqlite3
import time

import httpx

log = logging.getLogger("notifier")

MAX_CHARS = 3500   # well under Telegram's 4096 limit, leaving room for the header
MAX_PER_MSG = 10


def _format_job(row: sqlite3.Row) -> str:
    title = html.escape((row["title"] or "")[:140])
    company = html.escape((row["company"] or "—")[:80])
    source = html.escape(row["source"] or "")
    url = html.escape((row["url"] or "")[:300])
    return f"• <b>{title}</b> @ {company} <i>[{source}]</i>\n{url}"


def _batches(rows: list[sqlite3.Row]) -> list[list[sqlite3.Row]]:
    """Group rows into messages that stay under Telegram's size limit."""
    out: list[list[sqlite3.Row]] = []
    batch: list[sqlite3.Row] = []
    size = 0
    for row in rows:
        block = len(_format_job(row)) + 2
        if batch and (size + block > MAX_CHARS or len(batch) >= MAX_PER_MSG):
            out.append(batch)
            batch, size = [], 0
        batch.append(row)
        size += block
    if batch:
        out.append(batch)
    return out


def send_new_jobs(rows: list[sqlite3.Row]) -> list[str]:
    """Push job rows to Telegram. Returns dedup_hashes that were sent."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.warning("Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID). Skipping push.")
        return []
    if not rows:
        return []

    sent: list[str] = []

    with httpx.Client(base_url="https://api.telegram.org", timeout=30) as client:
        path = f"/bot{token}/sendMessage"
        for n, batch in enumerate(_batches(rows)):
            text = f"<b>{len(batch)} new remote roles</b>\n\n" + "\n\n".join(_format_job(r) for r in batch)
            try:
                resp = client.post(
                    path,
                    json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                          "disable_web_page_preview": True},
                )
                resp.raise_for_status()
                sent.extend(r["dedup_hash"] for r in batch)
            except Exception:
                log.warning("Telegram send failed for batch %d", n)
            time.sleep(0.5)  # stay under Telegram rate limits

    log.info("Pushed %d/%d jobs to Telegram", len(sent), len(rows))
