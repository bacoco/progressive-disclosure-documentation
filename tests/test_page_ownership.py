import json
from datetime import datetime

import pytest

from pdd.cli import main

PAGES = ["INDEX.md", "architecture.md", "sources.md"]


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "projet"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    return root


def arguments(root, command, out="docs"):
    if command == "generate":
        inventory = root.parent / "inventaire.json"
        assert main(["inventory", "--repo", str(root), "--out", str(inventory)]) == 0
        return [command, "--inventory", str(inventory), "--out", str(root / out)]
    return [command, "--repo", str(root), "--docs", str(root / "docs"), "--out", str(root / out)]


def forget_hashes(root, **changes):
    manifest = root / ".pdd/manifest.json"
    content = json.loads(manifest.read_text())
    del content["generated_sha256"]
    manifest.write_text(json.dumps({**content, **changes}))


def dated(page, value):
    page.write_text("\n".join(f"timestamp: {value}" if line.startswith("timestamp: ") else line
                              for line in page.read_text().split("\n")))


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
@pytest.mark.parametrize("name", [*PAGES, "tree/INDEX.md"])
def test_a_page_written_by_a_person_is_never_replaced(root, capsys, command, name):
    page = root / "docs" / name
    page.parent.mkdir(parents=True)
    page.write_text("# Page humaine\n")
    before = tree(root)
    call = arguments(root, command)
    capsys.readouterr()
    assert main(call) == 2
    shown = capsys.readouterr()
    assert shown.out == "" and name in shown.err and len(shown.err.splitlines()) == 1
    assert tree(root) == before and not (root / ".pdd").exists()


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
@pytest.mark.parametrize("name", PAGES)
def test_a_generated_page_edited_by_a_person_is_never_replaced(root, capsys, command, name):
    assert main(arguments(root, command)) == 0
    with (root / "docs" / name).open("a") as page:
        page.write("Ajout\n")
    (root / "b.py").write_text("y = 1\n")
    before, call = tree(root), arguments(root, command)
    assert main(call) == 2
    assert tree(root) == before


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
def test_generated_pages_are_updated_and_other_pages_stay(root, command):
    (root / "docs").mkdir()
    (root / "docs/guide.md").write_text("# Page humaine\n")
    assert main(arguments(root, command)) == 0
    (root / "b.py").write_text("y = 1\n")
    assert main(arguments(root, command)) == 0
    assert all("b.py" in (root / "docs" / name).read_text() for name in PAGES)
    assert (root / "docs/guide.md").read_text() == "# Page humaine\n"


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
def test_pages_of_a_version_without_hashes_are_recognised_by_their_inventory(root, command):
    assert main(arguments(root, command)) == 0
    for name in PAGES:
        dated(root / "docs" / name, "2025-01-02")
    forget_hashes(root, generated_at=int(datetime(2025, 1, 2, 12).timestamp()))
    (root / "b.py").write_text("y = 1\n")
    assert main(arguments(root, command)) == 0
    assert "b.py" in (root / "docs/sources.md").read_text()


@pytest.mark.parametrize("name", PAGES)
def test_an_edited_page_of_a_version_without_hashes_is_not_replaced(root, name):
    assert main(arguments(root, "update")) == 0
    page = root / "docs" / name
    page.write_text(page.read_text().replace("a.py", "a.py corrigé"))
    forget_hashes(root)
    before = tree(root)
    assert main(arguments(root, "update")) == 2
    assert tree(root) == before


@pytest.mark.parametrize("damage", ["{", "[]", None])
def test_without_the_former_inventory_pages_without_hashes_are_not_replaced(root, damage):
    assert main(arguments(root, "update")) == 0
    forget_hashes(root)
    inventory = root / ".pdd/inventory.json"
    inventory.unlink() if damage is None else inventory.write_text(damage)
    before = tree(root)
    assert main(arguments(root, "update")) == 2
    assert tree(root) == before


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
@pytest.mark.parametrize("value", ["VALIDATION-HUMAINE", "2025-01-03"])
def test_a_page_of_a_version_without_hashes_with_only_its_date_edited_is_not_replaced(root, capsys, command, value):
    assert main(arguments(root, command)) == 0
    dated(root / "docs/INDEX.md", value)
    forget_hashes(root)
    (root / "b.py").write_text("y = 1\n")
    before, call = tree(root), arguments(root, command)
    capsys.readouterr()
    assert main(call) == 2
    assert "INDEX.md" in capsys.readouterr().err
    assert tree(root) == before and f"timestamp: {value}\n" in (root / "docs/INDEX.md").read_text()


@pytest.mark.parametrize("written", [None, "hier", 10 ** 30])
def test_without_the_former_date_pages_without_hashes_are_not_replaced(root, written):
    assert main(arguments(root, "update")) == 0
    forget_hashes(root, generated_at=written)
    before = tree(root)
    assert main(arguments(root, "update")) == 2
    assert tree(root) == before


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
@pytest.mark.parametrize("edited, code", [(None, 0), ("INDEX.md", 2)])
def test_a_manifest_written_just_after_midnight_proves_only_its_own_date(root, command, edited, code):
    assert main(arguments(root, command)) == 0
    for name in PAGES:
        dated(root / "docs" / name, "2025-01-02")
    if edited:
        dated(root / "docs" / edited, "2025-01-01")
    forget_hashes(root, generated_at=int(datetime(2025, 1, 2, 0, 0, 20).timestamp()))
    (root / "b.py").write_text("y = 1\n")
    before = tree(root)
    assert main(arguments(root, command)) == code
    assert (tree(root) == before) == (code == 2)


@pytest.mark.parametrize("command", ["generate", "update", "convert"])
def test_pages_of_the_day_before_a_manifest_written_just_after_midnight_are_not_replaced(root, command):
    assert main(arguments(root, command)) == 0
    for name in PAGES:
        dated(root / "docs" / name, "2025-01-01")
    forget_hashes(root, generated_at=int(datetime(2025, 1, 2, 0, 0, 20).timestamp()))
    (root / "b.py").write_text("y = 1\n")
    before = tree(root)
    assert main(arguments(root, command)) == 2
    assert tree(root) == before
