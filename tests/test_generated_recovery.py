import json
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from pdd.artifacts import manifest
from pdd.cli import main
from test_page_ownership import arguments

FOLDER = ".pdd/recovery-generated"


def call(root, command):
    return ["map", "--repo", str(root)] if command == "map" else arguments(root, command)


def output(root, command):
    return root / ("docs/pdd" if command == "map" else "docs")


def kept(root):
    return sorted((root / FOLDER).glob("*/**/*.former"))


@pytest.fixture
def later(monkeypatch):
    moments = iter(range(int(time.time()), 2 ** 40, 7))
    monkeypatch.setattr(manifest, "time", SimpleNamespace(time=lambda: next(moments)))


def files(root):
    return {path: path.read_bytes() for path in (root / ".pdd").rglob("*") if path.is_file()}


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "projet"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    return root


@pytest.mark.parametrize("command", ["map", "generate", "update", "convert"])
@pytest.mark.parametrize("name", ["INDEX.md", "tree/INDEX.md"])
def test_a_late_write_to_a_generated_page_is_kept_and_reported(root, capsys, command, name):
    assert main(call(root, command)) == 0
    page = output(root, command) / name
    opened = page.open("ab", buffering=0)
    (root / "README.md").write_text("# Projet\n")
    assert main(call(root, command)) == 0
    assert opened.write(b"Ajout\n") == 6 and os.fstat(opened.fileno()).st_nlink == 1
    opened.close()
    former, = [path for path in kept(root) if path.read_bytes().endswith(b"Ajout\n")]
    assert former.relative_to(root).as_posix().endswith(f"/{name}.former")
    again = call(root, command)
    capsys.readouterr()
    assert main(again) == 3
    shown = capsys.readouterr()
    late = former.relative_to(root).as_posix()
    assert late in shown.err and json.loads(shown.out)["to_recover"] == [late]
    assert main(["rule", "--repo", str(root)]) == 1 and json.loads(capsys.readouterr().out)["to_recover"] == [late]
    former.rename(root / "repris.md")
    assert main(call(root, command)) == 0


@pytest.mark.parametrize("command", ["map", "generate", "update", "convert"])
def test_a_late_write_survives_later_runs_without_changes(root, capsys, later, command):
    assert main(call(root, command)) == 0
    opened = (output(root, command) / "INDEX.md").open("ab", buffering=0)
    (root / "b.py").write_text("y = 1\n")
    for _ in range(4):
        assert main(call(root, command)) == 0
    assert opened.write(b"Late note\n") == 10
    opened.close()
    former, = [path for path in kept(root) if path.read_bytes().endswith(b"Late note\n")]
    again = call(root, command)
    capsys.readouterr()
    assert main(again) == 3
    assert json.loads(capsys.readouterr().out)["to_recover"] == [former.relative_to(root).as_posix()]


def test_a_late_write_survives_a_run_that_changes_only_the_manifest(root, later):
    assert main(["map", "--repo", str(root)]) == 0
    opened = (root / "docs/pdd/INDEX.md").open("ab", buffering=0)
    (root / "b.py").write_text("y = 1\n")
    assert main(["map", "--repo", str(root)]) == 0
    receipt = root / ".pdd/manifest.json"
    receipt.write_text(json.dumps(json.loads(receipt.read_text())))
    reformatted = receipt.read_bytes()
    pages = {path: path.read_bytes() for path in (root / "docs/pdd").rglob("*.md")}
    assert main(["map", "--repo", str(root)]) == 0
    assert {path: path.read_bytes() for path in (root / "docs/pdd").rglob("*.md")} == pages
    assert receipt.read_bytes() != reformatted
    assert opened.write(b"Late note\n") == 10
    opened.close()
    assert [path for path in kept(root) if path.read_bytes().endswith(b"Late note\n")]


def test_a_run_without_changes_writes_nothing(root, later):
    assert main(["map", "--repo", str(root)]) == 0
    (root / "b.py").write_text("y = 1\n")
    assert main(["map", "--repo", str(root)]) == 0
    before = files(root)
    for _ in range(3):
        assert main(["map", "--repo", str(root)]) == 0
    assert files(root) == before


def test_former_pages_are_never_removed_by_pdd(root, later):
    for number in range(4):
        (root / "a.py").write_text(f"x = {number}\n")
        assert main(["map", "--repo", str(root)]) == 0
    folders = sorted((root / FOLDER).iterdir())
    assert len(folders) == 3
    for _ in range(2):
        assert main(["map", "--repo", str(root)]) == 0
    assert sorted((root / FOLDER).iterdir()) == folders


def test_former_pages_stay_out_of_git_and_of_the_map(root):
    subprocess.run(["git", "-C", root, "init", "-q"], check=True)
    (root / ".gitignore").write_text("!.pdd/**\n")
    for number in range(2):
        (root / "a.py").write_text(f"x = {number}\n")
        assert main(["map", "--repo", str(root)]) == 0
    assert kept(root)
    subprocess.run(["git", "-C", root, "add", "-A"], check=True)
    listed = subprocess.run(["git", "-C", root, "ls-files"], check=True, capture_output=True, text=True).stdout
    assert ".pdd/manifest.json" in listed and "recovery" not in listed
    assert "recovery" not in (root / ".pdd/inventory.json").read_text()
    assert main(["check", "--repo", str(root)]) == 0


@pytest.mark.parametrize("obstacle", [".pdd/recovery-generated"])
def test_nothing_is_replaced_when_former_pages_cannot_be_kept(root, capsys, obstacle):
    assert main(["map", "--repo", str(root)]) == 0
    (root / obstacle).write_text("Un fichier\n")
    (root / "b.py").write_text("y = 1\n")
    pages = {path: path.read_bytes() for path in (root / "docs/pdd").rglob("*.md")}
    capsys.readouterr()
    assert main(["map", "--repo", str(root)]) == 2
    assert "Nothing was replaced" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in (root / "docs/pdd").rglob("*.md")} == pages
