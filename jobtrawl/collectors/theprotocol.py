"""theprotocol.it collector — Polish IT board (Pracuj Group / The Protocol).

Two-step API call (reverse-engineered via a live browser session — see notes):
  1. GET https://apus-api.theprotocol.it/csrf-token  → server sets XSRF-TOKEN cookie.
  2. POST .../offers/_search?pageNumber=N&orderby.field=Relevance&pageSize=M
     with x-xsrf-token header (= cookie value) + Origin/Referer +
     x-application-name/version headers; body is a filter object (empty arrays = all jobs).

The list omits the offer text, so fetch_detail() reads GET .../offers/<slug>
(plain GET, no CSRF needed) and joins its `textSections`. The list does carry
`aboutProject` (short project blurb) and `language`, which we keep.

List items carry `salary` as {from?, to, currency: "zł", timeUnit}; it is stored
as a yearly figure in PLN, the convention other collectors follow.
"""

import logging

import httpx

from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import PERIODS_PER_YEAR, NormalizedJob, RemoteType, parse_date

log = logging.getLogger("collector")

API_HOST = "https://apus-api.theprotocol.it"
ORIGIN = "https://theprotocol.it"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0 Safari/537.36"
APP_HEADERS = {
    "Origin": ORIGIN,
    "Referer": ORIGIN + "/",
    "x-application-name": "theprotocol-home",
    "x-application-version": "4.4.1338",
}
EMPTY_FILTER = {
    "cities": [],
    "isSupportingUkraine": False,
    "keywords": [],
    "onlyWithProjectDescription": False,
    "positionLevelIds": [],
    "regionsOfWorld": [],
    "specializationsCodes": [],
    "expectedTechnologies": [],
    "typesOfContractIds": [],
    "workModeCodes": [],
}
_REMOTE = {
    "remote": RemoteType.FULLY_REMOTE,
    "hybrid": RemoteType.HYBRID,
    "office": RemoteType.ONSITE,
    "onsite": RemoteType.ONSITE,
}

# timeUnit.longForm, in English or Polish depending on the offer.
_PERIODS = {
    "yearly": "year",
    "rocznie": "year",
    "monthly": "month",
    "miesięcznie": "month",
    "weekly": "week",
    "tygodniowo": "week",
    "daily": "day",
    "dziennie": "day",
    "hourly": "hour",
    "godzinowo": "hour",
}
_CURRENCIES = {"zł": "PLN", "€": "EUR", "$": "USD"}


def _salary(value) -> tuple[int | None, int | None, str | None]:
    if not isinstance(value, dict):
        return None, None, None
    unit = str((value.get("timeUnit") or {}).get("longForm") or "").lower()
    factor = PERIODS_PER_YEAR.get(_PERIODS.get(unit, ""))
    lo, hi = value.get("from"), value.get("to")
    if not factor or not (lo or hi):
        return None, None, None
    currency = str(value.get("currency") or "")
    return (
        round(lo * factor) if lo else None,
        round(hi * factor) if hi else None,
        _CURRENCIES.get(currency, currency.upper() or None),
    )


def _text(value) -> str:
    """aboutProject comes as a string, a list of strings/dicts, or nothing."""
    if not value:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return "\n".join(_text(v) for v in value.values() if _text(v))
    if isinstance(value, (list, tuple)):
        return "\n".join(_text(v) for v in value if _text(v))
    return str(value).strip()


class TheProtocolCollector(BaseCollector):
    name = "theprotocol"
    rate_limit_seconds = 0.8
    supports_details = True

    def collect(self, config: dict) -> list[NormalizedJob]:
        limit = config.get("limits", {}).get("theprotocol_max", 200)
        per_page = 50
        jobs: list[NormalizedJob] = []

        # Use a fresh httpx.Client to hold the cookie jar (XSRF + Cloudflare cookies)
        # for the duration of this run; can't reuse base.fetch since we need POST + cookies.
        with httpx.Client(timeout=30, headers={"User-Agent": UA}, proxy=self.proxy) as client:
            client.get(API_HOST + "/csrf-token", headers=APP_HEADERS)
            xsrf = client.cookies.get("XSRF-TOKEN")
            if not xsrf:
                log.warning("theprotocol: failed to obtain XSRF-TOKEN cookie")
                return []
            headers = {
                **APP_HEADERS,
                "Accept": "application/json",
                "Content-Type": "application/json",
                "x-xsrf-token": xsrf,
            }
            page = 1
            while len(jobs) < limit:
                self._throttle()
                url = f"{API_HOST}/offers/_search?pageNumber={page}&orderby.field=Relevance&pageSize={per_page}"
                resp = client.post(url, headers=headers, json=EMPTY_FILTER)
                if resp.status_code != 200:
                    log.warning("theprotocol page %d: HTTP %d", page, resp.status_code)
                    break
                offers = (resp.json() or {}).get("offers") or []
                if not offers:
                    break
                for it in offers:
                    jobs.append(self._parse(it))
                    if len(jobs) >= limit:
                        break
                if len(offers) < per_page:
                    break
                page += 1
        return jobs

    def _parse(self, it: dict) -> NormalizedJob:
        modes = [str(m).lower() for m in (it.get("workModes") or [])]
        remote_type = next((_REMOTE[m] for m in modes if m in _REMOTE), RemoteType.UNKNOWN)

        cities = ", ".join(w.get("city") for w in (it.get("workplace") or []) if isinstance(w, dict) and w.get("city"))
        levels = ", ".join(p.get("value", "") for p in (it.get("positionLevels") or []) if isinstance(p, dict))
        contracts = ", ".join(c.get("value", "") for c in (it.get("typesOfContracts") or []) if isinstance(c, dict))

        salary_min, salary_max, salary_currency = _salary(it.get("salary"))
        slug = it.get("offerUrlName", "")
        url = f"{ORIGIN}/praca/{slug}" if slug else ORIGIN

        return NormalizedJob(
            external_id=self.make_external_id(self.name, str(it.get("id") or slug)),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=(it.get("employer") or "").strip(),
            url=url,
            description=_text(it.get("aboutProject")),
            location=cities,
            remote_type=remote_type,
            job_type=contracts or "unknown",
            seniority=levels or "unknown",
            tags=list(it.get("technologies") or []),
            posted_at=parse_date(it.get("publicationDateUtc")),
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            language_hint=str(it.get("language") or ""),
            raw={"id": it.get("id"), "slug": slug},
        )

    def fetch_detail(self, job: NormalizedJob) -> bool:
        slug = job.raw.get("slug") or job.url.split("/praca/", 1)[-1]
        if not slug or slug == job.url:
            return False
        d = self.fetch(
            f"{API_HOST}/offers/{slug}",
            headers={**APP_HEADERS, "Accept": "application/json", "User-Agent": UA},
        ).json()
        sections = []
        for s in d.get("textSections") or []:
            text = (s.get("plainText") or "").strip()
            if text:
                sections.append(text)
        if not sections:
            return False
        head = job.description.strip()
        job.description = (head + "\n\n" if head else "") + "\n\n".join(sections)
        if d.get("language"):
            job.language_hint = str(d["language"])
        return True
