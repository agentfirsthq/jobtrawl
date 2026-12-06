"""Collect tech job postings from job boards and company ATS pages.

from jobtrawl import collect
jobs = collect(["remoteok", "remotive"], ats={"greenhouse": ["anthropic"]})
"""

from jobtrawl.models import NormalizedJob
from jobtrawl.store import Store

__all__ = ["DEFAULT_SOURCES", "NormalizedJob", "Store", "collect", "sources"]

# Sources that work with no keys and no per-source settings.
DEFAULT_SOURCES = ("remoteok", "remotive", "himalayas", "jobicy", "arbeitnow", "weworkremotely", "hn")


def sources() -> list[str]:
    """Names of every available collector."""
    from jobtrawl.pipeline import COLLECTORS

    return sorted(COLLECTORS)


def collect(
    sources: list[str] | None = None,
    *,
    ats: dict[str, list] | list[str] | None = None,
    config: dict | None = None,
    db_path: str = ":memory:",
    keep_languages: list[str] | None = None,
    dev_only: bool = True,
    max_age_days: int = 30,
    proxy: str | None = None,
) -> list[NormalizedJob]:
    """Run collectors and return the jobs that are new to `db_path`.

    sources: collector names (see `sources()`); default `DEFAULT_SOURCES`.
    ats: company boards, {"greenhouse": ["anthropic"], "lever": ["mistral"]} or
        ["greenhouse:anthropic", ...]; passing it enables the `ats` collector.
    config: extra settings in config.yaml shape (limits, per-source options);
        the keyword arguments override it.
    db_path: SQLite file to remember jobs between calls; the default in-memory
        DB returns everything that passes the filters every time.
    keep_languages: ISO-639-1 codes to keep; None keeps all.
    """
    from jobtrawl import pipeline

    names: list[str] = list(sources) if sources is not None else list(DEFAULT_SOURCES)
    unknown = set(names) - set(pipeline.COLLECTORS)
    if unknown:
        raise ValueError(f"unknown sources: {', '.join(sorted(unknown))}")

    cfg = dict(config or {})
    if ats:
        if isinstance(ats, dict):
            cfg["ats"] = ats
        else:
            boards: dict[str, list] = {}
            for entry in ats:
                platform, slug = entry.split(":", 1)
                boards.setdefault(platform, []).append(slug)
            cfg["ats"] = boards
        if "ats" not in names:
            names.append("ats")
    cfg["sources"] = {n: True for n in names}
    cfg["filter"] = {
        **(cfg.get("filter") or {}),
        "keep_languages": keep_languages or [],
        "dev_only": dev_only,
        "max_age_days": max_age_days,
    }
    if proxy:
        cfg["proxy"] = proxy

    with Store(db_path) as store:
        return pipeline.run(cfg, store).new_jobs
