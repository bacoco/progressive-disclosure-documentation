# One verifiable project rule

Issue [#7](https://github.com/bacoco/progressive-disclosure-documentation/issues/7),
base commit `4f3af2a8`. Written on 2026-12-22 during the bootstrap phase, before
the decision journal existed. No write-tracking receipt is claimed for this work.
The journal in this folder now holds each of these decisions with its options, and
`pdd decision search` finds them. This page keeps the longer explanations.

The first candidate, `ae844dd`, was refused by two independent reviews. The
sections marked "revised" record what they found and what changed.

## Before and after

Before, `pdd init` looked for the title `## Progressive disclosure (PDD)` or
`## Socle PDD` and added nothing when it found one. It did not read the text under
the title. `pdd check` compared the project map with its sources and said nothing
about the rule. It still does: an obsolete rule can coexist with a current map.

After, the package holds one UTF-8 file, `src/pdd/resources/rule.md`. `pdd rule`
prints its bytes, `--sha256` identifies them, `--repo` compares a project with them
and `--file` compares one instruction file. A title alone no longer counts.

## Decisions

### Source of the text

The French text is the supplied rule. Only its form changed: quotation markers were
removed and the bold first line became a level-two heading, because the text is
installed as a section of `AGENTS.md`. A translation was rejected, since two
language versions would give two digests and two possible readings.

### Digest over exact bytes

The digest covers the file as stored, including its single final line feed, so
`pdd rule | shasum -a 256` gives the same value as `pdd rule --sha256`. Hashing a
normalised text was rejected because every consumer would need the same
normalisation. `.gitattributes` disables line-ending conversion for this file. An
installed copy converted to CRLF or without its final line feed is obsolete, and
installation refuses it like any other edited copy. Repairing these two forms
automatically was rejected: the bytes do not show whether a tool or a person made
the change.

### Recognising the installed rule

The installed section is compared byte for byte, one file at a time. Joining files
before comparing them was rejected because the separator can supply a missing final
line feed. HTML markers around the section were rejected: they can stay in place
while the content drifts. A version number in the text was rejected for the same
reason.

A copy is found by its heading. The Markdown reader supplies the headings, so
indentation, level, closing `#` marks, underlining, lists and quotations do not
matter. Emphasis and letter case are ignored. A whole line in bold and a one-line
HTML heading are also accepted, because the supplied text had a bold title. An
anchor such as `{#rule}` after the title is ignored. Such a copy is never exact, so
it is reported as obsolete. A sentence or list entry that only mentions the title,
in bold or not, is not a copy, even above a `---` line. Punctuation and any words
after the title do not hide it.

A copy is also found by its body, whatever its title. If at least half of the
sentences of the rule are active outside the exact copies, the file holds an altered
copy. Letter case, line breaks and punctuation are ignored. Absence and drift are
thus different answers: PDD adds the rule only where it is absent. `2ba3376` used
the title alone, so a title ending with ` :` above the exact text counted as absence
and a second text was added. Half was chosen so that quoting a sentence or a
paragraph stays possible. Listing each new title variant was rejected because the
list could never be complete.

This took three attempts. `60c9827` looked for the title at the start of a line
and accepted an older text under `  ## title`. `8643cab` used a wider expression
that missed bold titles and took a list entry followed by `---` for a heading.
Another expression was rejected: only a block reader knows which `---` underlines
a heading. `760d503` then refused a correct project whose summary had the title in a
bold list entry, and missed titles with an anchor. Bold text in a list is no longer
read as a title. An older copy written entirely as a bold list entry is therefore
missed. Refusing every project with such a summary was the worse error.

### Byte order mark and encoding

A UTF-8 byte order mark at the start of a file is skipped before titles, blocks and
imports are read. A carriage return alone ends a line, as in CommonMark. The reader
treats it as a line feed without moving any offset, so titles, blocks, imports and
copies share one definition of a line. `2ba3376` knew only the line feed and
accepted two exact copies separated by a carriage return. `8643cab` missed the rule after such a mark, and installation
added a second copy. The mark is never removed, and the bytes of the rule are still
compared exactly. PDD adds nothing to a file that is not UTF-8, because the result
would mix two encodings. Converting the file was rejected, since it belongs to its
author.

### Active text (revised)

The first candidate recognised only code between backticks. An import or the whole
rule inside a `~~~` block or an HTML comment was accepted although Claude Code
documents that it skips code and removes block comments.

One reader, `pdd.markdown_code`, now decides which text is active. The rule check,
the installation, `init` and `--file` all use it. It follows the CommonMark block
rules for lists, quotations, fences, indented code and comments. Three other
solutions were considered:

- A few regular expressions. A comparison with an independent parser on random
  documents found imports wrongly accepted in about 2% of them, mainly around lists
  and quotations. Some repeated backticks also took 28 seconds.
- A Markdown dependency. The package has none and must run directly from its wheel.
- Treating everything after an unusual block as inactive. Ordinary files with code
  in lists would have been refused.

Unclosed inline comments are treated as inactive up to the end of the paragraph.
This is stricter than CommonMark and cannot turn a missing rule into a valid one.

### Imports (revised)

Imports follow the documentation of Claude Code consulted on 2026-12-22: paths are
relative to the importing file, end at the first space unless it is escaped, may
start with `~`, and are followed for four hops. Each file is read once, nearest hop
first. `Lire @AGENTS.md.` names a file ending with a dot, so it is not accepted as
an import of `AGENTS.md`. The documentation does not cover that sentence. Treating
it as missing leads to an added import, while treating it as present could hide a
rule that is not loaded.

For a project, Claude Code files are `CLAUDE.md`, `.claude/CLAUDE.md` and
`CLAUDE.local.md`. Recent versions can read `AGENTS.md` without `CLAUDE.md`, but
this depends on the version and settings, so the project check still asks for the
link. A rule reached only through a file outside the project is not proven, because
such imports need an approval that PDD cannot see. Every file of the chain counts,
not only the last one. `760d503` read all imports and then kept the files inside the
project, so `CLAUDE.md` → outside file → `AGENTS.md` was accepted although nothing
was loaded without the outside file. The project check now makes a second reading
that never enters an outside file, and requires the rule there too. In that case
`init` and `--install` add a direct `@AGENTS.md`. Refusing was rejected because each
file is loaded once, so the added link creates no second copy.

### Reader for one file (revised)

`pdd rule --file PATH` checks one file, and `--imports` also follows its imports.
Profiles outside a project need this entry. A second import reader in a consumer
was rejected because the two had already given opposite results on the same file.

### One copy per reader and order of statuses (revised)

`AGENTS.md` readers and Claude Code are assessed separately. Each must receive
exactly one exact copy. A copy in both files is therefore valid when neither
imports the other. The first matching status is reported:

1. `regle_obsolete`, because an edited or older copy contradicts the current one.
   An import must not hide it.
2. `regle_dupliquee`, because two copies can drift apart later.
3. `regle_absente` in `AGENTS.md`.
4. `regle_non_reliee`, when only Claude Code lacks the rule.
5. `regle_a_jour`.

### Installation decided before writing (revised)

The first candidate corrected each file separately. It could add an import beside
an edited copy and then report success. Installation now computes the content of
both files, evaluates the complete result and writes only if it would be
`regle_a_jour`. Otherwise it refuses and leaves both files unchanged. Removing
duplicates automatically was rejected because PDD cannot know which copy a person
wants to keep.

### Replacing an older rule

`rule.json` lists the size and digest of earlier published rules. Installation
replaces a section only when its bytes match one of them. Any other section with
the same title is treated as edited by a person. Replacing everything up to the
next heading was rejected because it can delete personal notes. Version 1.0.0 has
no predecessor, so this path is tested only with a fictional earlier version.

When the text changes, add the previous size and digest to `rule.json`, raise
`version` and update the digest in the test. If the title changes too, the lookup
must also learn the former title.

### Explicit migration (revised)

`pdd init` adds the rule to a project that has no PDD section. When an older
navigation section exists, `init` leaves that file unchanged and reports
`regle_obsolete`. `pdd rule --repo . --install` performs the migration. Migrating
from `init` was rejected because existing scripts call it on projects whose
instructions belong to someone else.

`init` applies the same test as the installation. It computes both files and writes
only if the complete result is `regle_a_jour`. The one exception is a project with
an older PDD section, where it may add the missing link in `CLAUDE.md`, as before.
Otherwise it writes no instruction, still creates the map and reports the current
status. `8643cab` checked conflicts before its additions, not after them. It could
create a duplicate when `CLAUDE.md` already had its own copy, or add a section that
an unclosed block hid. Writing only the valid half was rejected because the project
would then look adopted to one reader and not to the other.

The complete result must also show the navigation section. `760d503` checked only
the rule. When `AGENTS.md` had the exact rule followed by an unclosed `~~~` or
`<!--`, the added section was hidden, the status stayed `regle_a_jour` and each run
added another section. Such a project now receives no instruction, and `--plan`
lists none. Closing the block automatically was rejected because PDD cannot know
where the author wanted it to end. The status describes the rule only, so it can be
`regle_a_jour` while the navigation section is missing.

### Writing without destroying other work

Two guarantees apply, because the files do not have the same author.

- **Instructions belong to people.** PDD never removes a file that held them. A
  program can keep a former file open for any length of time, so the former file is
  kept as long as the project owner wants.
- **Maps and receipts belong to PDD, but people can still write to them.** An edit made
  at any moment up to the exchange is kept and the command stops. Since 0.3.3 the former
  version is kept under `.pdd/recovery-generated/` like an instruction file. Since 0.3.4
  PDD never removes it, and a run that would change nothing but the date of the
  manifest writes nothing. Files written by `inventory`, `review` and `index` are not
  kept.

`safe_write.py` applies them to every file that PDD replaces or removes:

1. The complete new text is written to a temporary file. For instructions, it is in a
   new folder under `.pdd/recovery/`. For other files, it is beside the target. The
   name is random and an existing file is never reused or removed.
2. The target is compared with the content that was read.
3. The two names are exchanged in one system call. The former file, whatever it
   holds at that instant, is now under the temporary name.
4. The former file is compared again. If any file of the group differs, every
   exchange is undone and the command reports the name.
5. A former instruction file is therefore already in the recovery folder, without
   having been copied. A program that still has it open writes into that same file.
   The map does not scan this folder.
6. The folder also holds the digests of the former and new text. `init`,
   `rule --install` and `rule --repo` compare the kept files with them and list those
   that were written to, during this command or since.

The result lists the kept files in `recovery`. There is one for each replaced
instruction file, so a repeated command adds none, and creating a file adds none.
When a write is undone, the new text that was briefly visible is kept too, because a
program may have opened it. PDD never empties this folder. A symbolic link in place
of the folder is refused.

Exit code 2 now means that PDD did not change the instructions. Up to `3234689`, a late
write or a failed map also returned 2 after the replacement, without a result. The
next run returned 0 and an empty `recovery`, so the warning disappeared. The command
now returns the complete result and 3, and repeats the warning until a person moves
or removes the kept file. Undoing the replacement was rejected: a program can write
after the command has ended, so a lasting warning is needed in any case.

The folder is created with its own `.gitignore` before anything is replaced. `3234689`
used one shared `.pdd/recovery/.gitignore`. When the project already had one that did
not cover everything, or when `.pdd` was a file and the former version stayed beside
the new one, `git add -A` staged private instructions. A deeper ignore file has
priority over those of the project, so PDD has no need to edit them. If the folder
cannot be created, nothing is replaced. The kept name ends with `.former`, so that no
tool takes it for an active `AGENTS.md` or `CLAUDE.md`.

`e3c4050` waited 20 ms and then removed the former file. A program that wrote later
into a file it had opened earlier lost its text while the command reported success.
A longer delay was rejected, because it only moves the limit. Keeping every former
map was rejected too: the folder would grow at each run with text that PDD can
generate again.

Review B of `68f7042` showed that this left a late write to a page lost. A program
opened `docs/pdd/INDEX.md` to append, a README changed the map, `map` ran, and the
program wrote through the descriptor it held. The command returned 0 and the text
was gone once the file was closed. 0.3.3 keeps former pages and receipts in
`.pdd/recovery-generated/`, and the next run that writes pages removes the folders
of earlier runs whose files all match their recorded digest. The folder therefore
holds the pages of the last run and the ones that need a person. A program that keeps
a page open across two runs and writes after the second one still loses its text.
Writing pages in place was rejected for the reason given above. Keeping them forever
was rejected because the folder would grow at each run.

Review B of `a287b79c` showed that this removal still lost text. A program held
`docs/pdd/INDEX.md` open across a `map` that changed it and two more runs without a
change. Each of these runs wrote a new `generated_at`, so it replaced the manifest
and removed the folder of the page held open. The late note was lost and the
commands returned 0. The same review dated every page 2 January with a manifest
written at 00:00:20 that day, and set `INDEX.md` alone to 1 January. Both dates were
accepted for each page separately, so the page was replaced with 0.
0.3.4 never removes former pages. It keeps the former `generated_at` when nothing
else in the manifest changes, so a run without a change writes nothing and the
folder does not grow. Only the date of `generated_at` is accepted. Removing a folder
after a delay was rejected, because a program can hold a file for any length of
time. Keeping the removal with the stable manifest was rejected, because a run with
a real change still removed the folder of a page held open. Choosing one date for
the whole batch was rejected, because the pages of one run share the date of their
manifest and a second date has no evidence. A page without a recorded hash written
just before midnight, whose manifest was written after midnight, is refused with 2
and must be moved once.

`2ba3376` compared both instruction files first and replaced them afterwards. An
edit of the second file between the two operations was lost and the command
reported success. It also protected instructions only: a file that shared content
with `.pdd/inventory.json` through a hard link was overwritten.

Other solutions were rejected:

- Comparing again just before `os.replace`. An edit can still arrive in between, and
  the replaced file is gone.
- A lock file. Editors do not read it.
- Appending in place. It changes every hard-linked name and cannot be undone.
- Moving the old file aside first on every system. Readers would find no
  instructions for a moment, and a killed process would leave none. It is used only
  where macOS `renamex_np` or Linux `renameat2` is unavailable.

Hard links are not refused: the project file is replaced and the other names keep
the old content, so nothing is lost. The names no longer share later edits. PDD does
not write through a symbolic link, including for `--out`, except under `/dev`.
Read-only files are refused. `init` reports refusals as one line and exit code 2.
`--install` accepts a `CLAUDE.md` linked to `AGENTS.md`, because it then edits only
`AGENTS.md`.

### Repository documentation outside the package (revised)

`readme` in `pyproject.toml` copied the whole README into the package metadata. Its
only consumers are package indexes and tools that display package metadata. This
project documents installation from its repository, and no code reads that field.
The README remains on GitHub and in the source archive. The wheel keeps a one-line
summary. Rule, help, project check and audit do not depend on this metadata. If
the package is published on an index, prepare that page as a separate publication.

### Package version (revised)

`pip` does not replace an installed package that has the same version. With 0.1.0,
installing the first candidate changed nothing, so `pdd rule` stayed absent. Every
candidate whose code differs from one already shared now has its own version. This
one was 0.2.4, because 0.2.0 to 0.2.3 name earlier candidates. The decision journal,
which is built on it, uses 0.3.1, and the corrections after it use 0.3.2, then 0.3.3
after review B of `68f7042` and 0.3.4 after review B of `a287b79c`. The package version and the rule version are independent: the rule
stays 1.0.0 while its bytes do not change. This is not a release.

### Text outside the source

The navigation section moved from `foundation.py` to `navigation.md` with the same
bytes. Help and error texts of the new command are in `messages.json`. Texts of
the older commands stay where they were, for a separate migration.

### Rule in this repository (revised)

This repository now carries the rule in its own `AGENTS.md`, installed with the
command. That tells contributors what to follow. It does not make older files
compliant.

### Comments in the code

The Python files contain no comment and no docstring. The reasons they gave are kept
here:

- The inventory asks Git for tracked files as well as unignored ones, because a
  tracked file can match an ignore rule added later.
- The project receipt has its own location and stores byte hashes by relative path,
  so its hashes stay usable when the checkout moves.
- Generated pages use Open Knowledge Format front matter, a Markdown and YAML
  convention that other tools can read. It is written as plain text to avoid a
  dependency.

## Limits

- The check does not detect a sentence that contradicts the rule, even in the same
  file, nor an older version of the text when both its title and most of its sentences
  differ. It does not prove
  that a session loaded the rule.
- `CLAUDE.md` files above the project, user settings that exclude files, and
  `.claude/rules` are not read.
- This repository is not declared compliant with the rule it publishes. Texts of
  older commands are still in the code.
- Each file is exchanged atomically, but not the group. If the process is killed, some
  files can be new and the former ones can remain in hidden `.tmp` files. A second
  run completes the work and leaves those files.
- `.pdd/recovery-generated/` grows with each run that changes a page or receipt, and
  PDD never empties it. A person removes the folders that `to_recover` does not list.
  Files written by `inventory`, `review` and `index` are not kept, so a program that
  holds one open across a run writes to a removed file.
- `update` and `convert` with `--docs` and `--out` on the same folder of the
  repository read their own pages as sources. Each run then adds tree pages and
  writes, so it keeps a new folder. This was observed with 0.3.1, 0.3.3 and `main` at
  `4f3af2a8`. It is not corrected here.
- A page without a recorded hash written just before midnight, whose manifest was
  written after midnight, is refused with 2 and must be moved once.
- A write to a former file after the end of the command is announced by the next
  command, not at once. Files kept by 0.2.4 and 0.3.1 have no digest. Since 0.3.3 they
  are announced until a person moves them, whether or not anything was written to them,
  and their former ignore file is not changed.
- `git add --force` and other version control systems can still include kept files.
- The digest has not been verified on a second host by this work. GitHub Actions
  was disabled on this repository on 2026-12-22.

## Evidence

`tests/test_rule_contract.py` covers bytes, digest, new project, upgrade, repeated
runs, drift, links and invalid paths. `tests/test_instructions.py` covers active
text, imports, conflicts, refusals without writes and temporary files.
`tests/test_init_integrity.py` covers repeated `init`, hidden navigation, shared
files and chains that leave the project. `tests/test_rule_copies.py` covers
separators and altered copies, and `tests/test_safe_write.py` covers edits at each
step, with and without the system exchange. `tests/test_recovery.py` covers writes to files
opened earlier. Results for
the exact commit and for installed packages are in the pull request.
