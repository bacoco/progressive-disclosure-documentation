from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pdd.generation.renderer import generate_docs
from pdd.generation.navigation import tree_pages, verify_owned_pages
from pdd.inventory.models import Inventory
from pdd.inventory.scanner import scan_repo

FOUNDATION = """## Progressive disclosure (PDD)

Every project uses a short map at each branch for its code, skills, tests and
documentation. Describe the branch and its immediate children, then link to the
details. Start at [the repository map](docs/pdd/tree/INDEX.md), follow only the
relevant branches, and read the actual rules along the source path before editing.
Keep rules at the nearest common source folder they govern. Generated maps are
navigation, not authority. Update the map when structure or entry points change.
"""


def _project_root(repo: str | Path, required: tuple[str, ...]) -> Path:
    root = Path(repo).resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Not a project directory: {root}")
    for name in required:
        if (root / name).is_symlink():
            raise ValueError(f"Linked project entry: {name}")
    return root


def map_project(repo: str | Path) -> dict[str, object]:
    root = _project_root(repo, ("docs", "docs/pdd", ".pdd"))
    return generate_docs(scan_repo(root), root / "docs/pdd", artifact_dir=root / ".pdd")


def initialize(repo: str | Path, *, plan: bool = False) -> dict[str, object]:
    root = _project_root(repo, ("AGENTS.md", "CLAUDE.md", "docs", "docs/pdd", ".pdd"))
    files = (
        (root / "AGENTS.md", (b"## Progressive disclosure (PDD)", b"## Socle PDD"), FOUNDATION),
        (root / "CLAUDE.md", (b"@AGENTS.md",), "@AGENTS.md\n"),
    )
    pending = []
    for path, markers, rule in files:
        existing = path.read_bytes() if path.exists() else b""
        if not set(markers).intersection(existing.splitlines()):
            gap = b"" if not existing or existing.endswith(b"\n\n") else b"\n" if existing.endswith(b"\n") else b"\n\n"
            pending.append((path, gap + rule.encode()))
    if plan:
        return {"append": [path.name for path, _ in pending], "output": "docs/pdd", "writes": False}
    out = root / "docs/pdd"
    navigation, _ = tree_pages(scan_repo(root), out, None)
    verify_owned_pages(out, root / ".pdd/manifest.json",
                       ["INDEX.md", "sources.md", "architecture.md", *navigation],
                       hash_key="generated_sha256", portable=True)
    for path, addition in pending:
        with path.open("ab") as target:
            target.write(addition)
    return map_project(root)


def check_project(repo: str | Path, *, inventory: Inventory | None = None) -> dict[str, object]:
    root = Path(repo).resolve()
    for name in ("docs", "docs/pdd", ".pdd", ".pdd/inventory.json", ".pdd/manifest.json"):
        if (root / name).is_symlink():
            raise ValueError(f"Linked project entry: {name}")
    artifacts = root / ".pdd"
    try:
        previous = json.loads((artifacts / "inventory.json").read_text(encoding="utf-8"))
        manifest = json.loads((artifacts / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"current": False, "reason": "No generated repository map"}
    if (not isinstance(previous, dict) or not isinstance(previous.get("files"), list)
            or not isinstance(manifest, dict) or not isinstance(manifest.get("tree_sha256", {}), dict)):
        raise ValueError("Invalid project map receipt")
    former = {item.path: item.sha256 for item in Inventory.from_dict(previous).files if not item.generated}
    if inventory is None:
        inventory = scan_repo(root)
    current = {item.path: item.sha256 for item in inventory.files if not item.generated}
    changed = sorted(name for name in former.keys() | current.keys() if former.get(name) != current.get(name))
    maps = {}
    for name in manifest.get("tree_sha256", {}):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != ("tree",):
            raise ValueError(f"Invalid navigation path in manifest: {name}")
        file = root / "docs/pdd" / relative
        if file.is_file() and not file.is_symlink() and (root / "docs/pdd").resolve() in file.resolve().parents:
            maps[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    changed_maps = sorted(name for name, sha in manifest.get("tree_sha256", {}).items() if maps.get(name) != sha)
    return {"current": "tree/INDEX.md" in maps and not changed and not changed_maps and not inventory.unknowns,
            "changed_sources": changed, "changed_maps": changed_maps}
