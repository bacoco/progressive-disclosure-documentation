import hashlib
import json
import os
import subprocess

import pytest

from pdd import foundation, rule_contract
from pdd.cli import main
from test_instructions import RULE, instructions, project
from test_safe_write import COMMANDS, swaps, system

FOLDER = ".pdd/recovery"


def run(capsys, command, root):
    code = main([*command, "--repo", str(root)])
    shown = capsys.readouterr()
    return code, json.loads(shown.out) if shown.out else shown.err


def kept(root):
    return {p.name.rsplit(".", 1)[0]: p for p in (root / FOLDER).glob("*.md.*")}


@pytest.mark.parametrize("command", COMMANDS)
def test_a_write_to_a_file_opened_before_the_command_can_be_recovered(tmp_path, capsys, system, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = {name: (tmp_path / name).open("ab", buffering=0) for name in ("AGENTS.md", "CLAUDE.md")}
    code, result = run(capsys, command, tmp_path)
    assert code == 0 and sorted(result["recovery"]) == sorted(str(p.relative_to(tmp_path)) for p in kept(tmp_path).values())
    for handle in opened.values():
        assert handle.write(b"Ajout\n") == 6 and os.fstat(handle.fileno()).st_nlink == 1
        handle.close()
    assert {name: path.read_bytes() for name, path in kept(tmp_path).items()} == {
        "AGENTS.md": b"Moi\nAjout\n", "CLAUDE.md": b"Local\nAjout\n"}


@pytest.mark.parametrize("command", COMMANDS)
def test_a_late_write_seen_before_the_end_is_reported(tmp_path, capsys, monkeypatch, system, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = (tmp_path / "CLAUDE.md").open("ab", buffering=0)
    name = "map_project" if command == ["init"] else "check_rule"
    module = foundation if command == ["init"] else rule_contract
    following = getattr(module, name)
    monkeypatch.setattr(module, name, lambda root: (opened.write(b"Ajout\n"), following(root))[1])
    code, error = run(capsys, command, tmp_path)
    opened.close()
    former = kept(tmp_path)["CLAUDE.md"]
    assert code == 2 and former.name in error and former.read_bytes() == b"Local\nAjout\n"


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
    assert kept(tmp_path)["AGENTS.md"].read_bytes().endswith(b"Tardif\n")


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
    assert len(list((tmp_path / FOLDER).glob("CLAUDE.md.*"))) == 2 and note.is_file()


def test_kept_files_stay_out_of_git_and_of_the_map(tmp_path, capsys):
    subprocess.run(["git", "-C", tmp_path, "init", "-q"], check=True)
    project(tmp_path, agents="Moi\n")
    (tmp_path / "AGENTS.md").chmod(0o600)
    assert run(capsys, ["init"], tmp_path)[0] == 0
    path = kept(tmp_path)["AGENTS.md"]
    assert path.stat().st_mode & 0o777 == 0o600
    subprocess.run(["git", "-C", tmp_path, "add", "-A"], check=True)
    listed = subprocess.run(["git", "-C", tmp_path, "ls-files"], check=True, capture_output=True, text=True).stdout
    assert ".pdd/manifest.json" in listed and "recovery" not in listed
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


def test_a_former_file_stays_beside_the_new_one_when_the_folder_cannot_be_used(tmp_path, capsys):
    project(tmp_path, agents="Moi\n", claude="@AGENTS.md\n")
    (tmp_path / ".pdd").write_text("Un fichier\n")
    code, result = run(capsys, ["rule", "--install"], tmp_path)
    beside, = tmp_path.glob(".AGENTS.md.*.tmp")
    assert (code, result["recovery"], beside.read_bytes()) == (0, [beside.name], b"Moi\n")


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
