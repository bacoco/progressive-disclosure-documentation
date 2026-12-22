import json
from types import SimpleNamespace

import pytest

from pdd import rule_contract, safe_write
from pdd.cli import main

RULE = rule_contract.rule_bytes().decode("utf-8")
TITLE = RULE.splitlines()[0]
EDITED = f"{TITLE}\n\nTexte modifié.\n"


def project(root, **contents):
    names = {"agents": "AGENTS.md", "claude": "CLAUDE.md", "nested": ".claude/CLAUDE.md", "local": "CLAUDE.local.md"}
    for key, text in contents.items():
        path = root / names[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def run(capsys, *arguments):
    code = main(["rule", *map(str, arguments)])
    shown = capsys.readouterr()
    return code, json.loads(shown.out) if shown.out else shown.err


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


INACTIVE = {
    "backticks": "```\n{}\n```\n",
    "language": "```markdown\n{}\n```\n",
    "tildes": "~~~\n{}\n~~~\n",
    "longer": "````\n```\n{}\n```\n````\n",
    "other fence inside": "~~~\n```\n~~~~x\n{}\n~~~\n",
    "indented fence inside": "```\n    ```\n{}\n```\n",
    "unclosed": "~~~\n{}\n",
    "listed": "- exemple\n\n  ```\n  {}\n  ```\n",
    "list marker": "- ```\n  {}\n  ```\n",
    "numbered quote": "> 1. ~~~\n>    {}\n>    ~~~\n",
    "comment": "<!--\n{}\n-->\n",
    "comment on one line": "<!-- {} -->\n",
    "unclosed comment": "<!--\n{}\n",
}


@pytest.mark.parametrize("form", INACTIVE)
def test_an_inactive_import_does_not_load_the_rule_and_installation_adds_an_active_one(tmp_path, capsys, form):
    inactive = INACTIVE[form].format("@AGENTS.md")
    project(tmp_path, agents=RULE, claude=inactive)
    code, result = run(capsys, "--repo", tmp_path)
    assert (code, result["status"]) == (1, "regle_non_reliee")
    before = tree(tmp_path)
    code, result = run(capsys, "--repo", tmp_path, "--install")
    if form.startswith("unclosed"):
        assert code == 2 and tree(tmp_path) == before
    else:
        assert (code, result["changed"]) == (0, ["CLAUDE.md"])
        assert (tmp_path / "CLAUDE.md").read_text() == inactive + "\n@AGENTS.md\n"


@pytest.mark.parametrize("form", [name for name in INACTIVE if INACTIVE[name].startswith(("`", "~", "<!--\n"))])
def test_an_inactive_copy_of_the_rule_is_not_the_rule(tmp_path, capsys, form):
    project(tmp_path, agents=INACTIVE[form].format(RULE.rstrip("\n")), claude="@AGENTS.md\n")
    code, result = run(capsys, "--repo", tmp_path)
    assert (code, result["status"]) == (1, "regle_absente")


@pytest.mark.parametrize("claude", [
    "Lire @AGENTS.md avant tout.\n", "@./AGENTS.md\n", "- @AGENTS.md\n", "Texte\n    @AGENTS.md\n",
    "Un `<!--` puis\n\n@AGENTS.md\n", "Un ` isolé\n\n@AGENTS.md et un ` autre\n", "```\nx\n```\n@AGENTS.md\n",
    "<!-- note -->\n@AGENTS.md\n", "~~~\n```\n~~~\n@AGENTS.md\n",
    "Un <!--> puis\n@AGENTS.md\n", "Un <!---> puis\n@AGENTS.md\n",
    "- ```\n@AGENTS.md\n", "- a\n\n  ```\n  x\n  ```\n\n@AGENTS.md\n", "Un \\` puis @AGENTS.md et `\n",
    "- a\n\n    @AGENTS.md\n", "``` a ` b\n@AGENTS.md\n",
])
def test_active_imports_are_followed(tmp_path, capsys, claude):
    project(tmp_path, agents=RULE, claude=claude)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"


@pytest.mark.parametrize("claude", [
    "`@AGENTS.md`\n", "`un code\n@AGENTS.md`\n", "Un <!--> ` --> x @AGENTS.md `\n", "    @AGENTS.md\n", "1. ~~~\n~~~\n@AGENTS.md\n", "> ```\n````\n@AGENTS.md\n",
    "-\t```\n\t@AGENTS.md\n", "-\n\n    ```\n    @AGENTS.md\n", "# Titre\n    @AGENTS.md\n",
    "Titre\n---\n\t@AGENTS.md\n", "```\nx\n```\n    @AGENTS.md\n", "<!-- x -->\n    @AGENTS.md\n", "moi@AGENTS.md\n", "@\"AGENTS.md\"\n",
    "@AGENTS.md.bak\n", "@.\\AGENTS.md\n", "@" + "a" * 5000 + "\n", "Lire @AGENTS.md.\n",
])
def test_text_that_is_not_an_import_is_not_followed(tmp_path, capsys, claude):
    project(tmp_path, agents=RULE, claude=claude)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_non_reliee"


def test_imports_are_relative_recursive_bounded_and_read_once(tmp_path, capsys):
    folder = tmp_path / "Mes notes"
    folder.mkdir()
    project(tmp_path, claude="@Mes\\ notes/1.md @Mes\\ notes/1.md\n")
    for number in range(1, 6):
        (folder / f"{number}.md").write_text(f"@{number + 1}.md @1.md\n")
    (folder / "4.md").write_text(RULE, encoding="utf-8")
    code, result = run(capsys, "--file", tmp_path / "CLAUDE.md", "--imports")
    assert (code, result["status"]) == (0, "regle_a_jour")
    assert [item["path"].rsplit("/", 1)[1] for item in result["files"]] == ["CLAUDE.md", "1.md", "2.md", "3.md", "4.md"]
    (folder / "4.md").write_text("@5.md\n")
    (folder / "5.md").write_text(RULE, encoding="utf-8")
    assert run(capsys, "--file", tmp_path / "CLAUDE.md", "--imports")[1]["status"] == "regle_absente"


def test_one_file_can_be_checked_with_or_without_imports(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    project(tmp_path, agents=RULE)
    profile = tmp_path / "profil.md"
    profile.write_text("@~/AGENTS.md\n")
    code, result = run(capsys, "--file", profile, "--imports")
    assert (code, result["schema"], result["status"]) == (0, "pdd.rule-file.v1", "regle_a_jour")
    assert result["files"] == [{"path": str(profile.resolve()), "exact": 0, "stale": 0},
                               {"path": str((tmp_path / "AGENTS.md").resolve()), "exact": 1, "stale": 0}]
    code, result = run(capsys, "--file", profile)
    assert (code, result["status"], len(result["files"])) == (1, "regle_absente", 1)
    assert run(capsys, "--file", tmp_path / "absent.md")[0] == 2


def test_files_are_compared_separately(tmp_path, capsys):
    project(tmp_path, claude="@a.md @b.md\n")
    (tmp_path / "a.md").write_text(RULE.rstrip("\n"), encoding="utf-8")
    (tmp_path / "b.md").write_text("Autre\n")
    assert run(capsys, "--file", tmp_path / "CLAUDE.md", "--imports")[1]["status"] == "regle_obsolete"


CONFLICTS = {
    "edited copy": (dict(agents=RULE, claude=EDITED), "regle_obsolete"),
    "edited copy with import": (dict(agents=RULE, claude="@AGENTS.md\n\n" + EDITED), "regle_obsolete"),
    "two copies": (dict(agents=RULE + RULE, claude="@AGENTS.md\n"), "regle_dupliquee"),
    "copy and import": (dict(agents=RULE, claude="@AGENTS.md\n\n" + RULE), "regle_dupliquee"),
    "nested copy": (dict(agents=RULE, claude="@AGENTS.md\n", nested=RULE), "regle_dupliquee"),
    "edited local copy": (dict(agents=RULE, claude="@AGENTS.md\n", local=EDITED), "regle_obsolete"),
    "edited project rule": (dict(agents=EDITED), "regle_obsolete"),
}


@pytest.mark.parametrize("command", ["--install", "init"])
@pytest.mark.parametrize("name", CONFLICTS)
def test_conflicts_are_reported_and_no_instruction_is_written(tmp_path, capsys, name, command):
    contents, status = CONFLICTS[name]
    project(tmp_path, **contents)
    before = tree(tmp_path)
    code, result = run(capsys, "--repo", tmp_path)
    assert (code, result["status"]) == (1, status)
    if command == "init":
        assert main(["init", "--repo", str(tmp_path)]) == 0
        assert json.loads(capsys.readouterr().out)["rule"] == status
        after = tree(tmp_path)
        assert {path: after.get(path) for path in before} == before and set(after) & {"CLAUDE.md"} == set(before) & {"CLAUDE.md"}
    else:
        assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
        assert tree(tmp_path) == before


HEADINGS = {
    "closing marks": "{0} ##\n",
    "indented": "  {0}\n",
    "other level": "#{0}\n",
    "wide space": "##   {1}\n",
    "underlined": "{1}\n---\n",
    "quoted": "> {0}\n",
    "listed": "- {0}\n",
    "underlined in a quote": "> {1}\n> ===\n",
    "underlined in a list": "- {1}\n  ---\n",
    "bold heading": "## **{1}**\n",
    "bold line": "**{1}**\n",
    "quoted bold line": "> **{1}**\n",
    "html": "<h2 id=\"regle\">{1}</h2>\n",
    "lower case": "## {2}\n",
}


@pytest.mark.parametrize("form", HEADINGS)
@pytest.mark.parametrize("name", ["agents", "claude"])
def test_an_older_copy_is_found_however_its_heading_is_written(tmp_path, capsys, form, name):
    older = HEADINGS[form].format(TITLE, TITLE.removeprefix("## "), TITLE.removeprefix("## ").lower()) + "\nAncien texte.\n"
    contents = {"agents": RULE, "claude": "@AGENTS.md\n"}
    project(tmp_path, **{**contents, name: contents[name] + "\n" + older})
    before = tree(tmp_path)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_obsolete"
    code, result = run(capsys, "--file", tmp_path / "CLAUDE.md", "--imports")
    assert (code, result["status"]) == (1, "regle_obsolete")
    assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
    assert tree(tmp_path) == before


def test_mentioning_the_title_is_not_a_copy(tmp_path, capsys):
    name = TITLE.removeprefix("## ")
    project(tmp_path, agents=RULE, claude=f"@AGENTS.md\n\nVoir {name}.\n\n- {name}\n---\n\n> {name}\n---\n\n"
                                                      f"Une **{name}** en gras.\n\n```\n{TITLE} ##\n```\n")
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"


def test_init_keeps_one_rule_per_reader_when_each_file_has_its_own_copy(tmp_path, capsys):
    project(tmp_path, agents=RULE, claude=RULE)
    assert run(capsys, "--repo", tmp_path)[0] == 0
    assert main(["init", "--repo", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["rule"] == "regle_a_jour"
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == RULE
    code, result = run(capsys, "--repo", tmp_path, "--install")
    assert (code, result["changed"]) == (0, [])


def init(root, capsys, *options):
    assert main(["init", "--repo", str(root), *options]) == 0
    return json.loads(capsys.readouterr().out)


def instructions(root):
    return {name: data for name, data in tree(root).items() if name.endswith(("AGENTS.md", "CLAUDE.md"))}


@pytest.mark.parametrize("contents, status", [
    ({"agents": "Exemple\n\n~~~\nnon refermé\n"}, "regle_absente"),
    ({"agents": "~~~\n"}, "regle_absente"),
    ({"claude": "Exemple\n\n~~~\nnon refermé\n"}, "regle_absente"),
    ({"agents": "Moi\n", "claude": RULE + "\n@AGENTS.md\n"}, "regle_absente"),
    ({"agents": "Moi\n", "claude": "@AGENTS.md\n", "local": RULE}, "regle_absente"),
])
def test_init_writes_no_instruction_when_the_complete_result_would_not_be_current(tmp_path, capsys, contents, status):
    project(tmp_path, **contents)
    before = instructions(tmp_path)
    assert init(tmp_path, capsys, "--plan")["append"] == []
    for _ in range(2):
        assert init(tmp_path, capsys)["rule"] == status
        assert instructions(tmp_path) == before
    assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
    assert instructions(tmp_path) == before


MARK = "\ufeff"


def test_a_utf8_mark_does_not_hide_the_rule_or_duplicate_it(tmp_path, capsys):
    project(tmp_path, agents=MARK + RULE, claude=MARK + "@AGENTS.md\n")
    before = tree(tmp_path)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == "regle_a_jour"
    code, result = run(capsys, "--repo", tmp_path, "--install")
    assert (code, result["changed"], tree(tmp_path)) == (0, [], before)
    assert run(capsys, "--file", tmp_path / "AGENTS.md")[1]["files"][0]["exact"] == 1


@pytest.mark.parametrize("contents, status", [
    ({"agents": MARK + EDITED, "claude": "@AGENTS.md\n"}, "regle_obsolete"),
    ({"agents": MARK + "## Socle PDD\n\nAncien.\n", "claude": "@AGENTS.md\n"}, "regle_obsolete"),
    ({"agents": RULE, "claude": MARK + "```\n@AGENTS.md\n```\n"}, "regle_non_reliee"),
    ({"agents": MARK + "```\n" + RULE + "```\n", "claude": "@AGENTS.md\n"}, "regle_absente"),
])
def test_a_utf8_mark_does_not_change_the_meaning_of_the_first_line(tmp_path, capsys, contents, status):
    project(tmp_path, **contents)
    assert run(capsys, "--repo", tmp_path)[1]["status"] == status


def test_init_recognises_an_older_section_after_a_utf8_mark(tmp_path, capsys):
    project(tmp_path, agents=MARK + "## Socle PDD\n\nAncien.\n", claude="@AGENTS.md\n")
    before = instructions(tmp_path)
    assert init(tmp_path, capsys)["rule"] == "regle_obsolete"
    assert instructions(tmp_path) == before


@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md"])
def test_text_in_another_encoding_is_never_mixed_with_the_rule(tmp_path, capsys, name):
    (tmp_path / name).write_bytes("Consignes à garder\n".encode("utf-16"))
    before = instructions(tmp_path)
    assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
    init(tmp_path, capsys)
    assert instructions(tmp_path) == before


def test_nested_claude_file_can_link_the_rule(tmp_path, capsys):
    project(tmp_path, agents=RULE, nested="@../AGENTS.md\n")
    assert run(capsys, "--repo", tmp_path)[0] == 0


def test_a_rule_loaded_only_from_outside_the_project_is_not_proven(tmp_path, capsys):
    root = tmp_path / "projet"
    root.mkdir()
    (tmp_path / "partage.md").write_text(RULE, encoding="utf-8")
    project(root, agents=RULE, claude="@../partage.md\n")
    assert run(capsys, "--repo", root)[1]["status"] == "regle_non_reliee"
    before = tree(root)
    assert run(capsys, "--repo", root, "--install")[0] == 2
    assert tree(root) == before


def test_an_existing_temporary_file_is_never_removed(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(safe_write.uuid, "uuid4", lambda: SimpleNamespace(hex="occupe"))
    existing = tmp_path / ".pdd/recovery/occupe/AGENTS.md.former"
    existing.parent.mkdir(parents=True)
    existing.write_text("Travail d'une autre personne.\n")
    assert run(capsys, "--repo", tmp_path, "--install")[0] == 2
    assert tree(tmp_path) == {str(existing.relative_to(tmp_path)): b"Travail d'une autre personne.\n"}


def test_file_options_are_checked(tmp_path):
    for arguments in (["--imports"], ["--file", "x", "--repo", "y"], ["--file", "x", "--install"],
                      ["--file", "x", "--sha256"]):
        with pytest.raises(SystemExit) as stop:
            main(["rule", *arguments])
        assert stop.value.code == 2
