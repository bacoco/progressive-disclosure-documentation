# Installing a published PDD

[scripts/pdd_install.py](../scripts/pdd_install.py) installs PDD from a commit
published on GitHub, without a working copy, on macOS and Linux. It needs only
Python's standard library to run, `git`, and a Python 3.11 or later for PDD.
Each commit gets its own virtual environment under `--home`, and the link
`current` names the active one. It removes nothing.

`INSTALLER` is a commit that contains the script and `COMMIT` is the PDD to
install. They are separate: the script first appeared after
`c0315e82`. The script itself runs on Python 3.9 or later. `--python` names
the Python 3.11 or later used for PDD. On macOS, `python3` from Apple is 3.9, so name
another one such as `python3.13`. Without it, the result is `python_too_old`.

```sh
INSTALLER=890185379e6ef8f5881c04b6b543ee9939fa2976
COMMIT=c0315e82f8253e47af927d84b4ce79be60c8f5d2
curl -fsSLo pdd_install.py "https://raw.githubusercontent.com/bacoco/progressive-disclosure-documentation/$INSTALLER/scripts/pdd_install.py"
python3 pdd_install.py --commit "$COMMIT" --rule-sha256 5b8b5a7af37745dab26302f56baa6543b06fb2270fd0b5bf305d6fe44f3164d0 --python python3.13
```

| Option | Meaning | Default |
|---|---|---|
| `--commit` | Full commit to install | required |
| `--rule-sha256` | Expected output of `pdd rule --sha256` at that commit | required |
| `--home` | Folder of the environments | `~/.local/share/pdd-pilote` |
| `--bin` | Folder of the `pdd` command | `~/.local/bin` |
| `--python` | Python used to create the environment | the Python running the script |
| `--repository` | Git URL recorded as the origin | the GitHub repository |
| `--restore-command` | Give the command back to the PDD it replaced | |

Relative `--home` and `--bin` are made absolute first, without simplifying `..`,
so links work from any folder.

## What it does

1. If the folder for the commit exists, it checks it, and anything different is
   refused without change:
   - the origin and commit recorded by pip;
   - the SHA-256 of every installed file listed in `RECORD`;
   - every file of the `pdd` and `pdd_mcp` packages and `bin/pdd` must be in
     `RECORD`;
   - `bin/pdd` must be executable, and running `bin/pdd rule --sha256` must print
     the expected digest;
   - when the version has a decision journal, `bin/pdd decision record` then
     `get` must write and read back a decision in a temporary folder, which is then
     discarded. `journal` in the result is `verified`, or `absent` for a version
     without a journal.
   - These runs ignore the caller's `PYTHON*` variables and user site packages,
     so the rule and the journal come from the environment being checked.
2. Otherwise it creates the environment, installs
   `pdd @ git+<repository>@<commit>`, and runs the same checks.
3. It decides what to do with `<bin>/pdd` before installing, and checks again
   just before moving any link that the command has not changed meanwhile
   (`command_changed`). A refusal leaves `current` and the command as they were.
4. It points `current` at that folder. Installing an older commit again is the
   rollback. If the command link then cannot be written, `current` is put back.
5. It handles `<bin>/pdd` as follows:
   - when it is absent, the script creates it as a link to `current/bin/pdd`;
   - when it already points there, nothing changes;
   - when the link, opened as the system opens it without simplifying `..`,
     leads to the same file as a `pdd` launcher listed with the same SHA-256 in
     the `RECORD` of a PDD environment, such as a `uv tool` installation, the script
     writes that link's target once to `<home>/previous-pdd` and then points the
     link at `current`. The other environment is not changed and is never run for
     this check;
   - any other file or link is left alone, including a `pdd` that only sits next
     to a PDD environment.

`--restore-command` first checks that the recorded target, opened through the
exact path it will restore, still exists, is the launcher listed
by its PDD environment and answers `--help`; otherwise it keeps the current
command. It only moves the link: it uninstalls nothing, and on a machine where no
PDD command existed before there is nothing to restore.

Running the script again with the same commit changes nothing.

## Result

The script prints one JSON object.

| `status` | Meaning | Exit code |
|---|---|---|
| `installed` | A new environment was created and checked | 0 |
| `activated` | An installed commit became current, or the command link was taken over or created | 0 |
| `unchanged` | Everything was already in place | 0 |
| `restored` | `--restore-command` gave the command back | 0 |
| `refused` | `reason` and `path` say why; no link moved | 1 |

Exit code 3 means that PDD is installed and current but `command.state` is
`foreign`: another program owns `<bin>/pdd`. Use `<home>/current/bin/pdd` or put
a folder that links to it first on `PATH`.

Refusal reasons:

| `reason` | Meaning |
|---|---|
| `invalid_arguments` | The arguments are wrong. |
| `current_not_link` | `current` exists but is not a link. |
| `python_too_old` | The Python chosen for PDD is older than 3.11. |
| `install_failed` | Installing failed. The folder it left is reported and kept, so the next run refuses it until a person removes it. |
| `distribution_unreadable` | pip's record of the installation cannot be read. |
| `origin_differs` | The recorded origin is not the requested repository and commit. |
| `files_differ` | An installed file differs from pip's record. |
| `files_unrecorded` | A package file or `bin/pdd` is missing from pip's record. |
| `rule_differs` | `bin/pdd` cannot run, or `pdd rule --sha256` does not print the expected digest. |
| `journal_failed` | The decision journal did not write and read back a decision. |
| `command_changed` | `<bin>/pdd` now points somewhere other than the target recorded in `previous-pdd`. |
| `command_not_ours` | `--restore-command` was asked while the command does not point at `current`. |
| `no_previous_command` | `--restore-command` found no recorded target. |
| `previous_command_unusable` | The recorded target is gone, is not a PDD launcher or does not answer `--help`. |
| `temporary_link_exists` | A temporary link from an interrupted run is still there. It is kept for a person to remove. |
| `link_failed` | The command link could not be written; `current` was put back. |
