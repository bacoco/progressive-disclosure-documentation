# One verifiable project rule

Issue [#7](https://github.com/bacoco/progressive-disclosure-documentation/issues/7).
Base commit `4f3af2a8`. Written on 2026-12-22 during the bootstrap phase, before
the decision journal existed. No write-tracking receipt is claimed for this work.

## Before and after

Before, `pdd init` looked for the title `## Progressive disclosure (PDD)` or
`## Socle PDD` and treated the project as up to date when it found one. The text
under the title was never read, so obsolete guidance passed. No command printed
or identified the rule.

After, the package holds one UTF-8 file, `src/pdd/resources/rule.md`. `pdd rule`
prints its bytes, `--sha256` identifies them and `--repo` compares a project with
them. A title alone no longer counts.

## Decisions

### Source of the text

The French text is the approved rule. Only its form changed: quotation markers
were removed and the bold first line became a level-two heading, because the text
is installed as a section of `AGENTS.md`. A translation was rejected, since two
language versions would give two digests and two possible readings.

### Digest over exact bytes

The digest covers the file as stored, including its single final line feed, so
`pdd rule | shasum -a 256` gives the same value as `pdd rule --sha256`. Hashing a
normalised text was rejected because every consumer would need the same
normalisation. `.gitattributes` disables line-ending conversion for this file. A
project whose `AGENTS.md` was converted to CRLF is reported as obsolete.

### Recognising the installed rule

The installed section is compared byte for byte. HTML markers around the section
were rejected: they can stay in place while the content drifts, which repeats the
original fault. A version number written in the text was rejected for the same
reason.

### Replacing an older rule

`rule.json` lists the size and digest of earlier published rules. Installation
replaces a section only when its bytes match one of them. Any other section with
the same title is treated as edited by a person: the command refuses and writes
nothing. Replacing everything up to the next heading was rejected because it can
delete personal notes. Version 1.0.0 has no predecessor, so this path is tested
with a fictional earlier version.

When the text changes, add the previous size and digest to `rule.json`, raise
`version` and update the digest in the test. If the title changes too, the lookup
must also learn the former title.

### Explicit migration

`pdd init` adds the rule to a project that has no PDD section. When an older
section exists, `init` leaves the file unchanged, as it did before, and reports
`regle_obsolete`. `pdd rule --repo . --install` performs the migration. Migrating
from `init` was rejected because existing scripts call it on projects whose
instructions belong to someone else. The older navigation section stays: it
explains the project map and does not contradict the rule.

### Claude Code

Claude Code reads `CLAUDE.md`. A correct `AGENTS.md` that `CLAUDE.md` does not
import is reported as `regle_non_reliee` instead of being accepted. Mentions of
`@AGENTS.md` inside code spans do not count as imports.

### Text outside the source

The navigation section moved from `foundation.py` to `navigation.md` with the same
bytes. Help and error texts of the new command are in `messages.json`. Texts of
the older commands stay where they were, for a separate migration.

## Limits

- The check covers the root `AGENTS.md` and `CLAUDE.md`. It does not detect a
  contradictory instruction elsewhere, nor prove that a session loaded the rule.
- The previous comments in untouched source files remain. This repository is not
  declared compliant with the rule it publishes.
- Installation replaces each file atomically, but not the two files together. A
  second run completes an interrupted one.

## Evidence

`tests/test_rule_contract.py` covers the bytes, the digest, a new project, an
upgrade, repeated runs, drift, edited sections, links and invalid paths. Results
for the exact commit, including installed packages and a second host, are in the
pull request.
