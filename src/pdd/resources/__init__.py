from __future__ import annotations

import json
from importlib.resources import files


def resource_bytes(name: str) -> bytes:
    return (files(__name__) / name).read_bytes()


def resource_json(name: str) -> dict:
    return json.loads(resource_bytes(name).decode("utf-8"))


def message(key: str, **values: object) -> str:
    return resource_json("messages.json")[key].format(**values)
