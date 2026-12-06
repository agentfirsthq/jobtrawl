from jobtrawl.collectors import hirify
from jobtrawl.models import RemoteType

LIST_ITEM = {
    "id": 7,
    "slug": "ai-eng",
    "title": "AI Engineer",
    "company_title": "%hirify_global%",
    "regions": [{"name": "USA", "name_en": "United States"}],
    "created_at": "2026-12-01T00:00:00Z",
}
DETAIL = {
    "data": {
        **LIST_ITEM,
        "text": "Build agents.",
        "remote_type": "remote",
        "salary_stats": {"vacancy_salary_usd": {"min": 5000, "max": 7000}},
    }
}


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_collect_reads_list_only_and_detail_fills_new_rows(monkeypatch):
    c = hirify.HirifyCollector()
    calls = []

    def fake_fetch(url, **_):
        calls.append(url)
        return _Resp(DETAIL if "/vacancies/7" in url else {"data": [LIST_ITEM]})

    monkeypatch.setattr(c, "fetch", fake_fetch)
    jobs = c.collect({})
    assert len(jobs) == 1 and jobs[0].description == ""
    assert (jobs[0].company, jobs[0].location) == ("", "United States")
    assert not any("/vacancies/7" in url for url in calls)

    assert c.enrich(jobs, {}) == 1
    job = jobs[0]
    assert job.description == "Build agents."
    assert job.remote_type == RemoteType.FULLY_REMOTE
    assert (job.salary_min, job.salary_max) == (5000, 7000)


def test_enrich_stops_source_on_rate_limit(monkeypatch):
    from jobtrawl.collectors.base import _RateLimited

    c = hirify.HirifyCollector()
    calls = []

    def limited(job):
        calls.append(job)
        raise _RateLimited("429")

    monkeypatch.setattr(c, "fetch_detail", limited)
    jobs = [c._to_job({**LIST_ITEM, "id": i}) for i in range(5)]
    assert c.enrich(jobs, {}) == 0
    assert len(calls) == 1
