import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pdd.cli import main


def test_init_works_on_new_and_existing_projects_without_moving_sources(tmp_path):
    new = tmp_path / "new"
    new.mkdir()
    assert main(["init", "--repo", str(new)]) == 0
    assert "Progressive disclosure (PDD)" in (new / "AGENTS.md").read_text()
    assert (new / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert (new / "docs/pdd/tree/INDEX.md").is_file()

    old = tmp_path / "old"
    old.mkdir()
    user_rules = "# Existing rules\n\nKeep this wording.\n"
    (old / "AGENTS.md").write_text(user_rules)
    (old / "CLAUDE.md").write_text("# Keep the existing Claude instructions\n")
    (old / "app.py").write_text("print(1)\n")
    for _ in range(2):
        assert main(["init", "--repo", str(old)]) == 0
    assert (old / "AGENTS.md").read_text().startswith(user_rules)
    assert (old / "AGENTS.md").read_text().count("Progressive disclosure (PDD)") == 1
    assert (old / "CLAUDE.md").read_text().count("@AGENTS.md") == 1
    assert (old / "CLAUDE.md").read_text().startswith("# Keep the existing Claude instructions\n")
    assert (old / "app.py").read_text() == "print(1)\n"
    assert (old / Path("docs/pdd/tree/INDEX.md")).is_file()


def test_plan_and_map_leave_rules_untouched_and_check_detects_stale_pages(tmp_path, capsys):
    source = tmp_path / "source.py"
    source.write_text("pass\n")
    assert main(["init", "--repo", str(tmp_path), "--plan"]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.py"]
    assert main(["map", "--repo", str(tmp_path)]) == 0
    assert not (tmp_path / "AGENTS.md").exists()
    assert main(["check", "--repo", str(tmp_path)]) == 0
    source.write_text("x = 1\n")
    assert main(["check", "--repo", str(tmp_path)]) == 1
    assert "source.py" in capsys.readouterr().out


def test_map_refuses_a_link_to_a_human_file(tmp_path):
    out = tmp_path / "docs/pdd"
    out.mkdir(parents=True)
    human = tmp_path / "README.md"
    human.write_text("Do not change me.\n")
    (out / "INDEX.md").symlink_to(human)
    with pytest.raises(ValueError, match="Linked generated path"):
        main(["map", "--repo", str(tmp_path)])
    assert human.read_text() == "Do not change me.\n"


@pytest.mark.parametrize("command", ["init", "map"])
def test_project_commands_leave_an_existing_human_index_untouched(tmp_path, capsys, command):
    out = tmp_path / "docs/pdd"
    out.mkdir(parents=True)
    index = out / "INDEX.md"
    index.write_text("# Maintained by the project owner.\n")
    if command == "init":
        assert main(["init", "--repo", str(tmp_path)]) == 2
        assert "INDEX.md" in capsys.readouterr().err
    else:
        with pytest.raises(ValueError, match="INDEX.md"):
            main([command, "--repo", str(tmp_path)])
    assert index.read_text() == "# Maintained by the project owner.\n"
    assert not (tmp_path / "AGENTS.md").exists()


def test_copied_receipt_allows_refresh_in_another_git_clone(tmp_path):
    first, second = tmp_path / "origin", tmp_path / "clone"
    first.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", first, *args], check=True)

    git("init", "-q")
    (first / "README.md").write_text("# Test repo\n")
    git("add", "README.md")
    git("-c", "user.name=PDD test", "-c", "user.email=pdd@example.invalid",
        "commit", "-qm", "Fixture")
    git("clone", "-q", ".", second)
    assert main(["map", "--repo", str(first)]) == 0
    out = second / "docs/pdd"
    shutil.copytree(first / "docs/pdd", out)
    extra = second / "src" / "new_file.py"
    extra.parent.mkdir()
    extra.write_text("pass\n")

    with pytest.raises(ValueError, match="INDEX.md"):
        main(["map", "--repo", str(second)])
    shutil.copytree(first / ".pdd", second / ".pdd", dirs_exist_ok=True)
    assert main(["map", "--repo", str(second)]) == 0
    assert main(["check", "--repo", str(second)]) == 0
    assert "new_file.py" in (out / "tree/src/INDEX.md").read_text()
    assert json.loads((second / ".pdd/manifest.json").read_text())["docs_root"] == str(out)

    index = out / "tree/INDEX.md"
    index.write_text("# My edited page\n")
    with pytest.raises(ValueError, match="tree/INDEX.md"):
        main(["map", "--repo", str(second)])
    assert index.read_text() == "# My edited page\n"


def test_map_removes_owned_branch_that_git_now_ignores(tmp_path):
    subprocess.run(["git", "-C", tmp_path, "init", "-q"], check=True)
    notes = tmp_path / "notes"
    notes.mkdir()
    title = "Local heading outside Git"
    (notes / "draft.md").write_text(f"# {title}\n")
    assert main(["map", "--repo", str(tmp_path)]) == 0
    out = tmp_path / "docs/pdd"
    old_page = out / "tree/notes/INDEX.md"
    assert title in old_page.read_text()
    assert title in (out / "sources.md").read_text()

    (tmp_path / ".gitignore").write_text("notes/\n")
    generated = old_page.read_text()
    old_page.write_text("# A manually edited branch note\n")
    with pytest.raises(ValueError, match="tree/notes/INDEX.md"):
        main(["map", "--repo", str(tmp_path)])
    assert old_page.read_text() == "# A manually edited branch note\n"
    old_page.write_text(generated)

    assert main(["map", "--repo", str(tmp_path)]) == 0
    assert not old_page.exists()
    assert title not in (out / "sources.md").read_text()
    assert (notes / "draft.md").is_file()
    assert main(["check", "--repo", str(tmp_path)]) == 0


def test_init_keeps_the_existing_pdd_rule_in_french(tmp_path):
    rules = tmp_path / "AGENTS.md"
    content = "## Socle PDD\n\nRègle existante.\n"
    rules.write_text(content)
    assert main(["init", "--repo", str(tmp_path)]) == 0
    assert rules.read_text() == content
    assert (tmp_path / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert (tmp_path / "docs/pdd/tree/INDEX.md").is_file()
