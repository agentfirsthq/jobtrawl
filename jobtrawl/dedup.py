"""In-run deduplication: drop exact duplicates by dedup_hash (normalized title|company)."""

from collections.abc import Iterable

from jobtrawl.models import NormalizedJob


def dedupe(jobs: Iterable[NormalizedJob]) -> list[NormalizedJob]:
    seen: set[str] = set()
    unique: list[NormalizedJob] = []
    for job in jobs:
        h = job.dedup_hash
        if h in seen:
            continue
        seen.add(h)
        unique.append(job)
    return unique
