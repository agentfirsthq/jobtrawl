import sqlite3

from helpers import do_run, make_job

from jobtrawl import query
from jobtrawl.store import Store


def _job(title: str, description: str = "", *, posted_days_ago: int = 1):
    job = make_job(title, posted_days_ago=posted_days_ago)
    job.description = description
    return job


def _titles(store: Store, q: str, **filters) -> list[str]:
    return [job["title"] for job in query.search_jobs(store.conn, q=q, **filters)[1]]


def test_words_match_whole_words_or_prefixes_only(store):
    do_run(store, [_job("Rust Engineer"), _job("Trust and Safety Lead"), _job("Rustacean Wanted")])

    assert sorted(_titles(store, "rust")) == ["Rust Engineer", "Rustacean Wanted"]


def test_title_hit_outranks_a_newer_description_hit(store):
    do_run(
        store,
        [
            _job("Account Executive", "Our customers love python tooling.", posted_days_ago=1),
            _job("Python Developer", "Backend work.", posted_days_ago=9),
        ],
    )

    assert _titles(store, "python") == ["Python Developer", "Account Executive"]
    assert _titles(store, "python", sort="new") == ["Account Executive", "Python Developer"]


def test_short_words_match_exactly(store):
    do_run(store, [_job("AI Engineer"), _job("Aim Higher Coach"), _job("Go Developer"), _job("Google Ads")])

    assert _titles(store, "ai") == ["AI Engineer"]
    assert _titles(store, "go") == ["Go Developer"]


def test_every_word_must_match_and_punctuation_is_ignored(store):
    do_run(store, [_job("Senior Go Developer"), _job("Go Intern"), _job('Senior "Python" Developer')])

    assert _titles(store, "senior go") == ["Senior Go Developer"]
    assert _titles(store, 'senior "python') == ['Senior "Python" Developer']
    assert query.search_jobs(store.conn, q="***")[0] == 3


def test_index_follows_updates_and_deletes(store):
    do_run(store, [_job("Data Engineer")])
    store.conn.execute("UPDATE jobs SET title = 'Kotlin Engineer'")
    assert _titles(store, "kotlin") == ["Kotlin Engineer"]
    assert _titles(store, "data") == []

    store.conn.execute("DELETE FROM jobs")
    assert _titles(store, "kotlin") == []


def test_existing_database_gets_the_index_on_open(tmp_path):
    path = str(tmp_path / "jobs.db")
    with Store(path) as store:
        do_run(store, [_job("Elixir Developer")])
    conn = sqlite3.connect(path)
    conn.executescript(
        "DROP TRIGGER jobs_fts_ai; DROP TRIGGER jobs_fts_ad; DROP TRIGGER jobs_fts_au; DROP TABLE jobs_fts;"
    )
    conn.close()

    with Store(path) as store:
        assert _titles(store, "elixir") == ["Elixir Developer"]
