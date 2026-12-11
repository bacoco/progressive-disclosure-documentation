from __future__ import annotations

import json
from pathlib import Path


def grounding_receipt(docs_dir: str | Path, source_map_path: str | Path) -> dict[str, object]:
    source_map = Path(source_map_path)
    root = Path(docs_dir)
    docs = [path.name for path in root.glob("*.md")]
    mapping: dict[str, object] = {}
    if source_map.exists():
        try:
            payload = json.loads(source_map.read_text(encoding="utf-8"))
            raw_mapping = payload.get("documents", {})
            if isinstance(raw_mapping, dict):
                mapping = raw_mapping
        except (OSError, json.JSONDecodeError):
            mapping = {}
    branch_pages = [
        path for path in mapping
        if path.startswith("tree/") and path.endswith("/INDEX.md") and ".." not in Path(path).parts
    ]
    docs.extend(branch_pages)

    missing_mappings = sorted(doc for doc in docs if doc not in mapping)
    missing_documents = sorted(doc for doc in branch_pages if not (root / doc).is_file())
    empty_mappings = sorted(
        doc
        for doc in docs
        if doc in mapping and isinstance(mapping[doc], list) and not mapping[doc]
    )
    ok = source_map.exists() and bool(docs) and not missing_mappings and not missing_documents and not empty_mappings
    return {
        "schema": "pdd.grounding.v1",
        "status": "pass" if ok else "fail",
        "source_map": str(source_map),
        "documents": sorted(docs),
        "mapped_documents": sorted(mapping),
        "missing_mappings": missing_mappings,
        "missing_documents": missing_documents,
        "empty_mappings": empty_mappings,
        "requires_human_review": not ok,
    }
