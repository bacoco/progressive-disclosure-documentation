from __future__ import annotations

import unicodedata
from functools import cache

from pdd.resources import resource_json
from pdd.schema_check import inline, violation


@cache
def _schema() -> dict:
    contract = resource_json("decisions.json")
    return inline(contract["revision"], contract["$defs"])


def chosen(content: dict) -> list[str]:
    return [option["title"] for option in content["options"] if option["chosen"]]


def is_ambiguous(content: dict) -> bool:
    titles = [" ".join(unicodedata.normalize("NFKC", option["title"]).casefold().split())
              for option in content["options"]]
    return len(set(titles)) < len(titles)


def choice(content: dict) -> list:
    return content["options"] if is_ambiguous(content) else chosen(content)


def is_complete(content: dict) -> bool:
    count = len(chosen(content))
    return (count == 1 or (count == 0 and content["state"] != "accepted")) and (
        len(content["options"]) != 1 or "sole_constraint" in content)


def problem(revision: object, identifier: str, version: int) -> dict[str, str] | None:
    if found := violation(revision, _schema()):
        return found
    if (revision["id"], revision["version"]) != (identifier, version):
        return {"field": "version", "rule": "identity"}
    return None if is_complete(revision["content"]) else {"field": "content.options", "rule": "choice"}
