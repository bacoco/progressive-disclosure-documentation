from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from pdd.decision_format import choice, is_ambiguous
from pdd.decision_store import DecisionError, identifiers, load, premise_state, tracked_versions
from pdd.index.retrieval import search_connection
from pdd.index.sqlite_fts import fill_index


def premises_digest(content: dict) -> str:
    pairs = sorted({(item["path"], item["sha256"]) for item in content["sources"] + content["tests"]})
    return hashlib.sha256(json.dumps([pairs, choice(content)]).encode()).hexdigest()


def load_all(root: Path) -> tuple[dict[str, list[dict]], dict[str, str]]:
    readable, damaged = {}, {}
    tracked = tracked_versions(root)
    for identifier in identifiers(root, tracked):
        try:
            readable[identifier] = load(root, identifier, tracked)
        except DecisionError as error:
            damaged[identifier] = error.code
    return readable, damaged


def _replaced(contents: dict[str, dict], identifier: str) -> set[str]:
    pending, seen = [identifier], set()
    while pending:
        content = contents.get(pending.pop())
        if content and content["state"] == "accepted":
            pending += set(content["supersedes"]) - seen
            seen.update(content["supersedes"])
    return seen


def assessment(root: Path, readable: dict[str, list[dict]], damaged: dict[str, str], identifier: str) -> dict[str, object]:
    contents = {other: revisions[-1]["content"] for other, revisions in readable.items()}
    content = contents[identifier]
    replaced_by = [other for other, found in contents.items()
                   if found["state"] == "accepted" and identifier in found["supersedes"]]
    premises = [{"path": item["path"], "kind": kind, "state": premise_state(root, item["path"], item["sha256"])}
                for kind in ("sources", "tests") for item in content[kind]]
    digest = premises_digest(content)
    stale = [index for index, item in enumerate(content["evidence"]) if item["premises_sha256"] != digest]
    if identifier in _replaced(contents, identifier):
        freshness = "à réexaminer"
    elif replaced_by:
        freshness = "remplacée"
    elif stale or is_ambiguous(content) or any(item["state"] != "unchanged" for item in premises):
        freshness = "à réexaminer"
    else:
        freshness = "valide" if premises and not damaged else "inconnue"
    return {"freshness": freshness, "superseded_by": replaced_by, "premises": premises, "stale_evidence": stale,
            "unreadable": sorted(damaged)}


def _summary(root: Path, readable: dict[str, list[dict]], damaged: dict[str, str], identifier: str) -> dict[str, object]:
    current = readable[identifier][-1]
    return {"id": identifier, "version": current["version"], "state": current["content"]["state"],
            "title": current["content"]["title"],
            "freshness": assessment(root, readable, damaged, identifier)["freshness"]}


def get_decision(root: Path, arguments: dict) -> dict[str, object]:
    identifier = arguments["id"]
    revisions = load(root, identifier)
    readable, damaged = load_all(root)
    readable[identifier] = revisions
    return {"id": identifier, "version": len(revisions), **assessment(root, readable, damaged, identifier),
            "revisions": revisions}


def list_decisions(root: Path, arguments: dict) -> dict[str, object]:
    readable, damaged = load_all(root)
    found = [_summary(root, readable, damaged, identifier) for identifier in readable]
    found += [{"id": identifier, "freshness": "inconnue", "error": code} for identifier, code in damaged.items()]
    return {"decisions": sorted(found, key=lambda item: item["id"])}


def _text(value: object) -> str:
    if isinstance(value, (dict, list)):
        return "\n".join(map(_text, value.values() if isinstance(value, dict) else value))
    return value if isinstance(value, str) else ""


def search_decisions(root: Path, arguments: dict) -> dict[str, object]:
    readable, damaged = load_all(root)
    limit = arguments.get("limit", 20)
    query = " ".join('"' + word.replace('"', '""') + '"' for word in arguments["query"].split())
    connection = sqlite3.connect(":memory:")
    try:
        fill_index(connection, ((identifier, _text(revisions)) for identifier, revisions in readable.items()))
        hits = search_connection(connection, query, limit + 1)
    finally:
        connection.close()
    return {"results": [{**_summary(root, readable, damaged, hit["path"]), "snippet": hit["snippet"]} for hit in hits[:limit]],
            "truncated": len(hits) > limit, "unreadable": sorted(damaged)}
