import hashlib
import json
import os
import subprocess
import sys
from importlib.metadata import metadata

import pytest

import pdd
from pdd import rule_contract
from pdd.cli import main

DIGEST = "5b8b5a7af37745dab26302f56baa6543b06fb2270fd0b5bf305d6fe44f3164d0"
TITLE = "## RÈGLE IMPÉRATIVE — CODE PUR, PARAMÈTRES, RESSOURCES ET DÉCISIONS PDD"


def rule_text():
    return rule_contract.rule_bytes().decode("utf-8")


def verify(repo, capsys):
    code = main(["rule", "--repo", str(repo), "--json"])
    return code, json.loads(capsys.readouterr().out)


def install(repo, capsys):
    code = main(["rule", "--repo", str(repo), "--install"])
    return code, json.loads(capsys.readouterr().out)


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_the_package_does_not_embed_the_repository_documentation():
    described = metadata("pdd")
    assert described["Version"] == pdd.__version__
    assert "Description" not in described and not (described.get_payload() or "").strip()


def test_text_digest_and_json_describe_the_same_exact_bytes():
    def run(*args):
        return subprocess.run([sys.executable, "-m", "pdd.cli", "rule", *args],
                              check=True, capture_output=True,
                              env={**os.environ, "PYTHONIOENCODING": "ascii"}).stdout

    text = run()
    assert text.startswith(TITLE.encode("utf-8") + b"\n")
    assert text.endswith(b"\n") and not text.endswith(b"\n\n") and b"\r" not in text
    assert run("--sha256").decode() == hashlib.sha256(text).hexdigest() + "\n"
    payload = json.loads(run("--json"))
    assert payload == {"schema": "pdd.rule.v1", "version": "1.0.0", "sha256": DIGEST,
                       "bytes": len(text), "text": text.decode("utf-8")}


def test_new_project_receives_the_rule_and_repeated_runs_change_nothing(tmp_path, capsys):
    assert verify(tmp_path, capsys)[1]["status"] == "regle_absente"
    code, result = install(tmp_path, capsys)
    assert (code, result["status"]) == (0, "regle_a_jour")
    assert result["changed"] == ["AGENTS.md", "CLAUDE.md"]
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == rule_text()
    before = tree(tmp_path)
    code, result = install(tmp_path, capsys)
    assert (code, result["changed"]) == (0, [])
    assert tree(tmp_path) == before
    code, result = verify(tmp_path, capsys)
    assert code == 0
    assert result == {"schema": "pdd.rule-check.v1", "status": "regle_a_jour",
                      "version": "1.0.0", "sha256": DIGEST, "to_recover": []}


@pytest.mark.parametrize("title", ["## Socle PDD", "## Progressive disclosure (PDD)", TITLE])
def test_expected_title_without_the_canonical_text_is_obsolete(tmp_path, capsys, title):
    (tmp_path / "AGENTS.md").write_text(f"{title}\n\nAncienne consigne.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md\n")
    before = tree(tmp_path)
    code, result = verify(tmp_path, capsys)
    assert (code, result["status"]) == (1, "regle_obsolete")
    assert tree(tmp_path) == before


def test_upgrade_adds_the_rule_and_keeps_every_personal_byte(tmp_path, capsys):
    personal = "# Mes règles\r\n\r\nGarder ceci.\r\n\r\n## Socle PDD\n\nNavigation.\n\n## Après\n\nFin sans saut"
    (tmp_path / "AGENTS.md").write_bytes(personal.encode("utf-8"))
    (tmp_path / "AGENTS.md").chmod(0o640)
    (tmp_path / "CLAUDE.md").write_text("# Consignes Claude\n")
    assert install(tmp_path, capsys)[0] == 0
    assert (tmp_path / "AGENTS.md").read_bytes() == (personal + "\n\n" + rule_text()).encode("utf-8")
    assert (tmp_path / "AGENTS.md").stat().st_mode & 0o777 == 0o640
    assert (tmp_path / "CLAUDE.md").read_text() == "# Consignes Claude\n\n@AGENTS.md\n"
    assert verify(tmp_path, capsys)[0] == 0


def published(monkeypatch, *texts):
    monkeypatch.setattr(rule_contract, "previous_rules", lambda: [
        {"sha256": hashlib.sha256(text).hexdigest(), "bytes": len(text)} for text in texts])


def test_a_previously_published_rule_is_replaced_in_place(tmp_path, capsys, monkeypatch):
    old = f"{TITLE}\n\nVersion publiée auparavant.\n".encode("utf-8")
    published(monkeypatch, old)
    (tmp_path / "AGENTS.md").write_bytes(b"# Avant\n\n" + old + b"Note personnelle.\n")
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md\n")
    assert verify(tmp_path, capsys)[1]["status"] == "regle_obsolete"
    assert install(tmp_path, capsys)[1]["changed"] == ["AGENTS.md"]
    assert (tmp_path / "AGENTS.md").read_bytes() == (
        b"# Avant\n\n" + rule_contract.rule_bytes() + b"Note personnelle.\n")


def test_an_edited_rule_is_never_overwritten(tmp_path, capsys, monkeypatch):
    old = f"{TITLE}\n\nVersion publiée auparavant.\n".encode("utf-8")
    published(monkeypatch, old)
    (tmp_path / "AGENTS.md").write_bytes(old.replace("publiée".encode(), "modifiée".encode()))
    before = tree(tmp_path)
    assert main(["rule", "--repo", str(tmp_path), "--install"]) == 2
    assert "AGENTS.md" in capsys.readouterr().err
    assert tree(tmp_path) == before


def test_a_stale_copy_next_to_the_current_rule_is_obsolete(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_text(rule_text() + f"\n{TITLE}\n\nCopie divergente.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md\n")
    code, result = verify(tmp_path, capsys)
    assert (code, result["status"]) == (1, "regle_obsolete")


@pytest.mark.parametrize("claude, status", [
    (None, "regle_non_reliee"),
    ("# Autre\n\nVoir `@AGENTS.md`.\n", "regle_non_reliee"),
    ("Lire @AGENTS.md.bak\n", "regle_non_reliee"),
    ("Lire @./AGENTS.md avant tout.\n", "regle_a_jour"),
])
def test_the_rule_must_reach_claude(tmp_path, capsys, claude, status):
    (tmp_path / "AGENTS.md").write_text(rule_text(), encoding="utf-8")
    if claude:
        (tmp_path / "CLAUDE.md").write_text(claude)
    code, result = verify(tmp_path, capsys)
    assert (code, result["status"]) == (0 if status == "regle_a_jour" else 1, status)


def test_linked_instruction_files_are_read_but_never_written(tmp_path, capsys):
    repo, outside = tmp_path / "repo", tmp_path / "shared.md"
    repo.mkdir()
    outside.write_text("Consignes partagées.\n")
    (repo / "AGENTS.md").symlink_to(outside)
    assert main(["rule", "--repo", str(repo), "--install"]) == 2
    assert "AGENTS.md" in capsys.readouterr().err
    assert outside.read_text() == "Consignes partagées.\n"
    assert not (repo / "CLAUDE.md").exists()

    (repo / "AGENTS.md").unlink()
    (repo / "AGENTS.md").write_text(rule_text(), encoding="utf-8")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    assert verify(repo, capsys)[0] == 0
    assert install(repo, capsys)[1]["changed"] == []


def test_invalid_repository_and_missing_repository_are_usage_errors(tmp_path, capsys):
    assert main(["rule", "--repo", str(tmp_path / "absent")]) == 2
    (tmp_path / "file").write_text("x")
    assert main(["rule", "--repo", str(tmp_path / "file")]) == 2
    for arguments in (["--install"], ["--repo", str(tmp_path), "--sha256"], ["--json", "--sha256"]):
        with pytest.raises(SystemExit) as stop:
            main(["rule", *arguments])
        assert stop.value.code == 2


def test_init_installs_the_rule_and_reports_an_obsolete_project_without_editing_it(tmp_path, capsys):
    new, old = tmp_path / "new", tmp_path / "old"
    new.mkdir()
    old.mkdir()
    assert main(["init", "--repo", str(new)]) == 0
    assert json.loads(capsys.readouterr().out)["rule"] == "regle_a_jour"
    assert (new / "AGENTS.md").read_text(encoding="utf-8").endswith("\n\n" + rule_text())
    assert verify(new, capsys)[0] == 0

    (old / "AGENTS.md").write_text("## Socle PDD\n\nRègle existante.\n", encoding="utf-8")
    assert main(["init", "--repo", str(old)]) == 0
    assert json.loads(capsys.readouterr().out)["rule"] == "regle_obsolete"
    assert (old / "AGENTS.md").read_text(encoding="utf-8") == "## Socle PDD\n\nRègle existante.\n"
    assert install(old, capsys)[0] == 0
    assert main(["init", "--repo", str(old)]) == 0
    assert json.loads(capsys.readouterr().out)["rule"] == "regle_a_jour"
    assert verify(old, capsys)[0] == 0


def test_init_after_an_explicit_installation_keeps_a_single_rule(tmp_path, capsys):
    assert install(tmp_path, capsys)[0] == 0
    assert main(["init", "--repo", str(tmp_path)]) == 0
    content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert content.count(TITLE) == 1
    assert content.count("## Progressive disclosure (PDD)") == 1
