from helpers import do_run, make_job

from jobtrawl import query
from jobtrawl.detect.skills import extract_skills
from jobtrawl.store import Store


def test_aliases_map_to_one_skill():
    assert extract_skills("Golang Engineer", "k8s", "PostgreSQL, node.js and C# on Amazon Web Services") == [
        "Go",
        "C#",
        "Node.js",
        "PostgreSQL",
        "AWS",
        "Kubernetes",
    ]


def test_ordinary_words_are_not_skills():
    text = "React to incidents, excel at writing, go to market fast, NoSQL fans welcome, asap."
    assert extract_skills("Account Executive", "sales", text) == []


def test_html_markup_is_ignored():
    assert extract_skills("", "", "<p class='python'>Plain words</p><li>Rust</li>") == ["Rust"]


def test_stored_jobs_carry_skills_not_board_categories(store):
    job = make_job("Backend Engineer")
    job.tags = ["software engineering", "q:python"]
    job.description = "Build services in Go and Kafka."
    do_run(store, [job])

    _, [row] = query.search_jobs(store.conn)
    assert row["tags"] == ["software engineering", "q:python"]
    assert row["skills"] == ["Go", "Kafka"]


def test_opening_an_old_db_fills_skills(tmp_path):
    path = str(tmp_path / "old.db")
    with Store(path) as s:
        do_run(s, [make_job("Django Developer")])
        s.conn.execute("UPDATE jobs SET skills = NULL")
        s.conn.commit()
    with Store(path) as s:
        assert s.conn.execute("SELECT skills FROM jobs").fetchone()[0] == "Django"


def test_skill_filter_matches_whole_entries(store):
    jobs = [make_job("Backend Engineer"), make_job("Web Developer")]
    jobs[0].description = "Java and Kafka."
    jobs[1].description = "JavaScript and C++."
    do_run(store, jobs)

    def titles(skill):
        return [j["title"] for j in query.search_jobs(store.conn, skill=skill)[1]]

    assert titles("java") == ["Backend Engineer"]
    assert titles("C++") == ["Web Developer"]
