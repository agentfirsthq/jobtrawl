"""Check whether stored postings are still open by fetching their pages."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

log = logging.getLogger("liveness")

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
_CLOSED_RE = re.compile(
    r"no longer (?:accepting applications|available|open|active)|position has been filled"
    r"|job (?:posting )?(?:is )?(?:not found|has expired|expired|closed)|this (?:job|posting|position) (?:has )?(?:closed|expired)"
    r"|nicht mehr verf[üu]gbar|stellenanzeige ist nicht mehr|n'est plus disponible",
    re.IGNORECASE,
)


def check_url(client: httpx.Client, url: str) -> bool | None:
    """True = open, False = closed, None = could not tell."""
    try:
        resp = client.get(url)
    except httpx.HTTPError:
        return None
    if resp.status_code in (404, 410):
        return False
    if resp.status_code >= 400:
        return None
    # Greenhouse sends closed postings back to the board with ?error=true.
    if "error=true" in str(resp.url):
        return False
    return not _CLOSED_RE.search(resp.text[:200_000])


def check_many(rows: list[tuple[str, str]], proxy: str | None = None, workers: int = 8) -> list[tuple[str, bool]]:
    """rows = [(dedup_hash, url)] → [(dedup_hash, is_open)] for rows with a verdict."""
    with (
        httpx.Client(timeout=20, follow_redirects=True, proxy=proxy, headers={"User-Agent": _UA}) as client,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        verdicts = list(pool.map(lambda r: check_url(client, r[1]), rows))
    return [(h, v) for (h, _), v in zip(rows, verdicts) if v is not None]
