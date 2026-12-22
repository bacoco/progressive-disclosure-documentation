import json
import subprocess
import sys

import pytest

from pdd.cli import main
from test_decisions import AUTHOR, SECRETS, decision, files, repo

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}


def exchange(root, *messages):
    lines = [m if isinstance(m, bytes) else json.dumps(m).encode() for m in messages]
    done = subprocess.run([sys.executable, "-m", "pdd_mcp", "--repo", str(root)],
                          input=b"\n".join(lines) + b"\n", capture_output=True, timeout=30)
    assert (done.returncode, done.stderr) == (0, b"")
    return [json.loads(line) for line in done.stdout.splitlines()]


def request(method, identifier=1, meta=META, **params):
    return {"jsonrpc": "2.0", "id": identifier, "method": method,
            "params": {**params, **({"_meta": meta} if meta is not None else {})}}


def call(name, arguments, identifier=1, **options):
    return request("tools/call", identifier, name=name, arguments=arguments, **options)


def through_mcp(root, operation, arguments):
    result = exchange(root, call(f"decision_{operation}", arguments))[0]["result"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["isError"], result["structuredContent"]


def through_cli(root, operation, arguments):
    done = subprocess.run([sys.executable, "-m", "pdd.cli", "decision", operation, "-", "--repo", str(root)],
                          input=json.dumps(arguments).encode(), capture_output=True, timeout=30)
    assert done.stderr == b""
    return done.returncode != 0, json.loads(done.stdout)


def test_cli_and_mcp_return_the_same_results_on_the_same_worktree(repo):
    assert through_mcp(repo, "record", decision("par-mcp"))[0] is False
    assert through_cli(repo, "record", decision("par-cli"))[0] is False
    link = {"id": "par-cli", "author": AUTHOR, "expected_version": 1, "reason": "Trace",
            "relation": "decision", "target": "par-mcp"}
    assert through_mcp(repo, "link", link)[1]["version"] == 2
    change = {"id": "par-mcp", "author": AUTHOR, "expected_version": 1, "reason": "Précision",
              "changes": {"title": "Titre révisé"}}
    assert through_cli(repo, "revise", change)[1]["version"] == 2
    before = files(repo)
    for operation, arguments in [
        ("get", {"id": "par-cli"}), ("get", {"id": "par-mcp"}), ("list", {}), ("search", {"query": "latence"}),
        ("revise", change), ("link", link), ("record", decision("par-cli")), ("get", {"id": "absente"}),
        ("record", decision("secret", problem=SECRETS["github"])),
        ("record", decision("dehors", sources=["../x"])), ("record", {}),
    ]:
        assert through_cli(repo, operation, arguments) == through_mcp(repo, operation, arguments), operation
    assert files(repo) == before


def test_files_stay_readable_after_the_server_stops_and_stale_records_are_not_valid(repo):
    server = subprocess.Popen([sys.executable, "-m", "pdd_mcp", "--repo", str(repo)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        server.stdin.write(json.dumps(call("decision_record", decision())).encode() + b"\n")
        server.stdin.flush()
        assert json.loads(server.stdout.readline())["result"]["isError"] is False
    finally:
        server.kill()
        server.communicate()
    assert through_cli(repo, "get", {"id": "limite-essais"})[1]["freshness"] == "valide"
    (repo / "src/envoi.py").write_text("ESSAIS = 7\n")
    assert through_cli(repo, "get", {"id": "limite-essais"})[1]["freshness"] == "à réexaminer"
    assert "valide" not in next(iter(files(repo).values())).decode()


def test_modern_discovery_and_tool_list(repo):
    discover, listed = exchange(repo, request("server/discover", "d"), request("tools/list", 2))
    assert discover["id"] == "d"
    assert discover["result"]["supportedVersions"] == ["2026-07-28"]
    for result in (discover["result"], listed["result"]):
        assert result["resultType"] == "complete"
        assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "pdd-mcp"
        assert isinstance(result["ttlMs"], int) and result["cacheScope"] == "public"
    tools = {tool["name"]: tool for tool in listed["result"]["tools"]}
    assert list(tools) == [f"decision_{name}" for name in ("record", "revise", "link", "get", "list", "search")]
    assert all(tool["description"] and tool["inputSchema"]["type"] == "object" for tool in tools.values())
    assert "$ref" not in json.dumps(listed)
    assert [name for name, tool in tools.items() if tool["annotations"]["readOnlyHint"]] == [
        "decision_get", "decision_list", "decision_search"]


@pytest.mark.parametrize("asked, answered", [("2025-11-25", "2025-11-25"), ("2024-11-05", "2024-11-05"),
                                              ("1900-01-01", "2025-11-25")])
def test_clients_using_the_older_handshake_are_served(repo, asked, answered):
    replies = exchange(
        repo, request("initialize", 1, None, protocolVersion=asked, capabilities={}, clientInfo={"name": "x", "version": "1"}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"}, request("ping", 2, None),
        request("tools/list", 3, None), call("decision_list", {}, 4, meta=None))
    assert [reply["id"] for reply in replies] == [1, 2, 3, 4]
    assert replies[0]["result"]["protocolVersion"] == answered
    assert replies[0]["result"]["capabilities"] == {"tools": {}}
    assert replies[1]["result"] == {}
    assert len(replies[2]["result"]["tools"]) == 6
    assert replies[3]["result"]["structuredContent"] == {"decisions": []}


def test_protocol_errors_do_not_stop_the_server(repo):
    old = {**META, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}
    incomplete = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
    replies = exchange(
        repo, b"{", b"\xff", b"[" * 100000, b"", [], {"jsonrpc": "2.0", "id": None, "method": "tools/list"},
        request("tools/list", 1, None), request("tools/list", 2, old), request("tools/list", 3, incomplete),
        request("absent", 4), call("absent", {}, 5), call("decision_list", [], 6),
        {"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": []},
        {"jsonrpc": "2.0", "method": "absent"}, request("tools/list", 8))
    assert [(r.get("id"), r.get("error", {}).get("code")) for r in replies] == [
        (None, -32700), (None, -32700), (None, -32700), (None, -32600), (None, -32600),
        (1, -32602), (2, -32022), (3, -32602), (4, -32601), (5, -32602), (6, -32602), (7, -32602), (8, None)]
    assert replies[6]["error"]["data"] == {"supported": ["2026-07-28"], "requested": "1900-01-01"}


@pytest.mark.parametrize("envelope", [{"jsonrpc": "1.0"}, {"jsonrpc": 2.0}, {"jsonrpc": None}, {}])
def test_a_message_outside_json_rpc_2_changes_nothing(repo, envelope):
    message = {**call("decision_record", decision(), 7), **envelope}
    if not envelope:
        del message["jsonrpc"]
    replies = exchange(repo, message, call("decision_list", {}, 8))
    assert (replies[0]["id"], replies[0]["error"]["code"]) == (7, -32600)
    assert replies[1]["result"]["structuredContent"] == {"decisions": []}
    assert files(repo) == {}


def test_server_is_bound_to_one_repository_and_refuses_an_invalid_one(repo, tmp_path):
    schema = json.dumps(exchange(repo, request("tools/list"))[0])
    assert '"repo"' not in schema
    for path in (tmp_path / "absent", repo / "src"):
        done = subprocess.run([sys.executable, "-m", "pdd_mcp", "--repo", str(path)], input=b"", capture_output=True)
        assert (done.returncode, done.stdout) == (2, b"") and done.stderr


def test_cli_accepts_inline_arguments_and_reports_invalid_json(repo, capsys):
    assert main(["decision", "list", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out) == {"decisions": []}
    assert main(["decision", "get", '{"id": "absente"}', "--repo", str(repo)]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "not_found"
    assert main(["decision", "get", SECRETS["github"], "--repo", str(repo)]) == 1
    shown = capsys.readouterr()
    assert json.loads(shown.out)["error"]["code"] == "invalid_json"
    assert SECRETS["github"] not in shown.out + shown.err


def test_the_engine_does_not_need_the_server():
    script = "import sys, pdd.cli; assert not any(name.startswith('pdd_mcp') for name in sys.modules)"
    subprocess.run([sys.executable, "-c", script], check=True)
