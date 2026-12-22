from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from pdd.decision_format import choice, is_ambiguous, is_complete, problem
from pdd.decision_store import (
    JOURNAL, DecisionError, base_commit, exists, fingerprint, identifiers, load, project_root, publish,
    replacement_lock, require_present, require_unused, require_versionable, tracked_versions,
)
from pdd.decision_views import assessment, get_decision, list_decisions, load_all, premises_digest, search_decisions
from pdd.resources import resource_json
from pdd.schema_check import inline, violation
from pdd.secret_guard import secret_in

_LISTS = ("constraints", "supersedes", "sources", "tests", "evidence")


def operations() -> dict[str, dict]:
    contract = resource_json("decisions.json")
    return inline(contract["operations"], contract["$defs"])


def _merged(root: Path, content: dict, changes: dict) -> dict:
    captured = {**changes}
    for kind in ("sources", "tests"):
        if kind in changes:
            captured[kind] = [{"path": path, "sha256": fingerprint(root, path)}
                              for path in dict.fromkeys(changes[kind])]
    merged = {**content, **captured}
    if "evidence" in changes:
        digest = premises_digest(merged)
        merged["evidence"] = [{**item, "premises_sha256": digest} for item in changes["evidence"]]
    return merged


def _require_replaceable(root: Path, identifier: str, replaced: list[str]) -> None:
    pending, seen = list(replaced), set()
    while pending:
        current = pending.pop()
        if current == identifier:
            raise DecisionError("circular_replacement")
        if current not in seen:
            seen.add(current)
            pending += load(root, current)[-1]["content"]["supersedes"]


def _replacing(root: Path, identifier: str, replaced: list[str], write: Callable[[], dict]) -> dict[str, object]:
    if not replaced:
        return write()
    _require_replaceable(root, identifier, replaced)
    with replacement_lock(root):
        _require_replaceable(root, identifier, replaced)
        return write()


def _write(root: Path, arguments: dict, content: dict, earlier: list[dict]) -> dict[str, object]:
    identifier, version = arguments["id"], len(earlier) + 1
    if not is_complete(content):
        raise DecisionError("incomplete_decision")
    if is_ambiguous(content):
        raise DecisionError("ambiguous_options")
    require_unused(root, identifier, version)
    require_versionable(root, [f"{JOURNAL}/{identifier}/{version:04d}.json",
                               *(item["path"] for item in content["sources"] + content["tests"])])
    revision = {
        "schema": "pdd.decision.v1", "id": identifier, "version": version,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_commit": base_commit(root), "author": arguments["author"],
        "reason": arguments.get("reason"), "content": content,
    }
    if found := problem(revision, identifier, version):
        raise DecisionError("invalid_decision", **found)
    readable, damaged = load_all(root)
    readable[identifier] = [*earlier, revision]
    freshness = assessment(root, readable, damaged, identifier)["freshness"]
    return {"id": identifier, "version": version, "path": publish(root, revision), "freshness": freshness}


def _record(root: Path, arguments: dict) -> dict[str, object]:
    identifier = arguments["id"]
    require_present(root, identifier, tracked_versions(root))
    if exists(root, identifier):
        raise DecisionError("already_exists")
    content = {key: value for key, value in arguments.items() if key not in ("id", "author")}
    empty = {**{name: [] for name in _LISTS}, "links": []}
    try:
        return _replacing(root, identifier, content.get("supersedes", []),
                          lambda: _write(root, arguments, _merged(root, empty, content), []))
    except FileExistsError:
        raise DecisionError("already_exists") from None


def _next(root: Path, arguments: dict, change: Callable[[dict], dict]) -> dict[str, object]:
    expected = arguments["expected_version"]
    revisions = load(root, arguments["id"])
    if len(revisions) != expected:
        raise DecisionError("version_conflict", expected=expected, current=len(revisions))
    content = change(revisions[-1]["content"])
    try:
        return _write(root, arguments, content, revisions)
    except FileExistsError:
        current = len(load(root, arguments["id"]))
        raise DecisionError("version_conflict", expected=expected, current=current) from None


def _revise(root: Path, arguments: dict) -> dict[str, object]:
    changes = arguments["changes"]

    def change(content: dict) -> dict:
        merged = _merged(root, content, changes)
        if choice(merged) != choice(content) and "after_observed" not in changes:
            merged.pop("after_observed", None)
        if is_ambiguous(content) and "evidence" not in changes:
            digest = premises_digest(content)
            merged["evidence"] = [{**item, "premises_sha256": digest} for item in content["evidence"]]
        return merged

    return _replacing(root, arguments["id"], changes.get("supersedes", []), lambda: _next(root, arguments, change))


def _link(root: Path, arguments: dict) -> dict[str, object]:
    relation, target = arguments["relation"], arguments["target"]
    kind = {"source": "sources", "test": "tests"}.get(relation)
    if relation == "decision" and target not in identifiers(root, tracked_versions(root)):
        raise DecisionError("not_found")

    def change(content: dict) -> dict:
        if kind is None:
            return {**content, "links": [*content["links"], {"relation": relation, "target": target}]}
        kept = [item for item in content[kind] if item["path"] != target]
        return {**content, kind: [*kept, {"path": target, "sha256": fingerprint(root, target)}]}

    return _next(root, arguments, change)


_HANDLERS = {"record": _record, "revise": _revise, "link": _link, "get": get_decision,
             "list": list_decisions, "search": search_decisions}


def execute(repo: str | Path, operation: str, arguments: object) -> dict[str, object]:
    contract = operations().get(operation)
    if contract is None:
        raise DecisionError("unknown_operation")
    if found := violation(arguments, contract["inputSchema"]):
        raise DecisionError("invalid_arguments", **found)
    if not contract["read_only"] and (found := secret_in(arguments)):
        raise DecisionError("secret_detected", **found)
    try:
        return _HANDLERS[operation](project_root(repo), arguments)
    except OSError as error:
        raise DecisionError("io_error", reason=error.strerror) from error
