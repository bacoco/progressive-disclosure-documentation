import json

import pytest

from pdd.generation.renderer import generate_docs
from pdd.inventory.scanner import scan_repo


def _write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_navigation_reveals_one_branch_at_a_time_and_keeps_source_links(tmp_path):
    repo = tmp_path / "repo"
    _write(repo, "src/mail/AGENTS.md", "# Delivery rules\n")
    _write(repo, "src/mail/send.py", "def send(): pass\n")
    _write(repo, "docs/security.md", "# Security policy\n")
    _write(repo, "skills/review/SKILL.md", "# Review changes\n")
    out = repo / "docs/pdd"
    generate_docs(scan_repo(repo), out, "2026-12-11")

    top = out / "tree/INDEX.md"
    assert "(src/INDEX.md)" in top.read_text()
    assert "(skills/INDEX.md)" in top.read_text()
    assert "send.py" not in top.read_text()
    assert "security.md" not in (out / "tree/src/INDEX.md").read_text()
    assert "Delivery rules" in (out / "tree/src/INDEX.md").read_text()
    mail = out / "tree/src/mail/INDEX.md"
    assert (mail.parent / "../../../../../src/mail/send.py").resolve() == (repo / "src/mail/send.py")
    assert "(../../../../../src/mail/send.py)" in mail.read_text()
    assert not any(e.path.startswith("docs/pdd/") for e in scan_repo(repo).files)
    mapping = json.loads((out.parent / ".pdd/source-map.json").read_text())
    assert set(mapping["documents"]["tree/src/mail/INDEX.md"]) == {"src/mail/AGENTS.md", "src/mail/send.py"}


def test_generation_never_overwrites_a_human_branch_page(tmp_path):
    repo = tmp_path / "repo"
    _write(repo, "src/example.py", "pass\n")
    out = tmp_path / "out"
    inventory = scan_repo(repo)
    generate_docs(inventory, out)
    generate_docs(inventory, out, "2026-12-11")
    _write(out, "tree/src/INDEX.md", "# Human decision, not a generated map\n")
    with pytest.raises(ValueError, match="tree/src/INDEX.md"):
        generate_docs(inventory, out)
    assert (out / "tree/src/INDEX.md").read_text() == "# Human decision, not a generated map\n"
