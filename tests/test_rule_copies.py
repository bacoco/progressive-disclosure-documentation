import re

import pytest

from pdd import rule_contract
from test_instructions import RULE, TITLE, init, instructions, project, run

NAME = TITLE.removeprefix("## ")
BODY = RULE.split("\n", 1)[1]
NAVIGATION = rule_contract.resource_bytes("navigation.md").decode()
SEPARATORS = {"LF": "\n", "CR": "\r", "CRLF": "\r\n", "two CR": "\r\r", "none": "", "space": " ", "vertical tab": "\x0b",
              "form feed": "\x0c", "next line": "\x85", "line separator": "\u2028", "paragraph separator": "\u2029"}


def refused(root, capsys, status):
    before = instructions(root)
    assert run(capsys, "--repo", root)[1]["status"] == status
    assert run(capsys, "--repo", root, "--install")[0] == 2
    assert init(root, capsys)["rule"] == status
    assert instructions(root) == before


@pytest.mark.parametrize("separator", SEPARATORS)
@pytest.mark.parametrize("navigation", ["", NAVIGATION + "\n"])
def test_a_second_copy_is_found_after_any_separator(tmp_path, capsys, separator, navigation):
    text = navigation + RULE + "\nNotes" + SEPARATORS[separator] + RULE
    project(tmp_path, agents=text, claude="@AGENTS.md\n")
    expected = "regle_dupliquee" if re.fullmatch("[\r\n]+", SEPARATORS[separator]) else "regle_obsolete"
    refused(tmp_path, capsys, expected)


@pytest.mark.parametrize("separator", ["\n", "\r", "\r\n"])
def test_blocks_and_imports_end_with_any_markdown_line_ending(tmp_path, capsys, separator):
    lines = ["Exemple", "~~~", "@AGENTS.md", "~~~", ""]
    project(tmp_path, agents=RULE, claude=separator.join(lines))
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_non_reliee"
    (tmp_path / "CLAUDE.md").write_bytes(separator.join([*lines, "@AGENTS.md", ""]).encode())
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"
    (tmp_path / "AGENTS.md").write_bytes(separator.join(["Notes", "```", "exemple", "```", ""]).encode() + RULE.encode())
    before = instructions(tmp_path)
    assert run(capsys, "--repo", tmp_path, "--install")[1]["changed"] == []
    assert instructions(tmp_path) == before


TITLES = ["{} :", "{}.", "{} (ancienne version)", "**{}** :", "[{}](#regle)", "Consignes du projet", ""]


@pytest.mark.parametrize("title", TITLES)
@pytest.mark.parametrize("mark", ["## ", ""])
@pytest.mark.parametrize("navigation", ["", NAVIGATION + "\n"])
@pytest.mark.parametrize("name", ["agents", "claude"])
def test_the_rule_under_another_title_is_drift_and_not_absence(tmp_path, capsys, title, mark, navigation, name):
    altered = mark + title.format(NAME) + "\n" + BODY
    contents = {"agents": navigation + RULE, "claude": "@AGENTS.md\n"}
    contents[name] = navigation + altered if name == "agents" else contents[name] + "\n" + altered
    project(tmp_path, **contents)
    refused(tmp_path, capsys, "regle_obsolete")


def test_a_shortened_rewrapped_or_edited_copy_is_drift(tmp_path, capsys):
    paragraphs = BODY.strip().split("\n\n")
    for text in ("\n\n".join(paragraphs[1:]), BODY.replace(", ", ",\n"), BODY.replace("PDD", "projet"),
                 "> " + BODY.strip().replace("\n", "\n> ") + "\n", BODY.upper()):
        project(tmp_path, agents=NAVIGATION + "\n" + text, claude="@AGENTS.md\n")
        assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_obsolete"
        assert run(capsys, "--repo", tmp_path, "--install")[0] == 2


def test_a_quoted_sentence_or_an_inactive_copy_is_not_a_second_rule(tmp_path, capsys):
    sentence = BODY.strip().split("\n\n")[1].split(". ")[0]
    text = f"Notes\n\n> {sentence}.\n\n{RULE}\n```\n{RULE}```\n\n<!--\n{BODY}-->\n"
    project(tmp_path, agents=text, claude="@AGENTS.md\n")
    code, result = run(capsys, "--repo", tmp_path, "--install")
    assert (code, result["status"], result["changed"]) == (0, "regle_a_jour", [])


@pytest.mark.parametrize("title", ["## {} (ancienne version)", "**{}** : version 0", "{} — brouillon\n---"])
def test_other_text_under_a_longer_title_is_drift(tmp_path, capsys, title):
    project(tmp_path, agents=RULE + "\n" + title.format(NAME) + "\n\nAncien texte.\n", claude="@AGENTS.md\n")
    refused(tmp_path, capsys, "regle_obsolete")
