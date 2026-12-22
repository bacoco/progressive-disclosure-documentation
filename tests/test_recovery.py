import hashlib
import json
import os
import subprocess

import pytest

from pdd import foundation, rule_contract, safe_write
from pdd.cli import main
from test_instructions import RULE, instructions, project
from test_safe_write import COMMANDS, swaps, system

FOLDER = ".pdd/recovery"


def run(capsys, command, root):
    code = main([*command, "--repo", str(root)])
    shown = capsys.readouterr()
    return code, json.loads(shown.out) if shown.out else shown.err


def kept(root):
    return {p.stem: p for p in (root / FOLDER).glob("*/*.md.former")}


def names(root, paths):
    return sorted(str(path.relative_to(root)) for path in paths)


def staged(root):
    subprocess.run(["git", "-C", root, "add", "-A"], check=True)
    return subprocess.run(["git", "-C", root, "ls-files"], check=True, capture_output=True, text=True).stdout.split()


@pytest.mark.parametrize("command", COMMANDS)
def test_a_write_to_a_file_opened_before_the_command_can_be_recovered(tmp_path, capsys, system, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = {name: (tmp_path / name).open("ab", buffering=0) for name in ("AGENTS.md", "CLAUDE.md")}
    code, result = run(capsys, command, tmp_path)
    assert code == 0 and sorted(result["recovery"]) == names(tmp_path, kept(tmp_path).values())
    for handle in opened.values():
        assert handle.write(b"Ajout\n") == 6 and os.fstat(handle.fileno()).st_nlink == 1
        handle.close()
    assert {name: path.read_bytes() for name, path in kept(tmp_path).items()} == {
        "AGENTS.md": b"Moi\nAjout\n", "CLAUDE.md": b"Local\nAjout\n"}


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("moment", ["before the end", "after the end"])
def test_a_late_write_is_reported_until_its_file_is_handled(tmp_path, capsys, monkeypatch, system, command, moment):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = (tmp_path / "CLAUDE.md").open("ab", buffering=0)
    module, name = (foundation, "map_project") if command == ["init"] else (rule_contract, "check_rule")
    following = getattr(module, name)
    if moment == "before the end":
        monkeypatch.setattr(module, name, lambda root: (opened.write(b"Ajout\n"), following(root))[1])
    code, result = run(capsys, command, tmp_path)
    monkeypatch.undo()
    former = kept(tmp_path)["CLAUDE.md"]
    late = names(tmp_path, [former])
    if moment == "before the end":
        assert (code, result["to_recover"]) == (3, late)
        assert sorted(result["changed"]) == ["AGENTS.md", "CLAUDE.md"] and len(result["recovery"]) == 2
    else:
        assert (code, result["to_recover"]) == (0, [])
        opened.write(b"Ajout\n")
    opened.close()
    active = instructions(tmp_path)
    assert b"@AGENTS.md" in active["CLAUDE.md"]
    for again in [*COMMANDS, *COMMANDS]:
        assert main([*again, "--repo", str(tmp_path)]) == 3
        shown = capsys.readouterr()
        assert late[0] in shown.err and json.loads(shown.out)["to_recover"] == late
    assert run(capsys, ["rule"], tmp_path)[1]["to_recover"] == late
    assert instructions(tmp_path)["CLAUDE.md"] == active["CLAUDE.md"] and former.read_bytes() == b"Local\nAjout\n"
    former.rename(tmp_path / "repris.txt")
    assert [run(capsys, again, tmp_path)[0] for again in COMMANDS] == [0, 0]


@pytest.mark.parametrize("command", COMMANDS)
def test_a_write_just_after_the_last_comparison_does_not_look_like_a_refusal(tmp_path, capsys, monkeypatch, system, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened, exchange = (tmp_path / "CLAUDE.md").open("ab", buffering=0), safe_write._exchange_all

    def write_after(before, staged, exposed):
        exchange(before, staged, exposed)
        if tmp_path / "CLAUDE.md" in exposed:
            opened.write(b"Ajout\n")

    monkeypatch.setattr(safe_write, "_exchange_all", write_after)
    code, result = run(capsys, command, tmp_path)
    opened.close()
    assert (code, result["to_recover"]) == (3, names(tmp_path, [kept(tmp_path)["CLAUDE.md"]]))
    assert b"@AGENTS.md" in instructions(tmp_path)["CLAUDE.md"]


def test_a_failure_after_the_replacement_returns_the_result_and_its_own_code(tmp_path, capsys, monkeypatch):
    project(tmp_path, agents="Moi\n")
    monkeypatch.setattr(foundation, "map_project", lambda root: (_ for _ in ()).throw(ValueError("Carte refusée")))
    assert main(["init", "--repo", str(tmp_path)]) == 3
    shown = capsys.readouterr()
    result = json.loads(shown.out)
    assert "Carte refusée" in shown.err and result["error"] == "Carte refusée"
    assert result["changed"] == ["AGENTS.md", "CLAUDE.md"]
    assert result["recovery"] == names(tmp_path, kept(tmp_path).values())
    assert main(["init", "--repo", str(tmp_path)]) == 2
    monkeypatch.undo()
    assert run(capsys, ["init"], tmp_path)[0] == 0


def test_a_file_opened_during_an_undone_write_can_be_recovered(tmp_path, capsys, system, swaps):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = []

    def act(call, path):
        if call == 1:
            opened.append(path.open("ab", buffering=0))
        elif call == 2:
            path.write_bytes(b"Ajout\n")

    swaps.after.append(lambda call, path: act(call, path) if call == 1 else None)
    swaps.before.append(lambda call, path: act(call, path) if call == 2 else None)
    assert run(capsys, ["init"], tmp_path)[0] == 2
    opened[0].write(b"Tardif\n")
    opened[0].close()
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Ajout\n"}
    former = kept(tmp_path)["AGENTS.md"]
    assert former.read_bytes().endswith(b"Tardif\n")
    assert run(capsys, ["rule"], tmp_path)[1]["to_recover"] == names(tmp_path, [former])


def test_only_replaced_instructions_are_kept_and_nothing_is_removed(tmp_path, capsys):
    (tmp_path / "a.py").write_text("x = 1\n")
    assert run(capsys, ["init"], tmp_path)[1]["recovery"] == []
    assert not (tmp_path / FOLDER).exists()
    (tmp_path / "CLAUDE.md").write_text("Local\n")
    for number in range(3):
        (tmp_path / "a.py").write_text(f"x = {number}\n")
        assert len(run(capsys, ["init"], tmp_path)[1]["recovery"]) == (number == 0)
        assert list(kept(tmp_path)) == ["CLAUDE.md"]
    note = tmp_path / FOLDER / "note.txt"
    note.write_text("À garder\n")
    (tmp_path / "CLAUDE.md").write_text("Local\n")
    assert run(capsys, ["rule", "--install"], tmp_path)[0] == 0
    assert len(list((tmp_path / FOLDER).glob("*/CLAUDE.md.former"))) == 2 and note.is_file()


def test_kept_files_stay_out_of_git_and_of_the_map(tmp_path, capsys):
    subprocess.run(["git", "-C", tmp_path, "init", "-q"], check=True)
    project(tmp_path, agents="Moi\n")
    (tmp_path / "AGENTS.md").chmod(0o600)
    assert run(capsys, ["init"], tmp_path)[0] == 0
    path = kept(tmp_path)["AGENTS.md"]
    assert path.stat().st_mode & 0o777 == 0o600
    listed = staged(tmp_path)
    assert ".pdd/manifest.json" in listed and "recovery" not in " ".join(listed)
    assert "recovery" not in (tmp_path / ".pdd/inventory.json").read_text()
    assert main(["check", "--repo", str(tmp_path)]) == 0


@pytest.mark.parametrize("name", [".pdd", FOLDER])
def test_kept_files_never_leave_the_project_through_a_link(tmp_path, capsys, name):
    root, outside = tmp_path / "projet", tmp_path / "ailleurs"
    (root / name).parent.mkdir(parents=True)
    outside.mkdir()
    project(root, agents="Moi\n")
    (root / name).symlink_to(outside)
    for command in COMMANDS:
        assert run(capsys, command, root)[0] == 2
    assert instructions(root) == {"AGENTS.md": b"Moi\n"} and not list(outside.iterdir())
    elsewhere = outside / FOLDER.removeprefix(name).strip("/") / "autre"
    elsewhere.mkdir(parents=True)
    (elsewhere / "expected.json").write_text('{"AGENTS.md.former": []}')
    (elsewhere / "AGENTS.md.former").write_text("Texte d'un autre projet\n")
    assert run(capsys, ["rule"], root)[1]["to_recover"] == []


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("existing", ["*.txt\n", "!*\n", ""])
def test_a_former_file_is_ignored_whatever_the_project_ignores(tmp_path, capsys, system, command, existing):
    subprocess.run(["git", "-C", tmp_path, "init", "-q"], check=True)
    project(tmp_path, agents="Moi\n", claude="Local\n")
    (tmp_path / FOLDER).mkdir(parents=True)
    ignored = {tmp_path / ".gitignore": "!.pdd/**\n", tmp_path / ".pdd/.gitignore": "!*\n",
               tmp_path / FOLDER / ".gitignore": existing}
    for path, text in ignored.items():
        path.write_text(text)
    assert run(capsys, command, tmp_path)[0] == 0
    assert len(kept(tmp_path)) == 2
    assert [name for name in staged(tmp_path) if ".md" in name and "docs" not in name] == [
        "AGENTS.md", "CLAUDE.md"]
    assert {path: path.read_text() for path in ignored} == ignored


@pytest.mark.parametrize("command", COMMANDS)
def test_no_former_file_is_ever_beside_the_instructions(tmp_path, capsys, monkeypatch, system, swaps, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    before = {path.name for path in tmp_path.iterdir()} | {".pdd", "docs"}
    seen, move = [], safe_write._move

    def observe(*unused):
        seen.append({path.name for path in tmp_path.iterdir()})

    swaps.before.append(observe)
    swaps.after.append(observe)
    monkeypatch.setattr(safe_write, "_move", lambda *paths: (move(*paths), observe()))
    assert run(capsys, command, tmp_path)[0] == 0
    assert len(seen) >= 2 and all(found <= before for found in seen)


@pytest.mark.parametrize("obstacle", [".pdd", FOLDER])
@pytest.mark.parametrize("command", COMMANDS)
def test_nothing_is_replaced_when_the_former_file_cannot_be_kept(tmp_path, capsys, command, obstacle):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    (tmp_path / obstacle).parent.mkdir(exist_ok=True)
    (tmp_path / obstacle).write_text("Un fichier\n")
    code, error = run(capsys, command, tmp_path)
    assert code == 2 and obstacle in error and "Nothing was replaced" in error
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Local\n"}
    assert (tmp_path / obstacle).read_text() == "Un fichier\n" and not list(tmp_path.glob(".*.tmp"))


def test_a_former_file_left_by_a_stopped_command_is_reported(tmp_path, capsys, monkeypatch):
    project(tmp_path, agents="Moi\n", claude="@AGENTS.md\n")
    monkeypatch.setattr(safe_write, "_native", lambda *arguments, **options: False)
    move = safe_write._move

    def stop(source, target):
        if target.name == "AGENTS.md" and target.parent == tmp_path:
            os._exit(9)
        move(source, target)

    monkeypatch.setattr(safe_write, "_move", stop)
    if (child := os.fork()) == 0:
        main(["rule", "--install", "--repo", str(tmp_path)])
        os._exit(0)
    assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 9
    monkeypatch.undo()
    assert not (tmp_path / "AGENTS.md").exists()
    former, = (tmp_path / FOLDER).glob("*/.AGENTS.md.*.tmp")
    code, result = run(capsys, ["rule", "--install"], tmp_path)
    assert (code, result["to_recover"], former.read_bytes()) == (3, names(tmp_path, [former]), b"Moi\n")


def test_other_files_in_the_recovery_folder_are_not_reported(tmp_path, capsys):
    project(tmp_path, agents="Moi\n")
    assert run(capsys, ["init"], tmp_path)[0] == 0
    folder = kept(tmp_path)["AGENTS.md"].parent
    (folder / "note.txt").write_text("À garder\n")
    (tmp_path / FOLDER / "CLAUDE.md.0123456789abcdef").write_text("Ancienne version\n")
    (tmp_path / FOLDER / "notes").mkdir()
    (tmp_path / FOLDER / "notes/lire.txt").write_text("Texte\n")
    assert run(capsys, ["init"], tmp_path)[0] == 0


@pytest.mark.parametrize("command", [*COMMANDS, ["map"]])
def test_copies_without_a_reliable_receipt_are_reported(tmp_path, capsys, command):
    project(tmp_path, agents="Moi\n")
    assert run(capsys, ["init"], tmp_path)[0] == 0
    copies = [tmp_path / FOLDER / f"CLAUDE.md.{'0123456789abcdef' * 2}"]
    copies[0].write_text("Ajout tardif\n")
    for number, text in enumerate(["", '["AGENTS.md.former"]', "{", "{}", None]):
        other = tmp_path / FOLDER / f"autre{number}"
        other.mkdir()
        if text is not None:
            (other / "expected.json").write_text(text)
        copies.append(other / "AGENTS.md.former")
        copies[-1].write_text("Texte\n")
    code, result = run(capsys, command, tmp_path)
    assert (code, result["to_recover"]) == (3, names(tmp_path, copies))
    assert run(capsys, ["rule"], tmp_path)[1]["to_recover"] == names(tmp_path, copies)
    for copy in copies:
        copy.rename(tmp_path / f"repris-{copy.parent.name}-{copy.name}")
    assert run(capsys, command, tmp_path)[0] == 0


def test_a_replaced_older_rule_keeps_the_former_file(tmp_path, capsys, monkeypatch):
    older = RULE.splitlines()[0].encode() + b"\n\nAncien.\n"
    monkeypatch.setattr(rule_contract, "previous_rules",
                        lambda: [{"bytes": len(older), "sha256": hashlib.sha256(older).hexdigest()}])
    (tmp_path / "AGENTS.md").write_bytes(b"Moi\n\n" + older)
    assert run(capsys, ["rule", "--install"], tmp_path)[0] == 0
    assert kept(tmp_path)["AGENTS.md"].read_bytes() == b"Moi\n\n" + older


def test_a_refusal_before_any_exchange_keeps_nothing(tmp_path, capsys, monkeypatch, system):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    scan = foundation.scan_repo
    monkeypatch.setattr(foundation, "scan_repo", lambda root: ((tmp_path / "AGENTS.md").write_text("Autre\n"), scan(root))[1])
    assert run(capsys, ["init"], tmp_path)[0] == 2
    assert instructions(tmp_path) == {"AGENTS.md": b"Autre\n", "CLAUDE.md": b"Local\n"}
    assert not (tmp_path / ".pdd").exists() and not list(tmp_path.glob(".*.tmp"))
