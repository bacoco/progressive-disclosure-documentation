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
def test_project_commands_leave_an_existing_human_index_untouched(tmp_path, command):
    out = tmp_path / "docs/pdd"
    out.mkdir(parents=True)
    index = out / "INDEX.md"
    index.write_text("# Maintained by the project owner.\n")
    with pytest.raises(ValueError, match="INDEX.md"):
        main([command, "--repo", str(tmp_path)])
    assert index.read_text() == "# Maintained by the project owner.\n"
    assert not (tmp_path / "AGENTS.md").exists()
