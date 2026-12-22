from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from pdd.decision_store import DecisionError, identifiers, load, premise_state
from pdd.index.retrieval import search_connection
from pdd.index.sqlite_fts import fill_index


def premises_digest(content: dict) -> str:
    pairs = sorted({(item["path"], item["sha256"]) for item in content["sources"] + content["tests"]})
    return hashlib.sha256(json.dumps(pairs).encode()).hexdigest()


def _load_all(root: Path) -> tuple[dict[str, list[dict]], dict[str, str]]:
    readable, damaged = {}, {}
    for identifier in identifiers(root):
        try:
            readable[identifier] = load(root, identifier)
        except DecisionError as error:
            damaged[identifier] = error.code
    return readable, damaged


def _assessment(root: Path, readable: dict[str, list[dict]], identifier: str) -> dict[str, object]:
    content = readable[identifier][-1]["content"]
    replaced_by = [other for other, revisions in readable.items()
                   if revisions[-1]["content"]["state"] == "accepted"
                   and identifier in revisions[-1]["content"]["supersedes"]]
    premises = [{"path": item["path"], "kind": kind, "state": premise_state(root, item["path"], item["sha256"])}
                for kind in ("sources", "tests") for item in content[kind]]
    digest = premises_digest(content)
    stale = [index for index, item in enumerate(content["evidence"]) if item["premises_sha256"] != digest]
    if replaced_by:
        freshness = "remplacée"
    elif stale or any(item["state"] != "unchanged" for item in premises):
        freshness = "à réexaminer"
    else:
        freshness = "valide" if premises else "inconnue"
    return {"freshness": freshness, "superseded_by": replaced_by, "premises": premises, "stale_evidence": stale}


def _summary(root: Path, readable: dict[str, list[dict]], identifier: str) -> dict[str, object]:
    current = readable[identifier][-1]
    return {"id": identifier, "version": current["version"], "state": current["content"]["state"],
            "title": current["content"]["title"],
            "freshness": _assessment(root, readable, identifier)["freshness"]}


def get_decision(root: Path, arguments: dict) -> dict[str, object]:
    identifier = arguments["id"]
    revisions = load(root, identifier)
    readable = {**_load_all(root)[0], identifier: revisions}
    return {"id": identifier, "version": len(revisions), **_assessment(root, readable, identifier),
            "revisions": revisions}


def list_decisions(root: Path, arguments: dict) -> dict[str, object]:
    readable, damaged = _load_all(root)
    found = [_summary(root, readable, identifier) for identifier in readable]
    found += [{"id": identifier, "freshness": "inconnue", "error": code} for identifier, code in damaged.items()]
    return {"decisions": sorted(found, key=lambda item: item["id"])}


def _text(value: object) -> str:
    if isinstance(value, (dict, list)):
        return "\n".join(map(_text, value.values() if isinstance(value, dict) else value))
    return value if isinstance(value, str) else ""


def search_decisions(root: Path, arguments: dict) -> dict[str, object]:
    readable, damaged = _load_all(root)
    limit = arguments.get("limit", 20)
    query = " ".join('"' + word.replace('"', '""') + '"' for word in arguments["query"].split())
    connection = sqlite3.connect(":memory:")
    try:
        fill_index(connection, ((identifier, _text(revisions)) for identifier, revisions in readable.items()))
        hits = search_connection(connection, query, limit + 1)
    finally:
        connection.close()
    return {"results": [{**_summary(root, readable, hit["path"]), "snippet": hit["snippet"]} for hit in hits[:limit]],
            "truncated": len(hits) > limit, "unreadable": sorted(damaged)}
