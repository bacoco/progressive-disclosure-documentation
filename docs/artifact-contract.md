# Artifact Contract

PDD consumers should read artifacts from `.pdd/`.

Known consumers and guards:

- [PDG](https://github.com/bacoco/progressive-disclosure-guard) enforces when
  PDD artifacts are required; it must not duplicate this engine.
- [PDD-IAR](https://github.com/bacoco/progressive-disclosure-iar) reads this
  artifact contract to investigate source evidence.

Required artifacts:

- `inventory.json`: scanned source evidence.
- `source-map.json`: generated docs mapped to source evidence.
- `manifest.json`: generation metadata and document list.
- `disclosure.json`: ordered disclosure layers and answering contract.
- `review/coverage.json`: coverage receipt.
- `review/grounding.json`: grounding receipt.
- `review/regression.json`: regression receipt.

Generated Markdown documents carry an Open Knowledge Format (OKF) YAML frontmatter (`type`,
`title`, `description`, `resource`, `tags`, `timestamp`) and cross-links; the `resource` field
points back to the grounding source. This is a convenience for OKF-aware consumers — it does not
change the rule below: consumers must not assume generated Markdown alone is the source of truth.
The `.pdd/` receipts remain the authority on provenance and review.

## Inventory Metadata

Each source entry includes disclosure metadata for consumers:

- `source_type`: normalized source class such as `documentation`,
  `implementation`, or `configuration`.
- `authority`: whether the artifact is `primary`, `derived`, `asset`, or
  `supporting` evidence.
- `freshness`: `current` or `stale`.
- `version`: the first 12 characters of the source hash for compact trace
  display.

## Source Map Sections

`source-map.json` keeps the legacy `documents` mapping and also includes a
`sections` mapping. Section mappings let consumers progressively disclose the
specific evidence behind each generated surface before using it in an answer.

## Answering Contract

`disclosure.json` marks generated docs as non-authoritative. Answering consumers
must verify against `inventory.json`, `source-map.json`,
`review/grounding.json`, `overrides.jsonl`, and `stale-removals.jsonl` before
presenting generated documentation as evidence-backed.

`recovery/` is not an artifact. It holds former versions of instruction files for
their author, stays out of Git and must not be read or published by consumers. Each
replacement has its own folder with a `.gitignore`, the kept `*.former` files and
`expected.json`, the SHA-256 of the former and new text of each file.

`recovery-generated/` is not an artifact either. Added in 0.3.3, it has the same
layout for pages and receipts, and keeps each page at its path below the output
folder, such as `tree/src/INDEX.md.former`. Since 0.3.4 PDD never removes these
folders. Consumers that copy `.pdd/` must leave both folders out.

Since 0.3.4 `generated_at` in `manifest.json` keeps its former value when nothing else
in the manifest changes, so a run without a change writes no file.

## Repository navigation

`pdd init` and `pdd map` produce `docs/pdd/tree/INDEX.md` and short branch
maps under `docs/pdd/tree/`. The maps point to the source directory, the
direct child branches and a preview of local files. They are navigation
data, never agent instructions. Root `.pdd/manifest.json` includes the
optional `tree_sha256` map of generated paths to content hashes.
`pdd check` compares those pages and the source inventory with the project
on disk. Regeneration refuses to replace a manually changed branch page and
removes obsolete branch pages only when their bytes match the previous receipt.
For project maps, matching page hashes also identify unchanged output after a
checkout moves. `docs_root` records where the last generation ran.
The existing `generate` workflow retains its configured output and adjacent
artifact directory. Its manifest now includes `generated_sha256`, the hashes of all
pages, as project maps already did. `generate`, `convert` and `update` refuse to
replace any page that does not match, including `INDEX.md`, `sources.md` and
`architecture.md`. For a manifest without these hashes, a page is recognised when
the stored `inventory.json` produces exactly the same text.

## Decision records

[The decision journal](decision-journal.md) lives in `docs/decisions`, outside
`.pdd/`. Its records are versioned sources, while `.pdd/` remains generated.
`index.sqlite` stores pages from subdirectories with their relative path, such as
`tree/src/INDEX.md`. Paths of top-level pages are unchanged.
