"""Command line entry point."""

import argparse
import csv
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

log = logging.getLogger("jobtrawl")


def _db_path(args: argparse.Namespace) -> str:
    path = args.db or os.getenv("DB_PATH", "./data/jobs.db")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def _conn(args: argparse.Namespace) -> sqlite3.Connection:
    from jobtrawl.query import connect

    return connect(_db_path(args))


def _load_config(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _proxy(args: argparse.Namespace) -> str | None:
    return getattr(args, "proxy", None) or os.getenv("JOBTRAWL_PROXY") or None


def _out(path: str | None):
    return open(path, "w", newline="", encoding="utf-8") if path and path != "-" else sys.stdout


def _collect(args: argparse.Namespace) -> int:
    from jobtrawl import pipeline
    from jobtrawl.store import Store

    config = _load_config(args.config)
    if args.proxy:
        config["proxy"] = args.proxy
    with Store(_db_path(args)) as store:
        result = pipeline.run(config, store)
        if args.notify:
            from jobtrawl.notifier import send_new_jobs

            sent = send_new_jobs(store.get_unnotified(limit=50))
            if sent:
                store.mark_notified(sent)
    for s in result.sources:
        state = f"ERROR {s.error}" if s.error else f"{s.jobs} jobs"
        warn = f" ({len(s.warnings)} warnings)" if s.warnings else ""
        print(f"  {s.source:<16} {state}{warn}  {s.seconds:.1f}s")
    print(f"run {result.run_id}: seen {result.seen}, new {result.new}, gone {result.gone}, reposts {result.reposts}")
    return 0


def _score(args: argparse.Namespace) -> int:
    from jobtrawl.scorer import score_heuristic, score_jobs

    db_path = _db_path(args)
    if args.mode == "heuristic":
        if args.rescore:
            with sqlite3.connect(db_path) as c:
                c.execute("UPDATE jobs SET scored_at = NULL, score = NULL, score_reason = NULL")
        stats = score_heuristic(db_path, limit=args.limit)
        log.info("heuristic done. scored=%d distribution=%s", stats["total"], stats["by_band"])
        return 0

    stats = score_jobs(db_path, Path(args.profile), limit=args.limit or 100, rescore=args.rescore)
    log.info(
        "LLM done. total=%d scored=%d skipped=%d failed=%d",
        stats["total"],
        stats["scored"],
        stats["skipped"],
        stats["failed"],
    )
    log.info("Distribution: %s", stats["by_band"])
    log.info("Tokens: in=%d out=%d", stats["tokens_in"], stats["tokens_out"])
    return 0


def _filters(args: argparse.Namespace) -> dict:
    return {
        "q": args.q,
        "country": args.country,
        "remote": args.remote,
        "source": args.source,
        "days": args.days,
        "min_score": args.min_score,
        "hide_ghost": args.hide_ghost,
        "include_closed": args.include_closed,
        "new_only": args.new_only,
    }


def _export(args: argparse.Namespace) -> int:
    from jobtrawl.query import search_jobs

    total, jobs = search_jobs(
        _conn(args), limit=args.limit or None, with_description=args.with_description, **_filters(args)
    )
    out = _out(args.out)
    if args.format == "jsonl":
        for j in jobs:
            out.write(json.dumps(j, ensure_ascii=False) + "\n")
    elif jobs:
        writer = csv.DictWriter(out, fieldnames=list(jobs[0]))
        writer.writeheader()
        for j in jobs:
            writer.writerow({k: ",".join(v) if isinstance(v, list) else v for k, v in j.items()})
    if out is not sys.stdout:
        out.close()
    print(f"exported {len(jobs)} of {total} jobs", file=sys.stderr)
    return 0


def _health(args: argparse.Namespace) -> int:
    from jobtrawl.query import source_health

    report = source_health(_conn(args), runs=args.runs)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
        return 0
    if not report["runs"]:
        print("no finished runs yet: run `jobtrawl collect` first")
        return 0
    print(f"{'source':<16} {'status':<9} {'last':>5} {'typical':>7}  history / last error")
    for s in report["sources"]:
        tail = s["last_error"] or " ".join(map(str, s["history"]))
        print(f"{s['source']:<16} {s['status']:<9} {s['last_count']:>5} {s['typical_count']:>7}  {tail[:90]}")
    bad = [s for s in report["sources"] if s["status"] != "ok"]
    return 1 if args.strict and bad else 0


def _diff(args: argparse.Namespace) -> int:
    from jobtrawl.query import diff

    d = diff(_conn(args), args.run)
    if args.json:
        print(json.dumps(d, indent=2, default=str))
        return 0
    if d["run"] is None:
        print("no finished runs yet")
        return 0
    print(f"run {d['run']['id']} ({d['run']['finished_at']}): {len(d['new'])} new, {len(d['gone'])} gone")
    for label, rows in (("+", d["new"]), ("-", d["gone"])):
        for j in rows:
            print(f"{label} {j['title']} — {j['company'] or '?'}  {j['url'] or ''}")
    return 0


def _rss(args: argparse.Namespace) -> int:
    from jobtrawl.feed import rss

    out = _out(args.out)
    out.write(
        rss(
            _conn(args),
            days=args.days,
            link=args.link,
            q=args.q,
            country=args.country,
            remote=args.remote,
            source=args.source,
        )
    )
    if out is not sys.stdout:
        out.close()
    return 0


def _check_live(args: argparse.Namespace) -> int:
    from jobtrawl.liveness import check_many
    from jobtrawl.store import Store

    with Store(_db_path(args)) as store:
        rows = store.conn.execute(
            "SELECT dedup_hash, url FROM jobs WHERE closed_at IS NULL AND url LIKE 'http%' "
            "AND (checked_at IS NULL OR checked_at < datetime('now', ?)) "
            "ORDER BY checked_at IS NOT NULL, checked_at, scraped_at LIMIT ?",
            (f"-{args.older_than_days} days", args.limit),
        ).fetchall()
        results = check_many([(r["dedup_hash"], r["url"]) for r in rows], proxy=_proxy(args))
        store.mark_checked(results)
    closed = sum(1 for _, is_open in results if not is_open)
    print(f"checked {len(rows)}: {len(results) - closed} open, {closed} closed, {len(rows) - len(results)} unknown")
    return 0


def _ats_verify(args: argparse.Namespace) -> int:
    from jobtrawl.collectors.ats import Board, boards_from_config, verify

    if args.boards:
        boards = [Board(*b.split(":", 1)) for b in args.boards]
    else:
        boards = boards_from_config(_load_config(args.config))
    if not boards:
        print("no ATS boards configured")
        return 0
    results = verify(boards, proxy=_proxy(args))
    for r in results:
        print(f"{r['status']:<6} {r['platform']}:{r['board']}  {r['jobs']} jobs  {r.get('error') or ''}")
    return 1 if any(r["status"] != "ok" for r in results) else 0


def _ats_find(args: argparse.Namespace) -> int:
    from jobtrawl.collectors.ats import find

    hits = find(args.company, proxy=_proxy(args))
    if not hits:
        print(f"no public ATS board found for {args.company!r}")
        return 1
    print("add to config.yaml under `ats:`")
    for h in hits:
        print(f"  {h['platform']}: [{h['board']}]   # {h['jobs']} open jobs")
    return 0


def _ats_import(args: argparse.Namespace) -> int:
    import httpx

    from jobtrawl.collectors.ats import verify
    from jobtrawl.collectors.ats.discover import (
        from_lines,
        remoteintech,
        resolve,
        stapply_index,
        to_ats_yaml,
    )

    with httpx.Client(timeout=60, proxy=_proxy(args)) as client:
        if args.source == "remoteintech":
            companies = remoteintech(
                client,
                set(args.region.split(",")) if args.region else None,
                set(args.policy.split(",")) if args.policy else None,
            )
        else:
            companies = from_lines(Path(args.source).read_text())
        index = None if args.no_index else stapply_index(client)
    boards, unresolved = resolve(companies, index)
    print(f"{len(companies)} companies -> {len(boards)} boards, {len(unresolved)} unresolved")
    if not args.no_verify and boards:
        results = verify(boards, proxy=_proxy(args))
        ok = {(r["platform"], r["board"]) for r in results if r["status"] == "ok"}
        boards = [b for b in boards if (b.platform, b.slug) in ok]
        print(f"{len(boards)} boards have open jobs")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(f"# jobtrawl ats import {args.source}\n" + to_ats_yaml(boards))
    print(f"wrote {args.out}; list it under `ats_files:` in config.yaml")
    if args.unresolved:
        Path(args.unresolved).write_text("\n".join(unresolved) + "\n")
    return 0


def _serve(args: argparse.Namespace) -> int:
    from jobtrawl.server import serve

    serve(_db_path(args), host=args.host, port=args.port)
    return 0


def _mcp(args: argparse.Namespace) -> int:
    from jobtrawl.mcp_server import run

    run(_db_path(args))
    return 0


def _add_filters(p: argparse.ArgumentParser) -> None:
    p.add_argument("--q", default="", help="Words to match in title, company, tags, description")
    p.add_argument("--country", default="", help="country name or code, e.g. Germany or DE")
    p.add_argument("--remote", default="", choices=("", "fully_remote", "hybrid", "onsite", "unknown"))
    p.add_argument("--source", default="", help="Collector name, e.g. remoteok or ats")
    p.add_argument("--days", type=int, default=0, help="Posted within N days")
    p.add_argument("--min-score", type=int, default=None)
    p.add_argument("--hide-ghost", action="store_true", help="Drop reposted and long-open postings")
    p.add_argument("--include-closed", action="store_true")
    p.add_argument("--new-only", action="store_true", help="Only jobs first seen in the latest run")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobtrawl", description="Collect job postings from many boards into SQLite.")
    parser.add_argument("--db", help="SQLite path (default: $DB_PATH or ./data/jobs.db)")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("collect", help="Run enabled collectors and store new jobs")
    p.add_argument("--config", default="config/config.yaml")
    p.add_argument("--proxy", help="HTTP(S)/SOCKS proxy URL (or $JOBTRAWL_PROXY)")
    p.add_argument("--notify", action="store_true", help="Push new jobs to Telegram")
    p.set_defaults(func=_collect)

    p = sub.add_parser("score", help="Score stored jobs against a candidate profile")
    p.add_argument("--mode", choices=("heuristic", "llm"), default="heuristic")
    p.add_argument("--limit", type=int, default=0, help="Cap rows (0 = all; llm mode defaults to 100)")
    p.add_argument("--rescore", action="store_true", help="Re-score already scored jobs")
    p.add_argument("--profile", default="config/candidate_profile.md")
    p.set_defaults(func=_score)

    p = sub.add_parser("export", help="Write stored jobs as JSON Lines or CSV")
    p.add_argument("--format", choices=("jsonl", "csv"), default="jsonl")
    p.add_argument("--out", help="File path (default: stdout)")
    p.add_argument("--limit", type=int, default=0, help="0 = all")
    p.add_argument("--with-description", action="store_true")
    _add_filters(p)
    p.set_defaults(func=_export)

    p = sub.add_parser("health", help="Per-source status over recent runs")
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.add_argument("--strict", action="store_true", help="Exit 1 if any source is not ok")
    p.set_defaults(func=_health)

    p = sub.add_parser("diff", help="Jobs new and gone in a run (latest by default)")
    p.add_argument("--run", type=int)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_diff)

    p = sub.add_parser("rss", help="RSS feed of jobs first seen in the last N days")
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--out", help="File path (default: stdout)")
    p.add_argument("--link", default="", help="Channel link written into the feed")
    for flag in ("q", "country", "remote", "source"):
        p.add_argument(f"--{flag}", default="")
    p.set_defaults(func=_rss)

    p = sub.add_parser("check-live", help="Fetch posting pages and mark closed ones")
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--older-than-days", type=int, default=3, help="Re-check rows last checked before this")
    p.add_argument("--proxy")
    p.set_defaults(func=_check_live)

    ats = sub.add_parser("ats", help="Check or discover ATS boards").add_subparsers(dest="ats_command", required=True)
    p = ats.add_parser("verify", help="Probe configured (or given) boards")
    p.add_argument("boards", nargs="*", help="platform:slug, e.g. greenhouse:anthropic")
    p.add_argument("--config", default="config/config.yaml")
    p.add_argument("--proxy")
    p.set_defaults(func=_ats_verify)
    p = ats.add_parser("find", help="Guess a company's ATS board slugs")
    p.add_argument("company")
    p.add_argument("--proxy")
    p.set_defaults(func=_ats_find)
    p = ats.add_parser("import", help="Resolve a company list to ATS boards and write them to a YAML file")
    p.add_argument("source", help="remoteintech, or a file with one careers URL or company name per line")
    p.add_argument("--region", default="", help="remoteintech regions, e.g. worldwide,europe")
    p.add_argument(
        "--policy", default="fully-remote,remote-first", help="remoteintech remote policies; empty keeps all"
    )
    p.add_argument("--out", default="config/ats_boards.yaml")
    p.add_argument("--unresolved", help="Write the companies no board was found for to this file")
    p.add_argument("--no-index", action="store_true", help="Skip the Stapply name lookup; careers URLs only")
    p.add_argument("--no-verify", action="store_true", help="Keep boards without probing them")
    p.add_argument("--proxy")
    p.set_defaults(func=_ats_import)

    p = sub.add_parser("serve", help="Web UI, JSON API and RSS at /feed.xml")
    p.add_argument("--host", default=os.getenv("JOBTRAWL_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.getenv("JOBTRAWL_PORT", "8787")))
    p.set_defaults(func=_serve)

    p = sub.add_parser("mcp", help="MCP server over stdio for AI agents")
    p.set_defaults(func=_mcp)

    args = parser.parse_args(argv)
    load_dotenv()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        # stdout carries the MCP protocol and export/rss output
        stream=sys.stderr,
    )
    # httpx logs full request URLs at INFO, and Telegram URLs carry the bot token
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
