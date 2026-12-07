import sqlite3

from jobtrawl.store_schema import migrate
from jobtrawl.textfmt import format_description


def test_html_lists_and_headings_become_markdown():
    raw = "<p><strong>About us</strong></p><p>We build tools.</p><ul><li>Python</li><li>SQL</li></ul>"
    assert format_description(raw) == "## About us\n\nWe build tools.\n\n- Python\n- SQL"


def test_double_escaped_html_is_decoded():
    assert format_description("&lt;h2&gt;Role&lt;/h2&gt;&lt;p&gt;Ship it&lt;/p&gt;") == "## Role\n\nShip it"


def test_plain_text_lines_become_paragraphs_and_bullets():
    raw = "Intro line\nSecond line\n• one\n• two"
    assert format_description(raw) == "Intro line\n\nSecond line\n\n- one\n- two"


def test_idempotent():
    raw = "<h3>Perks</h3><ul><li><b>Remote</b> first</li></ul><p>Apply now &amp; join</p>"
    once = format_description(raw)
    assert format_description(once) == once


def test_migrate_reformats_stored_rows_once(tmp_path):
    from jobtrawl.store import Store

    db = tmp_path / "jobs.db"
    Store(str(db)).conn.close()
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA user_version = 0")
    conn.execute(
        "INSERT INTO jobs (dedup_hash, external_id, source, title, company, url, description) "
        "VALUES ('h', 'e', 's', 't', 'c', 'u', '<ul><li>a</li></ul>')"
    )
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT description FROM jobs").fetchone()[0] == "- a"
    conn.execute("UPDATE jobs SET description = '<p>raw</p>'")
    migrate(conn)
    assert conn.execute("SELECT description FROM jobs").fetchone()[0] == "<p>raw</p>"
