from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path

from pdd.instructions import active_matches, active_text, headings, read_instructions, real
from pdd.resources import message, resource_bytes, resource_json
from pdd.safe_write import read, replace_files, require_unwritten

NAVIGATION_TITLES = (b"## Progressive disclosure (PDD)", b"## Socle PDD")
CLAUDE_IMPORT = b"@AGENTS.md\n"
_NAVIGATION = re.compile(rb"(?m)^(?:" + b"|".join(map(re.escape, NAVIGATION_TITLES)) + rb")[ \t\r]*$")
_TITLE_LINE = re.compile(rb"(?mi)^(?:(?:[ \t>]|[-*+][ \t]|[0-9]{1,9}[.)][ \t])*(?P<html><h[1-6]\b[^\n]*</h[1-6]>)"
                         rb"|[ \t>]*(?P<bold>(\*\*|__)[^\n]*\3[^\n]*))$")
_DECORATION = re.compile(r"<[^>]*>|\{[^{}]*\}")
_WORD = re.compile(r"[^\W_]+")
_SENTENCE = re.compile(r"(?<=\.)\s+")
SENTENCE_WORDS = 6
RECOVERY = Path(".pdd/recovery")
CLAUDE_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")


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
    try:
        existing.decode("utf-8")
    except UnicodeDecodeError:
        return existing
    if not existing or existing.endswith(b"\n\n"):
        return existing + block
    return existing + (b"\n" if existing.endswith(b"\n") else b"\n\n") + block


def has_navigation(content: bytes) -> bool:
    return bool(active_matches(_NAVIGATION, content))


def _words(text: str) -> str:
    return f" {' '.join(_WORD.findall(unicodedata.normalize('NFKC', text).casefold()))} "


def _name(title: bytes) -> str:
    return _words(_DECORATION.sub(" ", title.decode("utf-8", "replace")))


def _rule_titles(content: bytes) -> list[int]:
    expected = _name(rule_bytes().split(b"\n", 1)[0])
    found = [*headings(content), *((start, line["html"] or line["bold"]) for start, line in active_matches(_TITLE_LINE, content))]
    return sorted({start for start, title in found if _name(title).startswith(expected)})


@cache
def _sentences() -> list[str]:
    body = active_text(rule_bytes()).split(b"\n", 1)[1].decode("utf-8")
    found = map(_words, _SENTENCE.split(body))
    return [sentence for sentence in found if len(sentence.split()) >= SENTENCE_WORDS]


def _has_body(content: bytes, exact: list[int]) -> bool:
    visible = bytearray(active_text(content))
    size = len(rule_bytes())
    for offset in exact:
        visible[offset:offset + size] = b" " * size
    text = _words(visible.decode("utf-8", "replace"))
    return 2 * sum(sentence in text for sentence in _sentences()) >= len(_sentences())


def _copies(content: bytes) -> tuple[int, int]:
    offsets = _rule_titles(content)
    exact = [offset for offset in offsets if content.startswith(rule_bytes(), offset)]
    return len(exact), len(offsets) - len(exact) or int(_has_body(content, exact))


def _exact(contents: Iterable[bytes]) -> int:
    return sum(_copies(content)[0] for content in contents)


def rule_state(contents: Iterable[bytes]) -> str:
    contents = list(contents)
    if any(_copies(content)[1] for content in contents):
        return "regle_obsolete"
    if exact := _exact(contents):
        return "regle_a_jour" if exact == 1 else "regle_dupliquee"
    return "regle_obsolete" if any(map(has_navigation, contents)) else "regle_absente"


def _project(repo: str | Path) -> Path:
    root = Path(repo).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    return root


def _agents(root: Path, contents: Mapping[Path, bytes] | None = None) -> dict[Path, bytes]:
    return read_instructions([root / "AGENTS.md"], imports=False, contents=contents)


def _claude(root: Path, contents: Mapping[Path, bytes] | None = None, within: Path | None = None) -> dict[Path, bytes]:
    return read_instructions([root / name for name in CLAUDE_FILES], imports=True, contents=contents, within=within)


def project_status(root: Path, contents: Mapping[Path, bytes] | None = None) -> str:
    agents = rule_state(_agents(root, contents).values())
    claude = rule_state(_claude(root, contents).values())
    for conflict in ("regle_obsolete", "regle_dupliquee"):
        if conflict in (agents, claude):
            return conflict
    if agents == "regle_absente":
        return agents
    inside = rule_state(_claude(root, contents, within=root).values())
    return "regle_a_jour" if claude == inside == "regle_a_jour" else "regle_non_reliee"


def check_rule(repo: str | Path) -> dict[str, object]:
    return {"schema": "pdd.rule-check.v1", "status": project_status(_project(repo)), **_identity()}


def check_instructions(file: str | Path, *, imports: bool) -> dict[str, object]:
    contents = read_instructions([Path(file)], imports=imports)
    if not contents:
        raise FileNotFoundError(file)
    copies = {path: _copies(text) for path, text in contents.items()}
    return {"schema": "pdd.rule-file.v1", "status": rule_state(contents.values()), **_identity(),
            "files": [{"path": str(path), "exact": exact, "stale": stale} for path, (exact, stale) in copies.items()]}


def has_conflict(root: Path, contents: Mapping[Path, bytes]) -> bool:
    return any(_exact(loaded.values()) > 1 or any(_copies(text)[1] for text in loaded.values())
               for loaded in (_agents(root, contents), _claude(root, contents)))


def with_rule(content: bytes) -> bytes:
    updated = appended(content, rule_bytes())
    return content if _exact([content]) or not _exact([updated]) else updated


def with_import(root: Path, contents: Mapping[Path, bytes]) -> bytes | None:
    agents, claude = real(root / "AGENTS.md"), real(root / "CLAUDE.md")
    loaded = _claude(root, contents)
    others = (text for path, text in loaded.items() if path != agents)
    if agents in _claude(root, contents, within=root) or _exact(others):
        return None
    updated = appended(loaded.get(claude, b""), CLAUDE_IMPORT)
    return updated if agents in _claude(root, {**contents, claude: updated}, within=root) else None


def _current(content: bytes, name: str) -> bytes:
    rule = rule_bytes()
    for offset in reversed(_rule_titles(content)):
        if content.startswith(rule, offset):
            continue
        for old in previous_rules():
            end = offset + old["bytes"]
            if hashlib.sha256(content[offset:end]).hexdigest() == old["sha256"]:
                content = content[:offset] + rule + content[end:]
                break
        else:
            raise ValueError(message("error.rule.edited", name=name))
    if _copies(content)[1]:
        raise ValueError(message("error.rule.edited", name=name))
    return content


def kept_names(root: Path, former: Mapping[Path, Path]) -> list[str]:
    return [path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path) for path in former.values()]


def install_rule(repo: str | Path) -> dict[str, object]:
    root = _project(repo)
    names = {}
    for name in ("AGENTS.md", "CLAUDE.md"):
        names.setdefault(real(root / name), name)
    found = {path: read(path) for path in names}
    before = {path: content or b"" for path, content in found.items()}
    after = {path: _current(before[path], name) for path, name in names.items()}
    agents = real(root / "AGENTS.md")
    after[agents] = with_rule(after[agents])
    if (linked := with_import(root, after)) is not None:
        after[real(root / "CLAUDE.md")] = linked
    changed = [path for path in names if after[path] != before[path]]
    for path in changed:
        if (root / names[path]).is_symlink():
            raise ValueError(message("error.rule.linked", name=names[path]))
    status = project_status(root, after)
    if status != "regle_a_jour":
        raise ValueError(message("error.rule.conflict", status=status))
    former = replace_files(found, {path: after[path] for path in changed}, recovery=root / RECOVERY)
    result = {**check_rule(root), "changed": [names[path] for path in changed], "recovery": kept_names(root, former)}
    require_unwritten(found, former)
    return result
