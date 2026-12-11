from __future__ import annotations

from collections import Counter
from pathlib import Path

from pdd.foundation import check_project
from pdd.inventory.models import SourceFile
from pdd.inventory.scanner import scan_repo

_RULES = ("AGENTS.md", "CLAUDE.md")
_ENTRIES = ("README.md", "INDEX.md", "SKILL.md")


def _content_kind(path: Path, source: SourceFile, skills: set[Path]) -> str:
    if source.kind == "code" and (
        {"test", "tests", "__tests__"}.intersection(path.parent.parts)
        or path.stem.startswith("test_") or path.stem.endswith(("_test", ".test", ".spec"))
    ):
        return "tests"
    if any(folder in skills for folder in path.parents):
        return "skills"
    return "docs" if source.kind == "documentation" else source.kind


def audit_project(repo: str | Path, branch: str = ".") -> dict[str, object]:
    root = Path(repo).resolve(strict=True)
    scope = Path(branch)
    target = root / scope
    if scope.anchor or ".." in scope.parts or not target.is_dir() or target.resolve() != target:
        raise ValueError(f"Expected a repository-relative directory: {branch}")

    inventory = scan_repo(root)
    files = {Path(item.path): item for item in inventory.files if not item.generated}
    skills = {path.parent for path in files if path.name == "SKILL.md"}
    kinds: dict[Path, Counter[str]] = {scope: Counter()}
    children: dict[Path, set[Path]] = {scope: set()}
    for path, source in files.items():
        if not path.is_relative_to(scope):
            continue
        rel = path.relative_to(scope)
        kind = _content_kind(path, source, skills) if path.name not in _RULES else None
        if kind:
            kinds[scope][kind] += 1
        if len(rel.parts) > 1:
            child = scope / rel.parts[0]
            children[scope].add(child)
            child_kinds = kinds.setdefault(child, Counter())
            grandchildren = children.setdefault(child, set())
            if kind:
                child_kinds[kind] += 1
            if len(rel.parts) > 2:
                grandchildren.add(child / rel.parts[1])

    def existing(directory: Path, names: tuple[str, ...]) -> list[str]:
        return [path.as_posix() for name in names if (path := directory / name) in files]

    def summary(directory: Path) -> dict[str, object]:
        return {
            "path": directory.as_posix(),
            "entry_points": existing(directory, _ENTRIES),
            "local_rules": existing(directory, _RULES),
            "content": dict(sorted(kinds[directory].items())),
            "child_count": len(children[directory]),
        }

    try:
        map_status = check_project(root, inventory=inventory)
    except (KeyError, TypeError, ValueError):
        map_status = {"current": False, "reason": "Invalid project map receipt"}
    for key in ("changed_sources", "changed_maps"):
        paths = map_status.get(key)
        if isinstance(paths, list):
            map_status[key] = len(paths)
    return {
        "map": map_status,
        "branch": summary(scope),
        "children": [summary(child) for child in sorted(children[scope])],
        "inherited_rules": [
            rule for directory in reversed(scope.parents) for rule in existing(directory, _RULES)
        ],
        "scan_errors": inventory.unknowns,
    }
