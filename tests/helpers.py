from datetime import UTC, datetime, timedelta

from jobtrawl.models import NormalizedJob
from jobtrawl.store import Store


def make_job(
    title: str,
    *,
    source: str = "remoteok",
    board: str | None = None,
    posted_days_ago: int | None = None,
    salary: int | None = None,
    country: str = "Unknown",
) -> NormalizedJob:
    posted = None if posted_days_ago is None else datetime.now(UTC) - timedelta(days=posted_days_ago)
    return NormalizedJob(
        external_id=title,
        source=source,
        title=title,
        company="Acme",
        url=f"https://example.com/{title}",
        posted_at=posted,
        salary_min=salary,
        country=country,
        raw={"board": board} if board else {},
    )


def do_run(
    store: Store,
    jobs: list[NormalizedJob],
    ok_sources: set[str] = frozenset(),
    ok_boards: set[tuple[str, str]] = frozenset(),
) -> tuple[int, int, int]:
    """One collect run as the pipeline does it; returns (run_id, reposts, gone)."""
    run_id = store.start_run()
    reposts = store.mark_seen(jobs, run_id)
    store.upsert_many(jobs, run_id)
    gone = store.mark_gone(run_id, set(ok_sources), set(ok_boards))
    store.finish_run(run_id, len(jobs), 0, gone)
    return run_id, reposts, gone
