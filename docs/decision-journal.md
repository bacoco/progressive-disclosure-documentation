# Decision journal

The journal records what was decided, by whom, from which options and on which
evidence. Its files are versioned with the project and are not read by the
product.

## Operations

`pdd decision OPERATION ARGUMENTS --repo ROOT` and the `decision_OPERATION` tools
of `pdd-mcp` accept the same JSON object and call the same function. The exact
schemas are in [decisions.json](../src/pdd/resources/decisions.json) and in the
MCP tool list.

| Operation | Effect |
|---|---|
| `record` | Creates version 1 |
| `revise` | Adds a version with the supplied changes and a reason |
| `link` | Adds a source, test, issue, pull request, commit or decision as a new version |
| `get` | Returns every version and the current freshness |
| `list` | Returns the state and freshness of all decisions |
| `search` | Returns decisions whose history contains every word |

A proposal is a record with the state `proposed`. An accepted decision has exactly
one chosen option and a reason for each option. When there was only one option,
`sole_constraint` explains why. The title identifies an option, so two titles that
differ only by case, spaces or character width are refused with `ambiguous_options`.

A refusal returns `{"error": {"code", "message", "details"}}`. The command exits
with 1 and the MCP result has `isError`. Refused values are not repeated.

The complete resulting version is checked before it is written, including totals
such as 200 links or 100 sources. The same checks run at each read, so a file edited
by hand into an accepted decision without a choice is reported as
`invalid_history`. Nothing that can refuse the call runs after the version is
published.

When `revise` changes the chosen option, supply new `evidence` and
`after_observed`. Otherwise the earlier evidence is listed in `stale_evidence` and
the earlier observation is left out of the new version. It stays in the previous
one. A stored decision with ambiguous titles stays readable and is `à réexaminer`.
Revise its options and supply the evidence again.

## Files and concurrent changes

Version N of a decision is `docs/decisions/<id>/<N>.json`, with N on four digits.
A version is created once and never rewritten. `revise` and `link` require the
version that was read. If another writer created the next version first, the call
fails with `version_conflict` and nothing is written. Two Git branches that add the
same version produce a merge conflict.

A version number is never used twice. In Git, PDD compares the files with the index
and `HEAD` at each read. If a version known to Git is missing from the files, the
decision is reported as `missing_revision` with the missing numbers, and no change
is accepted until the file is restored. A write also searches the history of `HEAD`,
so a number removed by an earlier commit is refused too. A version that was never
added to Git leaves no trace, and its number can be used again.

Two decisions must not replace each other. A write that sets `supersedes` locks the
journal folder while it checks the other decisions and publishes. The system
releases the lock when the process ends, and no lock file remains. Where Python has
no `fcntl`, such as Windows, that write is refused with `lock_unavailable`. All
other operations work without the lock. Two branches or copies can still each
record one half of a circular replacement. After a merge, both decisions are
`à réexaminer` until one is revised.

If a process is killed while writing, a hidden `.tmp` file may remain. It is never
read as a version and can be removed.

## Freshness

Freshness is computed at each read and is not stored in the files.

| Value | Meaning |
|---|---|
| `valide` | The recorded sources and tests have not changed since they were examined |
| `remplacée` | An accepted decision supersedes this one |
| `à réexaminer` | A source or test changed or disappeared, evidence was obtained on other content or for another choice, or decisions replace each other, or two options have the same title |
| `inconnue` | No source or test was recorded, the history cannot be read or lacks a version known to Git, or another unreadable history might replace this decision |

An unreadable history could replace any decision, so none is `valide` until it is
repaired. `unreadable` names it in `get` and `search`, and `list` gives its error.

`valide` concerns the recorded files and choice only. It does not prove that the
decision is right or that its evidence was true, and evidence marked `failed` does
not change it. Changing a title does not refresh the
fingerprints. Supply `sources`, `tests` or `evidence` again after examining them.

## Boundaries

- `--repo` must be the root of the project. In Git, it must be the root of the
  worktree. The MCP server serves the single root given at startup.
- Paths are relative and cannot cross links or leave the project. Decisions,
  generated maps, `.git` and secret files cannot be sources. This also prevents a
  record from depending on its own fingerprint.
- Files ignored by Git are refused because other checkouts would not have them.
- A reference to the environment, such as `os.environ['NAME']`, `process.env.NAME` or
  `${NAME}`, is accepted when it is the whole value. Anything beside it, such as a
  fallback value, blocks the write.
- Values that look like secrets block the write. If one is already in a file, the
  output masks it, but the file and Git history still contain it. Detection uses
  [patterns](../src/pdd/resources/secret-patterns.json) and can miss a secret.
- The author is declared by the caller, not authenticated. Link targets other than
  sources, tests and decisions are not verified.
- `base_commit` is the commit checked out when the version was written. Fingerprints
  come from the files on disk, which can contain changes that are not in it.
- Git, not PDD, shows that an old version was edited or that a commit deleted one. A
  shallow clone does not know versions removed before its first commit.
- Fingerprints cover exact bytes. A clone that converts line endings shows its
  decisions as `à réexaminer`. Use `.gitattributes` to keep the same bytes.
- Evidence recorded by the first candidate of this journal has another fingerprint
  format. Its decisions are `à réexaminer` until the evidence is supplied again.

## Without the server

Use the command, or read the files directly. A file read directly has no freshness
value, so treat it as `inconnue` until `pdd decision get` has compared its sources.
