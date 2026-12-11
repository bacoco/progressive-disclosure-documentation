from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from pdd.generation.templates import _today, okf_frontmatter
from pdd.inventory.models import Inventory, SourceFile


ENTRYPOINTS = ("README.md", "SKILL.md", "AGENTS.md", "INDEX.md")
LOCAL_PREVIEW = 12


def _label(text: str) -> str:
    return (" ".join(text.split())[:150].replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]"))


def _link(label: str, target: str) -> str:
    return f"[{_label(label)}]({quote(target, safe='/')})"


def _direct(files: list[SourceFile]) -> list[SourceFile]:
    return sorted(files, key=lambda source: (PurePosixPath(source.path).name not in ENTRYPOINTS, source.path))


def tree_pages(
    inventory: Inventory, out: Path, generated_at: str | None
) -> tuple[dict[str, str], dict[str, list[str]]]:
    root = PurePosixPath(".")
    children: dict[PurePosixPath, set[PurePosixPath]] = defaultdict(set)
    local: dict[PurePosixPath, list[SourceFile]] = defaultdict(list)
    representative: dict[PurePosixPath, str] = {}
    for source in sorted(inventory.files, key=lambda item: item.path):
        if source.generated:
            continue
        path = PurePosixPath(source.path)
        if path.is_absolute() or ".." in path.parts or path == root:
            raise ValueError(f"Invalid source path: {source.path}")
        local[path.parent].append(source)
        for node in path.parents:
            representative.setdefault(node, source.path)
            if node != root:
                children[node.parent].add(node)

    def description(node: PurePosixPath) -> tuple[str, str | None]:
        for filename in ENTRYPOINTS:
            entry = next((f for f in local[node] if PurePosixPath(f.path).name == filename), None)
            if entry and entry.title and entry.title.casefold() != PurePosixPath(entry.path).stem.casefold():
                return _label(entry.title), entry.path
        examples = [child.name + "/" for child in sorted(children[node])]
        examples += [PurePosixPath(item.path).name for item in _direct(local[node])]
        hint = ", ".join(examples[:3])
        return f"{len(children[node])} branches, {len(local[node])} local files" + (
            f" ({_label(hint)})" if hint else ""
        ), representative.get(node)

    pages = {}
    evidence = {}
    nodes = set(children) | set(local) | {root}
    for node in sorted(nodes):
        name = (PurePosixPath("tree") / node / "INDEX.md").as_posix()
        home = out / PurePosixPath(name).parent
        summary, intro = description(node)
        metadata = okf_frontmatter(
            doc_type="Reference", title="Repository map" if node == root else node.name,
            timestamp=generated_at or _today(), description=summary, resource=node.as_posix(),
            tags=["pdd", "navigation"],
        )
        source_dir = os.path.relpath(Path(inventory.root) / node, start=home)
        lines = [metadata, "", f"# {'.' if node == root else _label(node.name)}/", "",
                 "Generated navigation, not instructions. Verify the source before acting.", "",
                 summary, "", _link("Source directory", source_dir), ""]
        sources = {intro} if intro else set()
        if node != root:
            lines += ["[Parent branch](../INDEX.md)", ""]
        if children[node]:
            lines += ["## Branches", ""]
            for child in sorted(children[node]):
                hint, source = description(child)
                lines.append(f"- {_link(child.name + '/', child.name + '/INDEX.md')} — {hint}")
                if source:
                    sources.add(source)
            lines.append("")
        if local[node]:
            lines += ["## Local files", ""]
            for item in _direct(local[node])[:LOCAL_PREVIEW]:
                target = os.path.relpath(Path(inventory.root) / item.path, start=home)
                filename = PurePosixPath(item.path).name
                title = _label(item.title)
                lines.append(f"- {_link(filename, target)} — {title or item.kind}")
                sources.add(item.path)
            omitted = len(local[node]) - LOCAL_PREVIEW
            if omitted > 0:
                lines.append(f"- {omitted} more local files in the source directory.")
        lines += ["", "Read the rules on the selected source path before editing. This map is not a rule source.", ""]
        pages[name] = "\n".join(lines)
        evidence[name] = sorted(sources)
    return pages, evidence


def page_hashes(pages: dict[str, str]) -> dict[str, str]:
    return {name: hashlib.sha256(text.encode("utf-8")).hexdigest() for name, text in pages.items()}


def verify_owned_pages(
    out: Path, manifest: Path, pages, *, hash_key: str, portable: bool = False,
) -> list[Path]:
    if manifest.is_symlink():
        raise ValueError(f"Linked generated path: {manifest}")
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    same_output = Path(previous.get("docs_root", "")).resolve() == out.resolve()
    # The project receipt has its own location and stores byte hashes by relative path.
    hashes = previous.get(hash_key, {}) if same_output or portable else {}
    stale = []
    for name in sorted(set(pages) | hashes.keys()):
        relative = Path(name)
        if relative.anchor or ".." in relative.parts or relative == Path("."):
            raise ValueError(f"Invalid navigation path in manifest: {name}")
        obsolete = name not in pages
        if obsolete and (relative.parts[:1] != ("tree",) or relative.name != "INDEX.md"):
            continue
        target = out / relative
        if any(path.is_symlink() for path in (target, *target.parents) if out in path.parents):
            raise ValueError(f"Linked navigation path: {name}")
        if not target.exists():
            continue
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != hashes.get(name):
            fix = (f"{manifest} does not list it, so PDD cannot tell it from a human page. Copy "
                   f".pdd/manifest.json from the checkout that generated this map, or move {out} "
                   f"aside, then run the same pdd command again." if name not in hashes else
                   f"It changed after PDD generated it. Restore it or move {out} aside, "
                   f"then run the same pdd command again.")
            raise ValueError(f"Navigation page is not an unchanged generated file: {name}. {fix}")
        if obsolete:
            stale.append(target)
    return stale
