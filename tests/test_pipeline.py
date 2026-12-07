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
            make_job("Rust Engineer", source="ats:greenhouse", board="acme", posted_days_ago=90),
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
    assert sorted(j.title for j in first.new_jobs) == ["Rust Engineer", "Senior Python Engineer"]
    by_source = {s.source: s for s in first.sources}
    assert by_source["board"].jobs == 4 and by_source["board"].error is None
    assert by_source["broken"].error == "RuntimeError: HTTP 500"

    assert pipeline.run(config, store).new == 0
