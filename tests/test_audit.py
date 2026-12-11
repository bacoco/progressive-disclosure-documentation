import json
import subprocess

import pytest

from pdd.cli import main


def test_audit_reports_existing_branch_evidence_without_writing(tmp_path, capsys):
    subprocess.run(["git", "-C", tmp_path, "init", "-q"], check=True)
    for name, body in {
        "AGENTS.md": "# Root instructions\n",
        ".gitignore": "drafts/\n",
        "src/service/main.py": "def main(): pass\n",
        "src/service/AGENTS.md": "# Rules for the service\n",
        "src/ui/render.py": "def render(): pass\n",
        "src/ui/tests/test_render.py": "def test_render(): pass\n",
        "skills/author/SKILL.md": "# Author\n",
        "skills/author/references/guide.md": "# Writing guide\n",
        "docs/operations/README.md": "# Deployment\n",
        "drafts/secret.md": "# Ignored draft\n",
    }.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)

    assert main(["audit", "--repo", str(tmp_path)]) == 0
    overview = json.loads(capsys.readouterr().out)
    assert not overview["map"]["current"]
    assert overview["branch"]["local_rules"] == ["AGENTS.md"]
    assert [child["path"] for child in overview["children"]] == ["docs", "skills", "src"]
    assert overview["children"][1]["content"] == {"skills": 2}
    assert overview["children"][2]["content"] == {"code": 2, "tests": 1}

    assert main(["audit", "--repo", str(tmp_path), "--branch", "src"]) == 0
    scoped = json.loads(capsys.readouterr().out)
    assert scoped["branch"]["path"] == "src"
    assert scoped["inherited_rules"] == ["AGENTS.md"]
    assert scoped["children"][0]["local_rules"] == ["src/service/AGENTS.md"]
    assert not scoped["children"][1]["local_rules"]
    assert not (tmp_path / ".pdd").exists()
    assert not (tmp_path / "docs/pdd").exists()

    assert main(["map", "--repo", str(tmp_path)]) == 0
    capsys.readouterr()
    assert main(["audit", "--repo", str(tmp_path), "--branch", "src/ui"]) == 0
    mapped = json.loads(capsys.readouterr().out)
    assert mapped["map"]["current"]
    assert not mapped["branch"]["local_rules"]
    assert mapped["branch"]["child_count"] == 1

    (tmp_path / ".pdd/manifest.json").write_text("[]")
    assert main(["audit", "--repo", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["map"] == {
        "current": False, "reason": "Invalid project map receipt",
    }


@pytest.mark.parametrize("branch", ["../", "absent", "linked"])
def test_audit_rejects_branches_outside_the_visible_tree(tmp_path, branch, capsys):
    (tmp_path / "linked").symlink_to(tmp_path.parent, target_is_directory=True)
    assert main(["audit", "--repo", str(tmp_path), "--branch", branch]) == 2
    assert "Expected a repository-relative directory" in capsys.readouterr().err
