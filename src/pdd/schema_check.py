from __future__ import annotations

import re

_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}


def inline(node: object, definitions: dict[str, object]) -> object:
    if isinstance(node, list):
        return [inline(item, definitions) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return inline(definitions[node["$ref"].rsplit("/", 1)[1]], definitions)
    return {key: inline(value, definitions) for key, value in node.items()}


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def violation(value: object, schema: dict, field: str = "") -> dict[str, str] | None:
    allowed = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if type(value) not in {_TYPES[name] for name in allowed}:
        return {"field": field, "rule": "type"}
    if "enum" in schema and value not in schema["enum"]:
        return {"field": field, "rule": "enum"}
    if isinstance(value, str):
        if not _encodable(value):
            return {"field": field, "rule": "encoding"}
        if len(value) > schema.get("maxLength", len(value)):
            return {"field": field, "rule": "maxLength"}
        if not re.search(re.sub(r"\$$", r"\\Z", schema.get("pattern", "")), value):
            return {"field": field, "rule": "pattern"}
    elif type(value) is int:
        if value < schema.get("minimum", value):
            return {"field": field, "rule": "minimum"}
        if value > schema.get("maximum", value):
            return {"field": field, "rule": "maximum"}
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            return {"field": field, "rule": "minItems"}
        if len(value) > schema.get("maxItems", len(value)):
            return {"field": field, "rule": "maxItems"}
        for index, item in enumerate(value):
            if found := violation(item, schema["items"], f"{field}[{index}]"):
                return found
    elif isinstance(value, dict):
        for name in schema["required"]:
            if name not in value:
                return {"field": f"{field}.{name}".lstrip("."), "rule": "required"}
        if value.keys() - schema["properties"].keys():
            return {"field": field, "rule": "additionalProperties"}
        if len(value) < schema.get("minProperties", 0):
            return {"field": field, "rule": "minProperties"}
        for name, item in value.items():
            if found := violation(item, schema["properties"][name], f"{field}.{name}".lstrip(".")):
                return found
    return None
