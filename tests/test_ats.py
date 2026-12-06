import json

import httpx
import pytest

from jobtrawl.collectors.ats import ATSCollector, Board, boards_from_config
from jobtrawl.collectors.ats.discover import (
    board_from_url,
    from_lines,
    resolve,
    to_ats_yaml,
)
from jobtrawl.collectors.ats.platforms import workday_parts


def _collector(routes: dict[str, object]) -> ATSCollector:
    """Collector whose HTTP client answers from `routes` (url prefix → JSON body or status code)."""

    def handler(request: httpx.Request) -> httpx.Response:
        for prefix, answer in routes.items():
            if str(request.url).startswith(prefix):
                if isinstance(answer, int):
                    return httpx.Response(answer)
                body = answer(request) if callable(answer) else answer
                return httpx.Response(200, json=body)
        return httpx.Response(404)

    c = ATSCollector()
    c.rate_limit_seconds = 0
    c._client = httpx.Client(transport=httpx.MockTransport(handler))
    return c


GREENHOUSE = {
    "jobs": [
        {
            "id": 42,
            "title": "ML Engineer",
            "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/42",
            "company_name": "Acme AI",
            "content": "&lt;p&gt;Build &amp;amp; ship models&lt;/p&gt;",
            "location": {"name": "Remote - EU"},
            "first_published": "2026-11-20T10:00:00-05:00",
        }
    ]
}


def test_greenhouse_listing():
    c = _collector({"https://boards-api.greenhouse.io/v1/boards/acme/jobs": GREENHOUSE})
    [job] = c.list_board(Board("greenhouse", "acme"))
    assert (job.source, job.title, job.company, job.location) == (
        "ats:greenhouse",
        "ML Engineer",
        "Acme AI",
        "Remote - EU",
    )
    assert "Build & ship models" in job.description
    assert job.posted_at.year == 2026
    assert job.raw["board"] == "acme"


def test_one_failing_board_does_not_stop_the_rest():
    c = _collector({"https://boards-api.greenhouse.io/v1/boards/acme/jobs": GREENHOUSE})
    jobs = c.collect({"ats": {"greenhouse": ["acme", "missing"]}})
    assert len(jobs) == 1
    assert c.ok_boards == {("ats:greenhouse", "acme")}
    assert len(c.warnings) == 1 and "missing" in c.warnings[0]


def test_workday_pages_until_total():
    def page(request: httpx.Request):
        offset = json.loads(request.content)["offset"]
        items = [
            {
                "title": f"Role {offset + i}",
                "externalPath": f"/job/r{offset + i}",
                "locationsText": "Berlin",
                "postedOn": "Posted 3 Days Ago",
            }
            for i in range(min(20, 25 - offset))
        ]
        return {"total": 25, "jobPostings": items} if offset == 0 else {"total": 0, "jobPostings": items}

    c = _collector({"https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs": page})
    jobs = c.list_board(Board("workday", "https://acme.wd5.myworkdayjobs.com/en-US/External"))
    assert len(jobs) == 25
    assert jobs[0].url == "https://acme.wd5.myworkdayjobs.com/External/job/r0"
    assert jobs[0].posted_at is not None


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://acme.wd5.myworkdayjobs.com/en-US/External", ("acme.wd5.myworkdayjobs.com", "acme", "External")),
        ("acme.wd1.myworkdayjobs.com/Careers/job/x", ("acme.wd1.myworkdayjobs.com", "acme", "Careers")),
    ],
)
def test_workday_parts(url, expected):
    assert workday_parts(url) == expected


def test_workday_parts_rejects_other_hosts():
    with pytest.raises(ValueError):
        workday_parts("https://example.com/jobs")


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://job-boards.greenhouse.io/gitlab/jobs/1", ("greenhouse", "gitlab")),
        ("jobs.lever.co/spotify/", ("lever", "spotify")),
        ("https://jobs.ashbyhq.com/Open%20AI", ("ashby", "Open AI")),
        ("https://huggingface.workable.com", ("workable", "huggingface")),
        ("https://acme.jobs.personio.de/", ("personio", "acme")),
        (
            "https://acme.wd5.myworkdayjobs.com/en-US/External",
            ("workday", "https://acme.wd5.myworkdayjobs.com/External"),
        ),
        ("https://example.com/careers", None),
    ],
)
def test_board_from_careers_url(url, expected):
    board = board_from_url(url)
    assert (board and (board.platform, board.slug)) == expected


def test_import_resolves_url_then_name_and_merges_with_config(tmp_path):
    companies = from_lines("# comment\nAcme Inc\nhttps://boards.greenhouse.io/gitlab\nNobody Ltd\n")
    index = {"acme": [Board("lever", "acme")]}
    boards, unresolved = resolve(companies, index)
    assert boards == [Board("lever", "acme"), Board("greenhouse", "gitlab")]
    assert unresolved == ["Nobody Ltd"]

    path = tmp_path / "boards.yaml"
    path.write_text(to_ats_yaml(boards))
    config = {"ats": {"greenhouse": ["gitlab", "anthropic"]}, "ats_files": [str(path)]}
    assert boards_from_config(config) == [
        Board("greenhouse", "gitlab"),
        Board("greenhouse", "anthropic"),
        Board("lever", "acme"),
    ]
