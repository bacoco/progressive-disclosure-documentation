from __future__ import annotations

import re
from functools import cache
from pathlib import PurePath

from pdd.resources import message, resource_json


@cache
def _patterns() -> dict[str, re.Pattern[str]]:
    return {name: re.compile(pattern) for name, pattern in resource_json("secret-patterns.json").items()}


@cache
def _mask() -> str:
    return message("secret.masked")


def is_secret_path(path: PurePath) -> bool:
    return path.name.startswith(".env") or path.suffix.lower() in {".pem", ".key"}


def secret_in(value: object, field: str = "") -> dict[str, str] | None:
    if isinstance(value, str):
        kind = next((name for name, pattern in _patterns().items() if pattern.search(value)), None)
        return {"field": field, "kind": kind} if kind else None
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, item in items:
        name = f"{field}[{key}]" if isinstance(key, int) else f"{field}.{key}".lstrip(".")
        if found := secret_in(item, name):
            return found
    return None


def masked(value: object) -> object:
    if isinstance(value, str):
        for pattern in _patterns().values():
            value = pattern.sub(_mask(), value)
        return value
    if isinstance(value, dict):
        return {key: masked(item) for key, item in value.items()}
    return [masked(item) for item in value] if isinstance(value, list) else value
