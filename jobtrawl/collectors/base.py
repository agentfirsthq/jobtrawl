"""Base collector: rate-limited fetch, retry, and per-source error isolation."""

import hashlib
import html
import logging
import re
import time

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from jobtrawl.models import NormalizedJob

log = logging.getLogger("collector")

_UA = "Mozilla/5.0 (compatible; JobSearchBot/0.1; +local)"
_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_RE = re.compile(r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|table|section|article)\b[^>]*>", re.IGNORECASE)


def html_to_text(raw: str) -> str:
    """Flatten board HTML to readable plain text, keeping paragraph breaks."""
    if not raw:
        return ""
    text = html.unescape(_TAG_RE.sub(" ", _BLOCK_RE.sub("\n", raw)))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\s*\n\s*(?:\n\s*)*", "\n", text).strip()


class _RateLimited(Exception):
    """Raised on HTTP 429 so tenacity backs off and retries."""


class BaseCollector:
    name: str = "base"
    enabled: bool = True
    rate_limit_seconds: float = 1.0
    # True when the list endpoint omits the description and fetch_detail()
    # knows how to get it. The pipeline calls enrich() only for rows that
    # are new to the DB, so the per-row cost is paid once.
    supports_details: bool = False
    # Set by the pipeline from `proxy:` in config or JOBTRAWL_PROXY.
    proxy: str | None = None

    def __init__(self) -> None:
        self._last_request = 0.0
        self._client: httpx.Client | None = None
        self.last_error: str | None = None
        self.warnings: list[str] = []

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30, follow_redirects=True, proxy=self.proxy)
        return self._client

    def collect(self, config: dict) -> list[NormalizedJob]:
        raise NotImplementedError

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request = time.monotonic()

    @retry(
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=2, max=15),
        retry=retry_if_exception_type(
            (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError, _RateLimited)
        ),
        reraise=True,
    )
    def fetch(self, url: str, method: str = "GET", **kwargs) -> httpx.Response:
        self._throttle()
        headers = {"User-Agent": _UA, "Accept": "application/json, */*", **kwargs.pop("headers", {})}
        client = self._get_client()
        resp = client.request(method, url, headers=headers, **kwargs)
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                time.sleep(min(int(retry_after), 30))
            raise _RateLimited(f"429 from {url}")
        resp.raise_for_status()
        return resp

    def fetch_detail(self, job: NormalizedJob) -> bool:
        """Fill fields the list endpoint omitted (description, remote mode…)
        in place. Return True when something was written."""
        return False

    def enrich(self, jobs: list[NormalizedJob], config: dict) -> int:
        """Run fetch_detail over `jobs` (capped per run), isolating per-row errors."""
        if not self.supports_details or not jobs:
            return 0
        cap = int(config.get("limits", {}).get("detail_max_per_source", 150))
        done = 0
        try:
            for job in jobs[:cap]:
                try:
                    if self.fetch_detail(job):
                        done += 1
                except _RateLimited:
                    # Retries already backed off; the rest would only burn minutes on 429s.
                    log.warning("%s: rate limited, details stopped after %d rows", self.name, done)
                    break
                except Exception as exc:
                    log.warning("%s: detail failed for %r (%s)", self.name, job.title[:50], exc)
        finally:
            if self._client is not None:
                self._client.close()
                self._client = None
        if len(jobs) > cap:
            log.info("%s: detail cap %d hit, %d rows stored without description",
                     self.name, cap, len(jobs) - cap)
        return done

    @staticmethod
    def make_external_id(source: str, key: str) -> str:
        return f"{source}_" + hashlib.sha256(key.encode()).hexdigest()[:16]

    def run(self, config: dict) -> list[NormalizedJob]:
        """Collect with errors isolated. `last_error` and `warnings` feed the
        source-health report."""
        self.last_error = None
        self.warnings = []
        if not self.enabled:
            return []
        try:
            jobs = self.collect(config)
            log.info("%s: %d jobs", self.name, len(jobs))
            return jobs
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"[:500]
            log.warning("%s: failed (%s) — skipping", self.name, exc)
            return []
        finally:
            if self._client is not None:
                self._client.close()
                self._client = None
