# Changelog

## Unreleased

- Added `pdd decision` and the optional `pdd-mcp` stdio server to record, revise, link and
  query project decisions through the same JSON contract.
- `pdd index` now includes pages in subdirectories. It previously skipped the branch maps
  listed in the manifest.
- Added `pdd rule` to print, identify, verify and install one project rule. A project
  whose PDD title hides an older text is now reported as `regle_obsolete`.
- `pdd init` adds this rule to projects without a PDD section and reports its status in
  a new `rule` field. Existing PDD sections are left unchanged.
- Generated documentation now carries Open Knowledge Format (OKF) YAML frontmatter
  (`type`, `title`, `description`, `resource`, `tags`, `timestamp`) and cross-links between pages.
  `generate_docs` accepts an optional `generated_at` date for deterministic output. No new
  dependencies (frontmatter is emitted as plain text).

## 0.1.0

- Initial PDD repository scaffold.
- Added inventory, generation, review, and index commands.
- Added artifact contract for `.pdd/` consumers.
