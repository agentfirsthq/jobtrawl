"""Collect → dedupe → cheap filters → detail fetch (new rows only) → detectors → store."""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from jobtrawl.collectors.arbeitnow import ArbeitnowCollector
from jobtrawl.collectors.arc import ArcCollector
from jobtrawl.collectors.ats import ATSCollector
from jobtrawl.collectors.base import BaseCollector
from jobtrawl.collectors.bulldogjob import BulldogjobCollector
from jobtrawl.collectors.fourdayweek import FourDayWeekCollector
from jobtrawl.collectors.himalayas import HimalayasCollector
from jobtrawl.collectors.hirify import HirifyCollector
from jobtrawl.collectors.hn import HNCollector
from jobtrawl.collectors.jobgether import JobgetherCollector
from jobtrawl.collectors.jobicy import JobicyCollector
from jobtrawl.collectors.jobspresso import JobspressoCollector
from jobtrawl.collectors.jobspy import JobSpyCollector
from jobtrawl.collectors.jobtech import JobTechCollector
from jobtrawl.collectors.justjoin import JustJoinCollector
from jobtrawl.collectors.nofluffjobs import NoFluffJobsCollector
from jobtrawl.collectors.remoteok import RemoteOKCollector
from jobtrawl.collectors.remotevibe import RemoteVibeCollector
from jobtrawl.collectors.remoteyeah import RemoteYeahCollector
from jobtrawl.collectors.remotive import RemotiveCollector
from jobtrawl.collectors.rocketjobs import RocketJobsCollector
from jobtrawl.collectors.stepstone import StepStoneCollector
from jobtrawl.collectors.telegram import TelegramCollector
from jobtrawl.collectors.theprotocol import TheProtocolCollector
from jobtrawl.collectors.vibehackers import VibeHackersCollector
from jobtrawl.collectors.weworkremotely import WeWorkRemotelyCollector
from jobtrawl.collectors.workable_search import WorkableSearchCollector
from jobtrawl.collectors.workingnomads import WorkingNomadsCollector
from jobtrawl.collectors.wttj import WelcomeToTheJungleCollector
from jobtrawl.dedup import dedupe
from jobtrawl.models import NormalizedJob, detect_language, is_dev_role
from jobtrawl.store import Store

log = logging.getLogger("pipeline")

COLLECTORS: dict[str, type[BaseCollector]] = {
    "remoteok": RemoteOKCollector,
    "remotive": RemotiveCollector,
    "hn": HNCollector,
    "himalayas": HimalayasCollector,
    "hirify": HirifyCollector,
    "jobicy": JobicyCollector,
    "arbeitnow": ArbeitnowCollector,
    "weworkremotely": WeWorkRemotelyCollector,
    "ats": ATSCollector,
    "telegram": TelegramCollector,
    "justjoin": JustJoinCollector,
    "rocketjobs": RocketJobsCollector,
    "nofluffjobs": NoFluffJobsCollector,
    "bulldogjob": BulldogjobCollector,
    "theprotocol": TheProtocolCollector,
    "jobtech": JobTechCollector,
    "wttj": WelcomeToTheJungleCollector,
    "jobspy": JobSpyCollector,
    "stepstone": StepStoneCollector,
    "remotevibe": RemoteVibeCollector,
    "vibehackers": VibeHackersCollector,
    "arc": ArcCollector,
    "fourdayweek": FourDayWeekCollector,
    "jobgether": JobgetherCollector,
    "jobspresso": JobspressoCollector,
    "remoteyeah": RemoteYeahCollector,
    "workable_search": WorkableSearchCollector,
    "workingnomads": WorkingNomadsCollector,
}


def _keep_languages(filter_cfg: dict) -> set[str] | None:
    langs = filter_cfg.get("keep_languages")
    if langs is None:
        # Backward-compat with the old english_only:bool flag
        langs = ["en"] if filter_cfg.get("english_only", True) else None
    return {l.lower() for l in langs} if langs else None


def _fresh(dt: datetime | None, cutoff: datetime) -> bool:
    # posted_at None → keep (we don't actually know it's stale). Some
    # collectors emit naive datetimes — treat them as UTC for the compare.
    if dt is None:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt >= cutoff


def fetch_details(collectors: dict[str, BaseCollector], jobs: list[NormalizedJob], config: dict) -> int:
    """Ask each collector for the fields its list endpoint omitted. Sources
    like `jobspy:indeed` / `telegram:<chan>` map to their collector by prefix."""
    by_collector: dict[str, list[NormalizedJob]] = {}
    for j in jobs:
        by_collector.setdefault(j.source.split(":", 1)[0], []).append(j)
    work = {
        name: (collectors[name], batch)
        for name, batch in by_collector.items()
        if name in collectors and collectors[name].supports_details
    }
    total = 0
    # Parallel for the same reason as _collect_all: one client and rate limit per collector.
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {name: pool.submit(c.enrich, batch, config) for name, (c, batch) in work.items()}
        for name, fut in futures.items():
            got = fut.result()
            total += got
            log.info("%s: details fetched for %d/%d new rows", name, got, len(work[name][1]))
    return total


@dataclass
class SourceResult:
    source: str
    jobs: int
    error: str | None
    warnings: list[str]
    seconds: float


@dataclass
class RunResult:
    run_id: int
    seen: int = 0
    gone: int = 0
    reposts: int = 0
    new_jobs: list[NormalizedJob] = field(default_factory=list)
    sources: list[SourceResult] = field(default_factory=list)

    @property
    def new(self) -> int:
        return len(self.new_jobs)


def _run_one(c: BaseCollector, config: dict) -> tuple[list[NormalizedJob], float]:
    t0 = time.monotonic()
    return c.run(config), time.monotonic() - t0


def _collect_all(
    collectors: dict[str, BaseCollector], config: dict, store: Store, result: RunResult
) -> list[NormalizedJob]:
    # Sources run in parallel: each collector owns its HTTP client and rate
    # limit, so threads never share state. SQLite writes stay on this thread.
    jobs: list[NormalizedJob] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {name: pool.submit(_run_one, c, config) for name, c in collectors.items()}
        for name, fut in futures.items():
            got, seconds = fut.result()
            c = collectors[name]
            src = SourceResult(name, len(got), c.last_error, c.warnings, seconds)
            store.record_source(result.run_id, name, src.jobs, src.error, src.warnings, src.seconds)
            result.sources.append(src)
            jobs += got
    return jobs


def _drop(jobs: list[NormalizedJob], keep, label: str) -> list[NormalizedJob]:
    kept = [j for j in jobs if keep(j)]
    log.info("%s: dropped %d", label, len(jobs) - len(kept))
    return kept


def _cheap_filters(
    jobs: list[NormalizedJob], filter_cfg: dict, store: Store, langs: set[str] | None
) -> list[NormalizedJob]:
    """Filters on list data only (title, tags, date, language hint), so detail
    fetches and full-text detection are spent only on rows that can survive."""
    if filter_cfg.get("dev_only", True):
        jobs = _drop(jobs, lambda j: is_dev_role(j.title, j.tags), "Dev-only filter")
    max_age = filter_cfg.get("max_age_days", 30)
    if max_age:
        cutoff = datetime.now(UTC) - timedelta(days=int(max_age))
        jobs = _drop(jobs, lambda j: _fresh(j.posted_at, cutoff), f"Age filter (>{max_age}d)")
        if stale := store.delete_stale(max_age):
            log.info("Age filter (>%dd): pruned %d stale rows from DB", max_age, stale)
    if langs:
        # Board hint, else title markers / langdetect. Runs again on full text
        # once descriptions are in.
        for j in jobs:
            j.language = (j.language_hint or "").lower()[:2] or detect_language(j.title, j.description)
        jobs = _drop(jobs, lambda j: j.language in langs, "Language filter (list data)")
    return jobs


def _language_filter(jobs: list[NormalizedJob], langs: set[str], store: Store) -> list[NormalizedJob]:
    rejected = [j for j in jobs if (j.language or "en").lower() not in langs]
    # Remembered so the next run does not re-fetch their details.
    store.remember_rejected((j.dedup_hash for j in rejected), "language")
    log.info("Language filter (full text): dropped %d (kept %s)", len(rejected), sorted(langs))
    return [j for j in jobs if (j.language or "en").lower() in langs]


def run(config: dict, store: Store) -> RunResult:
    enabled = config.get("sources", {})
    proxy = config.get("proxy") or os.getenv("JOBTRAWL_PROXY") or None
    collectors = {name: cls() for name, cls in COLLECTORS.items() if enabled.get(name, False)}
    for c in collectors.values():
        c.proxy = proxy
    result = RunResult(run_id=store.start_run())
    unique = dedupe(_collect_all(collectors, config, store, result))
    result.seen = len(unique)
    log.info("After dedupe: %d unique jobs", len(unique))
    # Before any filter: a stored row that a filter drops now is still listed.
    result.reposts = store.mark_seen(unique, result.run_id)

    filter_cfg = config.get("filter") or {}
    langs = _keep_languages(filter_cfg)
    unique = _cheap_filters(unique, filter_cfg, store, langs)
    if redetected := store.redetect_regions():
        log.info("Re-detected country/us_only on %d stored rows", redetected)

    # Only rows new to the DB go further: the store is INSERT OR IGNORE, so
    # detail fetches and detectors on known rows would be wasted.
    known = store.existing_hashes(j.dedup_hash for j in unique)
    fresh = [j for j in unique if j.dedup_hash not in known]
    log.info("New to DB: %d of %d", len(fresh), len(unique))
    # Stored rows still missing a description get the detail budget left after
    # new rows (fetch_details keeps order within a source), so gaps close over runs.
    missing = store.without_description(j.dedup_hash for j in unique if j.dedup_hash in known)
    backfill = [j for j in unique if j.dedup_hash in missing]
    fetch_details(collectors, fresh + backfill, config)
    if max_age := filter_cfg.get("max_age_days", 30):
        # Some boards give the posted date only on the detail page.
        cutoff = datetime.now(UTC) - timedelta(days=int(max_age))
        fresh = _drop(fresh, lambda j: _fresh(j.posted_at, cutoff), f"Age filter on details (>{max_age}d)")
    if backfill and (filled := store.fill_details(backfill)):
        log.info("Filled descriptions on %d stored rows", filled)
    for j in fresh:
        j._compute_detectors()
    if langs:
        fresh = _language_filter(fresh, langs, store)

    store.upsert_many(fresh, result.run_id)
    result.new_jobs = fresh
    ok_sources = {s.source for s in result.sources if s.error is None and s.jobs > 0}
    ats = collectors.get("ats")
    ok_boards = ats.ok_boards if isinstance(ats, ATSCollector) else set()
    result.gone = store.mark_gone(result.run_id, ok_sources, ok_boards)
    store.finish_run(result.run_id, result.seen, result.new, result.gone)
    log.info("New jobs stored: %d, gone since last run: %d, reposts: %d", result.new, result.gone, result.reposts)
    return result
