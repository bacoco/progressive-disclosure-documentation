from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from pdd.artifacts.disclosure import build_disclosure_contract
from pdd.artifacts.manifest import build_manifest
from pdd.generation.navigation import page_hashes, tree_pages, verify_owned_pages
from pdd.generation.planner import selected_sources
from pdd.generation.templates import architecture_page, index_page, sources_page
from pdd.inventory.models import Inventory
from pdd.recovery import GENERATED, to_recover
from pdd.safe_write import read, replace_files


def _summary_pages(inventory: Inventory, generated_at: str | None) -> dict[str, str]:
    sources = selected_sources(inventory)
    return {
        "INDEX.md": index_page(inventory, sources, generated_at),
        "sources.md": sources_page(sources, generated_at),
        "architecture.md": architecture_page(sources, generated_at),
    }


def _recognised(out: Path, artifacts: Path) -> dict[str, str]:
    try:
        former = Inventory.from_dict(json.loads((artifacts / "inventory.json").read_text(encoding="utf-8")))
        written = json.loads((artifacts / "manifest.json").read_text(encoding="utf-8"))["generated_at"]
        day = date.fromtimestamp(written).isoformat()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {}
    found = {}
    for name in ("INDEX.md", "sources.md", "architecture.md"):
        content = (out / name).read_bytes() if (out / name).is_file() else b""
        if _summary_pages(former, day)[name].encode("utf-8") == content:
            found[name] = hashlib.sha256(content).hexdigest()
    return found


def _unchanged(previous: bytes | str | None, manifest: dict[str, object]) -> dict[str, object]:
    try:
        former = json.loads(previous) if isinstance(previous, bytes) else None
    except ValueError:
        return manifest
    if isinstance(former, dict) and {**former, "generated_at": manifest["generated_at"]} == manifest:
        return {**manifest, "generated_at": former["generated_at"]}
    return manifest


def generate_docs(
    inventory: Inventory, out_dir: str | Path, generated_at: str | None = None,
    *, artifact_dir: str | Path | None = None,
) -> dict[str, object]:
    out = Path(out_dir)
    pdd_dir = Path(artifact_dir) if artifact_dir is not None else out.parent / ".pdd"
    for target in (out, pdd_dir, *(out / name for name in ("INDEX.md", "sources.md", "architecture.md")),
                   *(pdd_dir / name for name in ("inventory.json", "manifest.json", "disclosure.json",
                                                 "source-map.json", "overrides.jsonl", "stale-removals.jsonl"))):
        if target.is_symlink():
            raise ValueError(f"Linked generated path: {target}")

    sources = selected_sources(inventory)
    docs = _summary_pages(inventory, generated_at)
    navigation, evidence = tree_pages(inventory, out, generated_at)
    manifest_path = pdd_dir / "manifest.json"
    docs.update(navigation)
    paths = {name: out / name for name in docs}
    receipts = [pdd_dir / name for name in ("inventory.json", "source-map.json", "manifest.json", "disclosure.json")]
    before = {path: read(path) for path in (*paths.values(), *receipts)}
    stale = verify_owned_pages(out, manifest_path, docs, portable=artifact_dir is not None,
                               recognised=_recognised(out, pdd_dir))
    source_paths = [source.path for source in sources]
    source_map = {
        "schema": "pdd.source_map.v1",
        "documents": {**{name: source_paths for name in docs if name not in navigation}, **evidence},
        "sections": {
            "INDEX.md": [
                {"section": "Source Summary", "sources": source_paths},
                {"section": "Primary Sources", "sources": source_paths[:30]},
            ],
            "sources.md": [{"section": "Source Map", "sources": source_paths}],
            "architecture.md": [
                {
                    "section": "Architecture Notes",
                    "sources": [
                        source.path
                        for source in sources
                        if source.kind in {"code", "configuration"}
                    ],
                }
            ],
            **{name: [{"section": "Branch navigation", "sources": paths}] for name, paths in evidence.items()},
        },
    }
    manifest = build_manifest(out, docs.keys())
    manifest["tree_sha256"] = page_hashes(navigation)
    manifest["generated_sha256"] = page_hashes(docs)
    manifest = _unchanged(before[manifest_path], manifest)
    payloads = (inventory.to_dict(), source_map, manifest, build_disclosure_contract())
    after = {paths[name]: content.encode("utf-8") for name, content in docs.items()}
    after.update((path, json.dumps(payload, indent=2).encode("utf-8")) for path, payload in zip(receipts, payloads))
    for path in (*paths.values(), *receipts):
        path.parent.mkdir(parents=True, exist_ok=True)
    generated = pdd_dir / GENERATED.name
    replace_files({**before, **stale}, {**after, **dict.fromkeys(stale)}, recovery=generated,
                  names={path: path.relative_to(out).as_posix() for path in (*paths.values(), *stale)})
    (pdd_dir / "overrides.jsonl").touch(exist_ok=True)
    (pdd_dir / "stale-removals.jsonl").touch(exist_ok=True)
    return {"documents": sorted(docs), "sources": len(sources), "pdd_dir": str(pdd_dir),
            "to_recover": to_recover(pdd_dir.parent, pdd_dir)}
