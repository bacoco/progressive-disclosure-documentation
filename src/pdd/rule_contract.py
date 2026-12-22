from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

from pdd.resources import message, resource_bytes, resource_json

NAVIGATION_TITLES = (b"## Progressive disclosure (PDD)", b"## Socle PDD")
CLAUDE_IMPORT = b"@AGENTS.md\n"
_CODE_SPAN = re.compile(rb"(?s)```.*?```|`[^`\n]*`")
_IMPORT = re.compile(rb"(?<![\w@])@(?:\./)?AGENTS\.md(?!\.?[\w/-])")


def rule_bytes() -> bytes:
    return resource_bytes("rule.md")


def previous_rules() -> list[dict[str, object]]:
    return resource_json("rule.json")["previous"]


def _identity() -> dict[str, str]:
    return {"version": resource_json("rule.json")["version"],
            "sha256": hashlib.sha256(rule_bytes()).hexdigest()}


def rule_contract() -> dict[str, object]:
    rule = rule_bytes()
    return {"schema": "pdd.rule.v1", **_identity(), "bytes": len(rule), "text": rule.decode("utf-8")}


def appended(existing: bytes, block: bytes) -> bytes:
    if not existing or existing.endswith(b"\n\n"):
        return existing + block
    return existing + (b"\n" if existing.endswith(b"\n") else b"\n\n") + block


def _titles(content: bytes) -> list[int]:
    title = rule_bytes().split(b"\n", 1)[0]
    return [found.start() for found in re.finditer(rb"(?m)^" + re.escape(title) + rb"[ \t\r]*$", content)]


def rule_state(content: bytes) -> str:
    offsets = _titles(content)
    if offsets:
        current = all(content.startswith(rule_bytes(), offset) for offset in offsets)
        return "regle_a_jour" if current else "regle_obsolete"
    return "regle_obsolete" if set(NAVIGATION_TITLES).intersection(content.splitlines()) else "regle_absente"


def _updated(content: bytes, name: str) -> bytes:
    rule = rule_bytes()
    for offset in reversed(_titles(content)):
        if content.startswith(rule, offset):
            continue
        for old in previous_rules():
            end = offset + old["bytes"]
            if hashlib.sha256(content[offset:end]).hexdigest() == old["sha256"]:
                content = content[:offset] + rule + content[end:]
                break
        else:
            raise ValueError(message("error.rule.edited", name=name))
    return content if _titles(content) else appended(content, rule)


def _read(path: Path) -> bytes:
    return path.read_bytes() if path.exists() else b""


def _reaches_claude(content: bytes) -> bool:
    return rule_state(content) == "regle_a_jour" or bool(_IMPORT.search(_CODE_SPAN.sub(b"", content)))


def _project(repo: str | Path) -> Path:
    root = Path(repo).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    return root


def check_rule(repo: str | Path) -> dict[str, object]:
    root = _project(repo)
    status = rule_state(_read(root / "AGENTS.md"))
    if status == "regle_a_jour" and not _reaches_claude(_read(root / "CLAUDE.md")):
        status = "regle_non_reliee"
    return {"schema": "pdd.rule-check.v1", "status": status, **_identity()}


def _replace(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("xb") as target:
            target.write(content)
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install_rule(repo: str | Path) -> dict[str, object]:
    root = _project(repo)
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    pending = []
    content = _read(agents)
    updated = _updated(content, agents.name)
    if updated != content:
        pending.append((agents, updated))
    linked = _read(claude)
    if not _reaches_claude(linked):
        pending.append((claude, appended(linked, CLAUDE_IMPORT)))
    for path, _ in pending:
        if path.is_symlink():
            raise ValueError(message("error.rule.linked", name=path.name))
    for path, data in pending:
        _replace(path, data)
    return {**check_rule(root), "changed": [path.name for path, _ in pending]}
