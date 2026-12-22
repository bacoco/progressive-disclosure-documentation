# PDD - Progressive Disclosure Documentation

PDD is a documentation engine for creating, converting, updating, reviewing,
indexing, and serving progressive documentation artifacts.

PDD is not a chatbot. A chatbot can consume PDD artifacts, but the engine must
work on its own.

## Related Repositories

- [PDG - Progressive Disclosure Guard](https://github.com/bacoco/progressive-disclosure-guard):
  guardrails for agents and workflows that decide when PDD artifacts are
  required.
- [PDD-IAR - Investigative Autoregressive Retrieval](https://github.com/bacoco/progressive-disclosure-iar):
  a consumer layer that investigates `.pdd/` artifacts and original source
  evidence.

PDD has no runtime dependency on PDG or PDD-IAR. PDG and PDD-IAR depend on the
PDD artifact contract when they need durable documentation evidence.

## Relationship To PDG

PDG is the agent guardrail. PDD is the documentation engine.

Use PDG to decide when durable documentation work must go through PDD. Use PDD
to produce the actual source inventory, documentation, review receipts, stale
removals, human override records, and searchable index.

## Relationship To PDD-IAR And Chatbots

PDD-IAR and PDD chatbots should consume `.pdd/` artifacts instead of rebuilding
their own documentation pipeline:

```text
PDG frames the work -> PDD produces artifacts -> PDD-IAR or PDD Chat consumes artifacts
```

## Quickstart

```bash
python -m pip install -e ".[test]"
python -m pytest
pdd inventory --repo . --out .pdd/inventory.json
pdd generate --inventory .pdd/inventory.json --out docs/pdd
pdd review --docs docs/pdd --inventory .pdd/inventory.json --out .pdd/review
pdd index --docs docs/pdd --out .pdd/index.sqlite
```

To install a published commit for other projects, with update and rollback, see
[the installation guide](docs/installation.md).

## Lifecycle

Run `pdd audit --repo .` to see the map status, branch entry points, local rules,
and direct child branches without changing the checkout. Use
`pdd audit --repo . --branch src` to look one level deeper. Counts in `map`
summarise the detailed differences reported by `pdd check`. Review the actual
rules and entry points before deciding whether a branch needs its own guide.

For a new project, `pdd init --repo . --plan` previews the initial rules and
map without writes. `pdd init --repo .` adds the navigation section and the
project rule to `AGENTS.md`, links them from `CLAUDE.md` and creates the map. Existing rule text is preserved.
For an existing project whose rules should remain unchanged, use
`pdd map --repo .`. Both commands put the entry point at
`docs/pdd/tree/INDEX.md` and provenance in the root `.pdd/`.
`pdd check --repo .` reports changed sources or missing or edited maps without
writing. Correct human rules at the source, then regenerate the map.

Generate the map in each checkout so that it reflects that checkout's sources.
If you move an existing map, include its `.pdd/manifest.json`. PDD can refresh
copied pages whose contents still match that manifest. In Git checkouts, PDD
scans tracked files and untracked files allowed by Git's ignore rules.

Open only the relevant branch, or go straight to a known path. The original
code, local rules, tests and documentation remain authoritative. There is no
required filesystem layout, private Home Repo, chatbot or Graphify installation.

- `inventory`: scan a repository and classify source files.
- `generate`: create PDD documentation from an inventory (Markdown in the Open Knowledge Format —
  YAML frontmatter + cross-links).
- `convert`: convert existing docs into PDD-shaped documentation.
- `update`: regenerate only the PDD surfaces from current evidence.

  These three commands, `init` and `map` replace a page only if PDD can prove that it
  generated it and that nobody edited it. Otherwise they write nothing, name the page and
  exit with 2. A page from a version that recorded no page hashes is recognised only if the
  former inventory and the date of the former manifest produce it byte for byte.
- `review`: produce coverage, grounding, and regression receipts.
- `index`: build a local SQLite FTS index for consumers such as chat apps. It includes Markdown
  pages in subdirectories, identified by their path relative to `--docs`.

## Project Rule

PDD publishes one rule for agents that separates code, settings, operational
resources and recorded decisions. The package contains the only source.

```bash
pdd rule
pdd rule --sha256
pdd rule --json
pdd rule --repo .
pdd rule --repo . --install
```

The first command prints the exact UTF-8 bytes and the second their SHA-256 in
lowercase hexadecimal. `--repo` reports a status as JSON without writing:

| Status | Meaning | Exit code |
|---|---|---|
| `regle_a_jour` | `AGENTS.md` readers and Claude Code each receive one exact copy | 0 |
| `regle_obsolete` | A PDD title is present without the exact rule, or a copy differs | 1 |
| `regle_dupliquee` | A reader receives several exact copies | 1 |
| `regle_absente` | `AGENTS.md` has no PDD section | 1 |
| `regle_non_reliee` | The rule is present, but the project does not load it for Claude Code | 1 |

Exit code 2 means the command could not run or refused to write: PDD did not change
the instructions or the pages. Exit code 3 is described below. `--install` adds
the rule after existing instructions or replaces an unchanged earlier version. It
writes only if the complete result would be `regle_a_jour`, and never overwrites a
section edited by hand. `pdd init` leaves existing PDD sections alone and reports
the status in its `rule` field. It writes no instruction when the result would
conflict or when an unclosed code block or comment would hide the added text. A
copy is recognised by its title or by its text. PDD keeps an edit made by another
program while it writes, and then exits with 2 so that you can run it again.

The former version of each replaced instruction file stays in its own folder under
`.pdd/recovery/`, and `recovery` lists it in the result. Each folder has its own
`.gitignore`, so `git add -A` skips it whatever the project ignores. If PDD cannot
create this folder, it replaces nothing. A program that had the file open writes to
the kept file. PDD never deletes these files. Remove them when you no longer need them.

Pages and receipts replaced by `init`, `map`, `generate`, `convert` and `update` are
kept the same way under `.pdd/recovery-generated/`, with their path below the output
folder. PDD never removes these folders either. A run whose pages and receipts would
differ only by the date of the manifest writes nothing, so running again without a
change adds no folder.

Exit code 3 from `init`, `rule --install`, `map`, `generate`, `convert` or `update`
means that the files are in place and something still needs you. `to_recover` lists
kept files that hold text written after the replacement, and copies that have no
record proving the opposite: copies named `NAME.<32 hexadecimal digits>` left directly
in `.pdd/recovery/` by 0.2.4 and 0.3.1, and `.former` files that their folder's
`expected.json` does not list. Compare them with the current files, then move or
remove them. Until then, each run reports them and exits with 3, and
`pdd rule --repo` lists them without changing its own exit code. `error` says why
`init` or `rule --install` could not finish after replacing the instructions. In that
case the result has no `rule` or `to_recover`, and the next run reports them.

To check one instruction file, such as a user profile, run:

```bash
pdd rule --file AGENTS.md
pdd rule --file CLAUDE.md --imports
```

`--imports` follows active `@path` imports as documented by Claude Code. Text in
code or HTML comments is ignored in both forms. The JSON result has the same
statuses, except `regle_non_reliee`, and `files` lists each file read with its
number of `exact` and `stale` copies. Python consumers can call
`pdd.rule_contract.check_instructions(path, imports=True)` for this result or
`pdd.instructions.read_instructions([path], imports=True)` for the bytes read.

## Decision Journal

`pdd decision` keeps human and AI decisions in versioned files under
`docs/decisions`. It takes one JSON object and returns one JSON object:

```bash
pdd decision record - --repo . < decision.json
pdd decision get '{"id": "retry-limit"}' --repo .
pdd decision search '{"query": "retry"}' --repo .
pdd decision list --repo .
```

`pdd-mcp --repo .` offers the same operations over stdio to MCP clients. It is a
separate process and optional: the command and the files work without it. See
[the journal contract](docs/decision-journal.md).

## Artifacts

PDD writes machine-readable artifacts under `.pdd/`:

```text
.pdd/
  recovery/
  recovery-generated/
  inventory.json
  source-map.json
  manifest.json
  disclosure.json
  overrides.jsonl
  stale-removals.jsonl
  review/
    coverage.json
    grounding.json
    regression.json
  index.sqlite
```

Generated documentation is a disclosure surface, not the source of truth. Consumers
that answer questions must verify generated claims against `inventory.json`,
`source-map.json`, review receipts, overrides, stale removals, and the original
sources.

## Non-Goals

- No required chatbot.
- No project-specific branding.
- No project-specific question banks in core.
- No silent overwrite of human overrides.
