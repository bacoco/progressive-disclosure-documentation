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
`sole_constraint` explains why.

A refusal returns `{"error": {"code", "message", "details"}}`. The command exits
with 1 and the MCP result has `isError`. Refused values are not repeated.

## Files and concurrent changes

Version N of a decision is `docs/decisions/<id>/<N>.json`, with N on four digits.
A version is created once and never rewritten. `revise` and `link` require the
version that was read. If another writer created the next version first, the call
fails with `version_conflict` and nothing is written. Two Git branches that add the
same version produce a merge conflict.

If a process is killed while writing, a hidden `.tmp` file may remain. It is never
read as a version and can be removed.

## Freshness

Freshness is computed at each read and is not stored in the files.

| Value | Meaning |
|---|---|
| `valide` | The recorded sources and tests have not changed since they were examined |
| `remplacée` | An accepted decision supersedes this one |
| `à réexaminer` | A source or test changed or disappeared, or evidence was obtained on other content |
| `inconnue` | No source or test was recorded, or the history cannot be read |

`valide` concerns the recorded files only. It does not prove that the decision is
right or that its evidence was true. Changing a title does not refresh the
fingerprints. Supply `sources`, `tests` or `evidence` again after examining them.

## Boundaries

- `--repo` must be the root of the project. In Git, it must be the root of the
  worktree. The MCP server serves the single root given at startup.
- Paths are relative and cannot cross links or leave the project. Decisions,
  generated maps, `.git` and secret files cannot be sources. This also prevents a
  record from depending on its own fingerprint.
- Files ignored by Git are refused because other checkouts would not have them.
- Values that look like secrets block the write. If one is already in a file, the
  output masks it, but the file and Git history still contain it. Detection uses
  [patterns](../src/pdd/resources/secret-patterns.json) and can miss a secret.
- The author is declared by the caller, not authenticated.

## Without the server

Use the command, or read the files directly. A file read directly has no freshness
value, so treat it as `inconnue` until `pdd decision get` has compared its sources.
