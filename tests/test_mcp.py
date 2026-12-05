from helpers import do_run, make_job

from jobtrawl.mcp_server import build_tools, handle


def _rpc(tools, method, params=None, msg_id=1):
    return handle(tools, {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})


def test_handshake_lists_tools_and_answers_calls(store, tmp_path):
    do_run(store, [make_job("alpha", country="Germany"), make_job("beta")], ok_sources={"remoteok"})
    tools = build_tools(str(tmp_path / "jobs.db"))

    init = _rpc(tools, "initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert _rpc(tools, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == "2025-11-25"
    assert handle(tools, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    listed = {t["name"] for t in _rpc(tools, "tools/list")["result"]["tools"]}
    assert listed == {"search_jobs", "get_job", "new_jobs", "source_health", "stats"}

    found = _rpc(tools, "tools/call", {"name": "search_jobs", "arguments": {"country": "DE"}})["result"]
    assert found["structuredContent"]["total"] == 1
    job_id = found["structuredContent"]["jobs"][0]["id"]
    detail = _rpc(tools, "tools/call", {"name": "get_job", "arguments": {"job_id": job_id}})["result"]
    assert detail["structuredContent"]["title"] == "alpha"


def test_bad_calls_are_errors_not_crashes(store, tmp_path):
    tools = build_tools(str(tmp_path / "jobs.db"))
    bad_arg = _rpc(tools, "tools/call", {"name": "stats", "arguments": {"bogus": 1}})["result"]
    assert bad_arg["isError"] and "bogus" in bad_arg["content"][0]["text"]
    assert _rpc(tools, "tools/call", {"name": "nope"})["error"]["code"] == -32602
    assert _rpc(tools, "resources/list")["error"]["code"] == -32601
