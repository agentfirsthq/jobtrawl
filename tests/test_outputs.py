import csv
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from helpers import do_run, make_job

from jobtrawl.cli import main
from jobtrawl.server import make_handler


def _seed(store):
    do_run(store, [make_job("alpha", salary=50000, country="Germany"), make_job("beta")], ok_sources={"remoteok"})


def test_export_jsonl_and_csv(store, tmp_path):
    _seed(store)
    db = str(tmp_path / "jobs.db")
    main(["--db", db, "export", "--format", "jsonl", "--out", str(tmp_path / "out.jsonl")])
    rows = [json.loads(line) for line in (tmp_path / "out.jsonl").read_text().splitlines()]
    assert {r["title"] for r in rows} == {"alpha", "beta"}

    main(["--db", db, "export", "--format", "csv", "--out", str(tmp_path / "out.csv"), "--q", "alpha"])
    with open(tmp_path / "out.csv") as f:
        [row] = list(csv.DictReader(f))
    assert row["title"] == "alpha" and row["salary_min"] == "50000"

    main(["--db", db, "export", "--format", "jsonl", "--out", str(tmp_path / "de.jsonl"), "--country", "DE"])
    [de] = [json.loads(line) for line in (tmp_path / "de.jsonl").read_text().splitlines()]
    assert de["title"] == "alpha" and de["country"] == "Germany"


def test_http_api_and_feed(store, tmp_path):
    _seed(store)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path / "jobs.db")))
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        jobs = json.load(urllib.request.urlopen(f"{base}/api/jobs?limit=1"))
        assert jobs["total"] == 2 and len(jobs["jobs"]) == 1

        detail = json.load(urllib.request.urlopen(f"{base}/api/jobs/{jobs['jobs'][0]['id']}"))
        assert "description" in detail

        try:
            urllib.request.urlopen(f"{base}/api/jobs/nope")
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as e:
            assert e.code == 404

        feed = urllib.request.urlopen(f"{base}/feed.xml").read().decode()
        assert feed.count("<item>") == 2
    finally:
        httpd.shutdown()
