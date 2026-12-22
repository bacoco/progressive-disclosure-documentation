import json
import os
import threading

import pytest

from pdd import safe_write
from pdd.cli import main
from test_instructions import instructions, project

COMMANDS = [["init"], ["rule", "--install"]]
EDITS = {
    "append": lambda path: path.open("a").write("Ajout\n"),
    "rewrite": lambda path: path.write_text("Ajout\n"),
    "rename": lambda path: (path.with_name("nouveau").write_text("Ajout\n"), os.replace(path.with_name("nouveau"), path)),
}


@pytest.fixture(params=["native", "portable"])
def system(request, monkeypatch):
    if request.param == "portable":
        monkeypatch.setattr(safe_write, "_native", lambda *arguments, **options: False)


@pytest.fixture
def swaps(monkeypatch):
    calls, swap = {}, safe_write._swap

    def edited(temporary, path):
        calls[len(calls)] = path.name
        for action in edited.before:
            action(len(calls), path)
        swap(temporary, path)
        for action in edited.after:
            action(len(calls), path)

    edited.before, edited.after = [], []
    monkeypatch.setattr(safe_write, "_swap", edited)
    return edited


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("edit", EDITS)
@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md"])
@pytest.mark.parametrize("moment", [1, 2])
def test_an_edit_made_just_before_a_replacement_is_kept(tmp_path, capsys, system, swaps, command, edit, name, moment):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    seen = {}

    def write(call, path):
        if call == moment:
            EDITS[edit](tmp_path / name)
            seen[name] = (tmp_path / name).read_bytes()

    swaps.before.append(write)
    code = main([*command, "--repo", str(tmp_path)])
    found = instructions(tmp_path)
    assert b"Ajout\n" in b"".join([found[name], *(p.read_bytes() for p in tmp_path.glob(".*.tmp"))])
    if code == 2:
        assert name in capsys.readouterr().err
        assert found == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Local\n", **{key: found[key] for key in seen}}
    assert b"Ajout\n" in found[name] or list(tmp_path.glob(".*.tmp"))


@pytest.mark.parametrize("command", COMMANDS)
def test_an_editor_that_opened_the_old_file_can_finish_its_write(tmp_path, capsys, system, swaps, command):
    project(tmp_path, agents="Moi\n", claude="Local\n")
    opened = (tmp_path / "CLAUDE.md").open("a")

    def finish(call, path):
        if call == 2:
            opened.write("Ajout\n")
            opened.close()

    swaps.after.append(finish)
    assert main([*command, "--repo", str(tmp_path)]) == 2
    assert "CLAUDE.md" in capsys.readouterr().err
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Local\nAjout\n"}
    assert not list(tmp_path.glob(".*.tmp"))


@pytest.mark.parametrize("command", COMMANDS)
def test_a_file_created_meanwhile_is_kept(tmp_path, capsys, system, swaps, command):
    swaps.before.append(lambda call, path: call == 2 and path.write_text("Créé ailleurs\n"))
    assert main([*command, "--repo", str(tmp_path)]) == 2
    assert "CLAUDE.md" in capsys.readouterr().err
    assert instructions(tmp_path) == {"CLAUDE.md": "Créé ailleurs\n".encode()}
    assert not list(tmp_path.glob(".*.tmp"))


def test_a_link_put_in_place_meanwhile_is_not_followed(tmp_path, capsys, system, swaps):
    root = tmp_path / "projet"
    root.mkdir()
    project(root, agents="Moi\n", claude="Local\n")
    other = tmp_path / "ailleurs.md"
    other.write_text("Autre\n")

    def link(call, path):
        if call == 2:
            path.unlink()
            path.symlink_to(other)

    swaps.before.append(link)
    assert main(["init", "--repo", str(root)]) == 2
    assert other.read_text() == "Autre\n" and (root / "CLAUDE.md").is_symlink()
    assert (root / "AGENTS.md").read_text() == "Moi\n"


def test_an_edit_of_the_new_text_is_kept_when_the_write_is_undone(tmp_path, capsys, system, swaps):
    project(tmp_path, agents="Moi\n", claude="Local\n")

    def edit(call, path):
        if call == 2:
            EDITS["append"](tmp_path / "AGENTS.md")
            EDITS["append"](tmp_path / "CLAUDE.md")

    swaps.before.append(edit)
    assert main(["init", "--repo", str(tmp_path)]) == 2
    kept, = tmp_path.glob(".AGENTS.md.*.tmp")
    assert kept.read_text().endswith("Ajout\n") and kept.name in capsys.readouterr().err
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Local\nAjout\n"}


def generated(root):
    return sorted(p for folder in ("docs", ".pdd") for p in (root / folder).rglob("*") if p.is_file())


def test_every_generated_file_that_is_shared_keeps_its_other_name(tmp_path, capsys, system):
    root = tmp_path / "projet"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    commands = [["init", "--repo", str(root)], ["review", "--docs", str(root / "docs/pdd"), "--inventory",
                str(root / ".pdd/inventory.json"), "--out", str(root / ".pdd/review")],
                ["index", "--docs", str(root / "docs/pdd"), "--out", str(root / ".pdd/index.sqlite")]]
    assert [main(command) for command in commands] == [0, 0, 0]
    shared = {}
    for number, path in enumerate(generated(root)):
        os.link(path, tmp_path / str(number))
        shared[tmp_path / str(number)] = path.read_bytes()
    assert len(shared) > 10
    (root / "b.py").write_text("y = 2\n")
    (root / "a.py").unlink()
    assert [main(command) for command in commands] == [0, 0, 0]
    assert {path: path.read_bytes() for path in shared} == shared
    assert main(["check", "--repo", str(root)]) == 0


def test_a_file_already_linked_to_a_receipt_name_is_not_changed(tmp_path, capsys, system):
    root = tmp_path / "projet"
    (root / ".pdd").mkdir(parents=True)
    other = tmp_path / "ailleurs.json"
    for name in ("inventory.json", "source-map.json", "disclosure.json"):
        other.write_text("Texte d'une autre personne\n")
        (root / ".pdd" / name).unlink(missing_ok=True)
        os.link(other, root / ".pdd" / name)
        assert main(["init", "--repo", str(root)]) == 0
        assert other.read_text() == "Texte d'une autre personne\n"
        json.loads((root / ".pdd" / name).read_text())


@pytest.mark.parametrize("arguments, name", [
    (["convert", "--docs", "x", "--repo", "{0}", "--out", "{0}/docs/pdd"], "docs/.pdd/inventory.json"),
    (["inventory", "--repo", "{0}", "--out", "{0}/inventaire.json"], "inventaire.json"),
    (["index", "--docs", "{0}", "--out", "{0}/index.sqlite"], "index.sqlite"),
])
def test_a_command_does_not_write_through_a_symbolic_link(tmp_path, arguments, name):
    root = tmp_path / "projet"
    (root / name).parent.mkdir(parents=True)
    other = tmp_path / "ailleurs"
    other.write_bytes(b"")
    (root / name).symlink_to(other)
    with pytest.raises(ValueError, match="Linked generated path"):
        main([value.format(root) for value in arguments])
    assert other.read_bytes() == b""


def test_an_inventory_can_still_be_written_to_a_device(tmp_path):
    assert main(["inventory", "--repo", str(tmp_path), "--out", "/dev/null"]) == 0


def test_a_page_edited_while_the_map_is_written_is_kept(tmp_path, system, swaps):
    (tmp_path / "a.py").write_text("x = 1\n")
    assert main(["map", "--repo", str(tmp_path)]) == 0
    swaps.before.append(lambda call, path: path.name == "sources.md" and EDITS["append"](path))
    (tmp_path / "b.py").write_text("y = 1\n")
    manifest = (tmp_path / ".pdd/manifest.json").read_bytes()
    with pytest.raises(ValueError, match="sources.md"):
        main(["map", "--repo", str(tmp_path)])
    assert (tmp_path / "docs/pdd/sources.md").read_text().endswith("Ajout\n")
    assert (tmp_path / ".pdd/manifest.json").read_bytes() == manifest


def test_an_obsolete_page_edited_at_the_last_moment_is_not_removed(tmp_path, system, swaps):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/a.py").write_text("x = 1\n")
    assert main(["map", "--repo", str(tmp_path)]) == 0
    (tmp_path / "notes/a.py").unlink()
    page = tmp_path / "docs/pdd/tree/notes/INDEX.md"
    swaps.before.append(lambda call, path: path == page and EDITS["append"](path))
    with pytest.raises(ValueError, match="INDEX.md"):
        main(["map", "--repo", str(tmp_path)])
    assert page.read_text().endswith("Ajout\n")


def test_a_refused_write_leaves_the_files_and_no_temporary_one(tmp_path, system):
    first, second = tmp_path / "a", tmp_path / "b"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    second.chmod(0o444)
    with pytest.raises(OSError):
        safe_write.replace_files({first: b"1", second: b"2"}, {first: b"3", second: b"4"})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {"a": b"1", "b": b"2"}


def test_a_file_already_different_is_never_exchanged(tmp_path, system, swaps):
    path = tmp_path / "a"
    path.write_bytes(b"2")
    seen = []
    swaps.before.append(lambda call, target: seen.append(target))
    with pytest.raises(ValueError, match="a"):
        safe_write.replace_files({path: b"1"}, {path: b"3"})
    assert (seen, path.read_bytes(), len(list(tmp_path.iterdir()))) == ([], b"2", 1)


def test_a_write_that_ends_shortly_after_the_exchange_is_kept(tmp_path, monkeypatch, system, swaps):
    monkeypatch.setattr(safe_write, "SETTLE_SECONDS", 0.5)
    path = tmp_path / "a"
    path.write_bytes(b"1")
    opened = path.open("ab", buffering=0)
    late = threading.Timer(0.05, opened.write, [b"2"])
    swaps.after.append(lambda call, target: late.is_alive() or late.finished.is_set() or late.start())
    with pytest.raises(ValueError, match="a"):
        safe_write.replace_files({path: b"1"}, {path: b"3"})
    late.join()
    opened.close()
    assert path.read_bytes() == b"12"
