from datetime import UTC, datetime, timedelta

from helpers import make_job

from jobtrawl import pipeline
from jobtrawl.collectors.base import BaseCollector


class _Board(BaseCollector):
    name = "board"
    rate_limit_seconds = 0

    def collect(self, config):
        return [
            make_job("Senior Python Engineer", source="board", posted_days_ago=1),
            make_job("Account Executive", source="board", posted_days_ago=1),
            make_job("Go Developer", source="board", posted_days_ago=90),
        ]


class _Broken(BaseCollector):
    name = "broken"

    def collect(self, config):
        raise RuntimeError("HTTP 500")


def test_run_filters_records_failures_and_stores_only_new(store, monkeypatch):
    monkeypatch.setattr(pipeline, "COLLECTORS", {"board": _Board, "broken": _Broken})
    config = {
        "sources": {"board": True, "broken": True},
        "filter": {"dev_only": True, "max_age_days": 30, "keep_languages": []},
    }

    first = pipeline.run(config, store)
    assert [j.title for j in first.new_jobs] == ["Senior Python Engineer"]
    by_source = {s.source: s for s in first.sources}
    assert by_source["board"].jobs == 3 and by_source["board"].error is None
    assert by_source["broken"].error == "RuntimeError: HTTP 500"

    assert pipeline.run(config, store).new == 0


class _DatedOnDetail(BaseCollector):
    name = "dated"
    rate_limit_seconds = 0
    supports_details = True

    def collect(self, config):
        return [make_job("Senior Python Engineer", source="dated"), make_job("Go Developer", source="dated")]

    def fetch_detail(self, job):
        days = 200 if job.title == "Go Developer" else 1
        job.posted_at = datetime.now(UTC) - timedelta(days=days)
        job.description = "Python services"
        return True


def test_age_filter_covers_dates_found_on_detail_pages(store, monkeypatch):
    monkeypatch.setattr(pipeline, "COLLECTORS", {"dated": _DatedOnDetail})
    config = {"sources": {"dated": True}, "filter": {"max_age_days": 90, "keep_languages": []}}

    assert [j.title for j in pipeline.run(config, store).new_jobs] == ["Senior Python Engineer"]
