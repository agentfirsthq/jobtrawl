"""MCP server over stdio: lets an AI agent search the collected jobs.

The stdio transport is newline-delimited JSON-RPC 2.0, small enough to speak
with the stdlib; the official SDK would add ~30 MB of dependencies to the image.
"""

import json
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from importlib.metadata import version
from typing import Any

from jobtrawl import query

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

_STR = {"type": "string"}
_INT = {"type": "integer"}
_BOOL = {"type": "boolean"}

_SEARCH_DOC = """Search open job postings.

q: words matched as whole words (4+ letters also as prefixes) in title, company, tags and description (all must match).
country: name or code, e.g. "Germany" or "DE". remote: fully_remote | hybrid | onsite.
source: collector name, e.g. "remoteok" or "ats" (matches "ats:greenhouse" too).
skill: one detected skill, e.g. "Python", "Kubernetes" or "C++" (see the skills field on each job).
days: posted within N days. hide_ghost: drop reposted and long-open postings.
new_only: only jobs first seen in the latest run.
sort: relevance (default with q; title hits first) | new (default without q) | score. limit: at most 100."""


def _tool(name: str, description: str, props: dict, fn: Callable[..., dict], required: tuple[str, ...] = ()) -> dict:
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description, "inputSchema": schema, "fn": fn}


def build_tools(db_path: str) -> dict[str, dict]:
    query.connect(db_path).close()

    def conn() -> closing[sqlite3.Connection]:
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        return closing(c)

    def search_jobs(limit: int = 20, **filters: Any) -> dict:
        with conn() as c:
            total, jobs = query.search_jobs(c, limit=min(limit, 100), **filters)
        return {"total": total, "jobs": jobs}

    def get_job(job_id: str) -> dict:
        with conn() as c:
            return query.get_job(c, job_id) or {"error": f"no job {job_id}"}

    def new_jobs(run_id: int | None = None) -> dict:
        with conn() as c:
            return query.diff(c, run_id)

    def source_health(runs: int = 10) -> dict:
        with conn() as c:
            return query.source_health(c, runs)

    def stats() -> dict:
        with conn() as c:
            return query.stats(c)

    tools = [
        _tool(
            "search_jobs",
            _SEARCH_DOC,
            {
                "q": _STR,
                "country": _STR,
                "remote": _STR,
                "source": _STR,
                "skill": _STR,
                "days": _INT,
                "hide_ghost": _BOOL,
                "new_only": _BOOL,
                "sort": {"type": "string", "enum": ["relevance", "new", "score"]},
                "limit": _INT,
                "offset": _INT,
            },
            search_jobs,
        ),
        _tool(
            "get_job",
            "Full posting with description, by the id returned from search_jobs.",
            {"job_id": _STR},
            get_job,
            required=("job_id",),
        ),
        _tool(
            "new_jobs",
            "Jobs first stored by a run and jobs that disappeared in it (latest run by default).",
            {"run_id": _INT},
            new_jobs,
        ),
        _tool(
            "source_health",
            "Per-source status (ok / degraded / empty / failing) over recent runs.",
            {"runs": _INT},
            source_health,
        ),
        _tool("stats", "Open job count, last run, and counts per country and source.", {}, stats),
    ]
    return {t["name"]: t for t in tools}


def _error(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _call(tool: dict, args: dict) -> dict:
    unknown = set(args) - set(tool["inputSchema"]["properties"])
    try:
        if unknown:
            raise TypeError(f"unknown arguments: {', '.join(sorted(unknown))}")
        data = tool["fn"](**args)
    except (TypeError, ValueError, sqlite3.Error) as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    text = json.dumps(data, ensure_ascii=False, default=str)
    return {"content": [{"type": "text", "text": text}], "structuredContent": data}


def handle(tools: dict[str, dict], msg: dict) -> dict | None:
    """One JSON-RPC message in, its response out; notifications get none."""
    if "id" not in msg:
        return None
    method, msg_id, params = msg.get("method"), msg["id"], msg.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "jobtrawl", "version": version("jobtrawl")},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{k: v for k, v in t.items() if k != "fn"} for t in tools.values()]}
    elif method == "tools/call":
        name = str(params.get("name", ""))
        if name not in tools:
            return _error(msg_id, -32602, f"unknown tool {name!r}")
        result = _call(tools[name], params.get("arguments") or {})
    else:
        return _error(msg_id, -32601, f"method not found: {method}")
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def run(db_path: str) -> None:
    tools = build_tools(db_path)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            reply = _error(None, -32700, f"parse error: {e}")
        else:
            reply = handle(tools, msg) if isinstance(msg, dict) else _error(None, -32600, "invalid request")
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()
