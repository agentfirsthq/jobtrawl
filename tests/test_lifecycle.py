from helpers import do_run, make_job

from jobtrawl import query


def _row(store, title):
    return store.conn.execute("SELECT * FROM jobs WHERE title = ?", (title,)).fetchone()


def test_job_missing_from_answered_board_is_gone_but_not_closed(store):
    do_run(store, [make_job("a"), make_job("b")], ok_sources={"remoteok"})
    _, _, gone = do_run(store, [make_job("a")], ok_sources={"remoteok"})
    assert gone == 1
    assert _row(store, "b")["gone_run"] is not None
    assert _row(store, "b")["closed_at"] is None
    assert _row(store, "a")["gone_run"] is None


def test_failed_source_marks_nothing_gone(store):
    do_run(store, [make_job("a")], ok_sources={"remoteok"})
    _, _, gone = do_run(store, [], ok_sources=set())
    assert gone == 0
    assert _row(store, "a")["gone_run"] is None


def test_ats_posting_closes_and_comes_back_as_repost(store):
    ats = {"source": "ats:greenhouse", "board": "acme"}
    ok = {("ats:greenhouse", "acme")}
    do_run(store, [make_job("a", **ats), make_job("b", **ats)], ok_boards=ok)
    do_run(store, [make_job("a", **ats)], ok_boards=ok)
    assert _row(store, "b")["closed_at"] is not None

    _, reposts, _ = do_run(store, [make_job("a", **ats), make_job("b", **ats)], ok_boards=ok)
    b = _row(store, "b")
    assert reposts == 1
    assert b["closed_at"] is None and b["repost_count"] == 1


def test_ats_board_that_failed_closes_nothing(store):
    ats = {"source": "ats:greenhouse", "board": "acme"}
    do_run(store, [make_job("a", **ats)], ok_boards={("ats:greenhouse", "acme")})
    do_run(store, [], ok_boards=set())
    assert _row(store, "a")["closed_at"] is None


def test_posted_date_jumping_forward_is_a_repost(store):
    do_run(store, [make_job("a", posted_days_ago=20)])
    _, reposts, _ = do_run(store, [make_job("a", posted_days_ago=1)])
    assert reposts == 1
    assert _row(store, "a")["repost_count"] == 1


def test_ghost_signals_and_hide_ghost_filter(store):
    do_run(
        store,
        [
            make_job("old", posted_days_ago=60),
            make_job("paid", posted_days_ago=1, salary=90000),
            make_job("unpaid", posted_days_ago=1),
        ],
    )
    _, jobs = query.search_jobs(store.conn)
    signals = {j["title"]: j["ghost"] for j in jobs}
    assert signals == {"old": ["long_open"], "paid": [], "unpaid": []}
    total, _ = query.search_jobs(store.conn, hide_ghost=True)
    assert total == 2


def test_diff_lists_new_and_gone(store):
    do_run(store, [make_job("a"), make_job("b")], ok_sources={"remoteok"})
    do_run(store, [make_job("a"), make_job("c")], ok_sources={"remoteok"})
    d = query.diff(store.conn)
    assert [j["title"] for j in d["new"]] == ["c"]
    assert [j["title"] for j in d["gone"]] == ["b"]
    assert [j["title"] for j in query.search_jobs(store.conn, new_only=True)[1]] == ["c"]


def test_health_flags_failing_and_degraded(store):
    for jobs in (100, 100, 20):
        run_id = store.start_run()
        store.record_source(run_id, "remoteok", jobs, None, [], 1.0)
        store.record_source(run_id, "hn", 50 if jobs != 20 else 0, "HTTPError: 500" if jobs == 20 else None, [], 1.0)
        if jobs != 20:
            store.record_source(run_id, "retired", 0, "HTTPError: 404", [], 1.0)
        store.finish_run(run_id, 0, 0, 0)
    status = {s["source"]: s["status"] for s in query.source_health(store.conn)["sources"]}
    assert status == {"remoteok": "degraded", "hn": "failing"}


def test_dedup_hash_ignores_case_and_source():
    a = make_job("Senior Engineer", source="remoteok")
    b = make_job("senior engineer", source="hn")
    assert a.dedup_hash == b.dedup_hash


def test_stored_row_without_description_is_filled_once(store):
    do_run(store, [make_job("a"), make_job("b")])
    a, b = make_job("a"), make_job("b")
    assert store.without_description([a.dedup_hash, b.dedup_hash]) == {a.dedup_hash, b.dedup_hash}

    a.description = "Full text"
    assert store.fill_details([a, b]) == 1
    assert _row(store, "a")["description"] == "Full text"
    assert store.without_description([a.dedup_hash, b.dedup_hash]) == {b.dedup_hash}

    a.description = "Other text"
    assert store.fill_details([a]) == 0


def test_open_ats_posting_survives_pruning_until_closed(store):
    ats = {"source": "ats:greenhouse", "board": "acme"}
    do_run(store, [make_job("ats-old", posted_days_ago=90, **ats), make_job("board-old", posted_days_ago=90)])
    store.delete_stale(30)
    assert _row(store, "ats-old") is not None
    assert _row(store, "board-old") is None

    store.conn.execute("UPDATE jobs SET closed_at = datetime('now', '-40 days') WHERE title = 'ats-old'")
    store.delete_stale(30)
    assert _row(store, "ats-old") is None
