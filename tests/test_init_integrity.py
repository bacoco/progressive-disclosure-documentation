import os

import pytest

from pdd import foundation, rule_contract
from pdd.cli import main
from test_instructions import RULE, TITLE, init, instructions, project, run

NAME = TITLE.removeprefix("## ")
OLD_SECTION = "## Socle PDD\n\nAncien.\n"


@pytest.mark.parametrize("ending", ["~~~\n", "```\n", "<!--\n", "<!-- note", "Texte <!-- note\n~~~\n"])
@pytest.mark.parametrize("claude", ["@AGENTS.md\n", RULE])
def test_init_never_repeats_a_navigation_section_that_an_open_block_would_hide(tmp_path, capsys, ending, claude):
    project(tmp_path, agents=RULE + "\n" + ending, claude=claude)
    before = instructions(tmp_path)
    assert init(tmp_path, capsys, "--plan")["append"] == []
    for _ in range(3):
        assert init(tmp_path, capsys)["rule"] == "regle_a_jour"
        assert instructions(tmp_path) == before
    assert (tmp_path / "docs/pdd/tree/INDEX.md").is_file()


def test_init_does_not_add_the_link_alone_when_the_navigation_would_be_hidden(tmp_path, capsys):
    project(tmp_path, agents=RULE + "\n~~~\n")
    before = instructions(tmp_path)
    assert init(tmp_path, capsys)["rule"] == "regle_non_reliee"
    assert instructions(tmp_path) == before
    assert run(capsys, "--repo", tmp_path, "--install")[1]["changed"] == ["CLAUDE.md"]


def test_init_adds_one_visible_navigation_section_beside_an_existing_rule(tmp_path, capsys):
    project(tmp_path, agents=RULE + "\n~~~\nexemple\n~~~\n", claude="@AGENTS.md\n")
    assert init(tmp_path, capsys, "--plan")["append"] == ["AGENTS.md"]
    assert init(tmp_path, capsys)["rule"] == "regle_a_jour"
    after = instructions(tmp_path)
    assert rule_contract.has_navigation(after["AGENTS.md"])
    assert init(tmp_path, capsys)["rule"] == "regle_a_jour"
    assert instructions(tmp_path) == after


@pytest.mark.parametrize("command", ["init", "--install"])
def test_a_file_shared_by_a_hard_link_is_not_changed(tmp_path, capsys, command):
    root = tmp_path / "projet"
    root.mkdir()
    for name in ("AGENTS.md", "CLAUDE.md"):
        shared = tmp_path / f"partage-{name}"
        shared.write_bytes(b"Moi\n")
        shared.chmod(0o640)
        os.link(shared, root / name)
    if command == "init":
        assert init(root, capsys)["rule"] == "regle_a_jour"
    else:
        assert run(capsys, "--repo", root, "--install")[0] == 0
    for name in ("AGENTS.md", "CLAUDE.md"):
        assert (tmp_path / f"partage-{name}").read_bytes() == b"Moi\n"
        assert (root / name).read_bytes().startswith(b"Moi\n\n")
        assert (root / name).stat().st_mode & 0o777 == 0o640


def test_init_separates_two_instruction_files_that_were_one_hard_link(tmp_path, capsys):
    project(tmp_path, agents="Moi\n")
    os.link(tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md")
    assert init(tmp_path, capsys)["rule"] == "regle_a_jour"
    assert (tmp_path / "CLAUDE.md").read_text() == "Moi\n\n@AGENTS.md\n"


@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md"])
def test_an_edit_made_while_init_reads_the_project_is_kept(tmp_path, capsys, monkeypatch, name):
    project(tmp_path, agents="Moi\n", claude="Moi\n")
    scan = foundation.scan_repo

    def edited(root):
        (tmp_path / name).write_text("Consigne ajoutée entre-temps\n")
        return scan(root)

    monkeypatch.setattr(foundation, "scan_repo", edited)
    assert main(["init", "--repo", str(tmp_path)]) == 2
    assert name in capsys.readouterr().err
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Moi\n",
                                      name: "Consigne ajoutée entre-temps\n".encode()}


def test_init_explains_a_linked_file_without_a_trace(tmp_path, capsys):
    project(tmp_path, agents="Moi\n")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    assert main(["init", "--repo", str(tmp_path)]) == 2
    assert capsys.readouterr().err == "pdd init: Linked project entry: CLAUDE.md\n"
    assert (tmp_path / "AGENTS.md").read_text() == "Moi\n"


@pytest.mark.parametrize("claude", [None, "Moi\n"])
def test_init_links_an_older_section_for_claude_code_without_editing_it(tmp_path, capsys, claude):
    project(tmp_path, agents=OLD_SECTION, **({"claude": claude} if claude else {}))
    assert init(tmp_path, capsys, "--plan")["append"] == ["CLAUDE.md"]
    for _ in range(2):
        assert init(tmp_path, capsys)["rule"] == "regle_obsolete"
        assert (tmp_path / "AGENTS.md").read_text() == OLD_SECTION
        assert (tmp_path / "CLAUDE.md").read_text() == (claude + "\n" if claude else "") + "@AGENTS.md\n"


@pytest.mark.parametrize("command", ["init", "--install"])
@pytest.mark.parametrize("inner", [False, True])
def test_a_rule_reached_through_a_file_outside_the_project_needs_a_link_inside_it(tmp_path, capsys, command, inner):
    root = tmp_path / "projet"
    root.mkdir()
    (tmp_path / "relais.md").write_text("@projet/AGENTS.md\n")
    claude = "@interne.md\n" if inner else "@../relais.md\n"
    (root / "interne.md").write_text("@../relais.md\n")
    project(root, agents=rule_contract.resource_bytes("navigation.md").decode() + "\n" + RULE, claude=claude)
    code, result = run(capsys, "--repo", root)
    assert (code, result["status"]) == (1, "regle_non_reliee")
    if command == "init":
        assert init(root, capsys)["rule"] == "regle_a_jour"
    else:
        assert run(capsys, "--repo", root, "--install")[1]["changed"] == ["CLAUDE.md"]
    assert (root / "CLAUDE.md").read_text() == claude + "\n@AGENTS.md\n"
    (tmp_path / "relais.md").unlink()
    assert run(capsys, "--repo", root)[1]["status"] == "regle_a_jour"


def test_a_chain_of_project_files_still_links_the_rule(tmp_path, capsys):
    project(tmp_path, agents=RULE, claude="@un.md\n")
    (tmp_path / "un.md").write_text("@deux.md\n")
    (tmp_path / "deux.md").write_text("@AGENTS.md\n")
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"


@pytest.mark.parametrize("entry", ["- **{}**\n", "* __{}__\n", "1. **{}**\n", "> - **{}**\n", "- **{}**\n---\n"])
def test_a_bold_entry_in_a_summary_is_not_a_copy(tmp_path, capsys, entry):
    project(tmp_path, agents="Sommaire\n\n" + entry.format(NAME) + "\n" + RULE, claude="@AGENTS.md\n")
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"
    code, result = run(capsys, "--repo", tmp_path, "--install")
    assert (code, result["changed"]) == (0, [])


@pytest.mark.parametrize("heading", ["## {} {{#regle}}\n", "## {}{{#regle .note}}\n", "## {} {{#regle}} ##\n",
                                     "{} {{#regle}}\n---\n", "**{}** {{#regle}}\n", "- <h2>{}</h2>\n"])
def test_an_older_copy_with_an_anchor_is_found(tmp_path, capsys, heading):
    project(tmp_path, agents=RULE + "\n" + heading.format(NAME) + "\nAncien texte.\n", claude="@AGENTS.md\n")
    before = instructions(tmp_path)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_obsolete"
    assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
    assert instructions(tmp_path) == before


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs file permissions")
@pytest.mark.parametrize("command", [["init"], ["rule", "--install"]])
def test_a_read_only_instruction_file_is_not_replaced(tmp_path, capsys, command):
    project(tmp_path, agents="Moi\n", claude="Moi\n")
    (tmp_path / "CLAUDE.md").chmod(0o444)
    assert main([*command, "--repo", str(tmp_path)]) == 2
    assert "CLAUDE.md" in capsys.readouterr().err
    assert instructions(tmp_path) == {"AGENTS.md": b"Moi\n", "CLAUDE.md": b"Moi\n"}
