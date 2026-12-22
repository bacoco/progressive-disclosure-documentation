from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files

from pdd import __version__
from pdd.decision_store import project_root
from pdd.decisions import DecisionError, execute, operations

PROTOCOL = json.loads((files(__package__) / "protocol.json").read_text(encoding="utf-8"))
META = "io.modelcontextprotocol/"
INFO = {"name": "pdd-mcp", "version": __version__}
PREFIX = "decision_"


class ProtocolError(Exception):
    def __init__(self, code: int, data: dict[str, object] | None = None) -> None:
        super().__init__(code)
        self.error = {"code": code, "message": PROTOCOL["errors"][str(code)], **({"data": data} if data else {})}


def _tools() -> list[dict[str, object]]:
    return [{"name": PREFIX + name, "description": contract["description"], "inputSchema": contract["inputSchema"],
             "annotations": {"readOnlyHint": contract["read_only"], "destructiveHint": False, "openWorldHint": False}}
            for name, contract in operations().items()]


def _call(repo: str, params: dict) -> dict[str, object]:
    name, arguments = params.get("name"), params.get("arguments", {})
    known = isinstance(name, str) and name.startswith(PREFIX) and name.removeprefix(PREFIX) in operations()
    if not known or not isinstance(arguments, dict):
        raise ProtocolError(-32602)
    try:
        payload, failed = execute(repo, name.removeprefix(PREFIX), arguments), False
    except DecisionError as error:
        payload, failed = error.payload(), True
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "structuredContent": payload, "isError": failed}


class Server:
    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.legacy = False

    def _modern(self, method: str, params: dict, meta: dict) -> dict[str, object]:
        requested = meta.get(META + "protocolVersion")
        if not isinstance(requested, str):
            raise ProtocolError(-32602)
        if requested not in PROTOCOL["modern"]:
            raise ProtocolError(-32022, {"supported": PROTOCOL["modern"], "requested": requested})
        if not isinstance(meta.get(META + "clientCapabilities"), dict):
            raise ProtocolError(-32602)
        cache = {"ttlMs": PROTOCOL["cache_ms"], "cacheScope": "public"}
        if method == "server/discover":
            result = {"supportedVersions": PROTOCOL["modern"], "capabilities": {"tools": {}},
                      "instructions": PROTOCOL["instructions"], **cache}
        elif method == "tools/list":
            result = {"tools": _tools(), **cache}
        elif method == "tools/call":
            result = _call(self.repo, params)
        else:
            raise ProtocolError(-32601)
        return {"resultType": "complete", **result, "_meta": {META + "serverInfo": INFO}}

    def _handshake(self, method: str, params: dict) -> dict[str, object]:
        if method == "initialize":
            self.legacy = True
            asked, known = params.get("protocolVersion"), PROTOCOL["legacy"]
            return {"protocolVersion": asked if asked in known else known[0], "capabilities": {"tools": {}},
                    "serverInfo": INFO, "instructions": PROTOCOL["instructions"]}
        if not self.legacy:
            raise ProtocolError(-32602)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": _tools()}
        if method == "tools/call":
            return _call(self.repo, params)
        raise ProtocolError(-32601)

    def answer(self, line: bytes) -> dict[str, object] | None:
        identity = {}
        try:
            try:
                request = json.loads(line)
            except (ValueError, RecursionError):
                raise ProtocolError(-32700) from None
            if not isinstance(request, dict):
                raise ProtocolError(-32600)
            if type(request.get("id")) in (str, int):
                identity = {"id": request["id"]}
            if request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
                raise ProtocolError(-32600)
            if "id" not in request:
                return None
            if not identity:
                raise ProtocolError(-32600)
            params = request.get("params", {})
            meta = params.get("_meta", {}) if isinstance(params, dict) else None
            if not isinstance(meta, dict):
                raise ProtocolError(-32602)
            modern = META + "protocolVersion" in meta
            result = self._modern(request["method"], params, meta) if modern else self._handshake(request["method"], params)
            return {"jsonrpc": "2.0", **identity, "result": result}
        except ProtocolError as problem:
            return {"jsonrpc": "2.0", **identity, "error": problem.error}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pdd-mcp")
    parser.add_argument("--repo", required=True, help=PROTOCOL["help"])
    repo = parser.parse_args(argv).repo
    try:
        root = project_root(repo)
    except DecisionError as error:
        parser.error(error.payload()["error"]["message"])
    server = Server(str(root))
    for line in sys.stdin.buffer:
        if line.strip() and (reply := server.answer(line)) is not None:
            sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n")
            sys.stdout.buffer.flush()
    return 0
