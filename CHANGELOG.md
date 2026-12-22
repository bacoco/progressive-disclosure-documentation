# Changelog

## Unreleased

- Added `pdd decision` and the optional `pdd-mcp` stdio server to record, revise, link and
  query project decisions through the same JSON contract. Versions 0.2.x have the
  project rule without the journal.
- The journal refuses a secret beside an environment reference, two options with the
  same title, and a version number that Git already knows.
- `pdd index` now includes pages in subdirectories. It previously skipped the branch maps
  listed in the manifest.
- Added `pdd rule` to print, identify, verify and install one project rule. A project
  whose PDD title hides an older text is now reported as `regle_obsolete`. `--file` checks one
  instruction file, with or without its active imports.
- `pdd init` adds this rule to projects without a PDD section and reports its status in
  a new `rule` field. Existing PDD sections are left unchanged, and no instruction is
  written when the complete result would not be current or would be hidden by an
  unclosed block.
- PDD replaces files without destroying an edit made meanwhile, and no longer writes
  through hard or symbolic links. This covers instructions, maps, receipts and the index.
  The former version of a replaced instruction file is kept in `.pdd/recovery/`, in a
  folder that Git ignores whatever the project ignores.
- `pdd init` and `pdd rule --install` exit with 3 when the instructions are in place but
  something needs attention, and list in `to_recover` the kept files that another
  program wrote to. Exit code 2 now means that the instructions were not changed.
- `pdd generate`, `convert` and `update` no longer replace pages written or edited by a
  person. They write nothing, name the page and exit with 2. A page without a recorded
  hash must match the former inventory and the date of the former manifest, so a page
  whose only change is its `timestamp` line is no longer replaced. Only the date of
  `generated_at` is accepted.
- Replaced pages and receipts are kept in `.pdd/recovery-generated/` until a person
  moves them. A late write to them is listed in `to_recover`, and `map`, `generate`,
  `convert` and `update` then exit with 3. A run that would change only `generated_at`
  writes nothing.
- `to_recover` also lists copies left by 0.2.4 and 0.3.1 in `.pdd/recovery/`, and `.former`
  files that `expected.json` does not list or cannot prove.
- `pdd map` prints one line and exits with 2 when it refuses, instead of a Python trace.
- An altered copy of the rule is found by its text, and a carriage return ends a line.
- `pdd init` prints one line and exits with 2 when it refuses, instead of a Python trace.
- The package version is 0.3.4, and the wheel no longer embeds the repository README.
- Generated documentation now carries Open Knowledge Format (OKF) YAML frontmatter
  (`type`, `title`, `description`, `resource`, `tags`, `timestamp`) and cross-links between pages.
  `generate_docs` accepts an optional `generated_at` date for deterministic output. No new
  dependencies (frontmatter is emitted as plain text).

## 0.1.0

- Initial PDD repository scaffold.
- Added inventory, generation, review, and index commands.
- Added artifact contract for `.pdd/` consumers.
