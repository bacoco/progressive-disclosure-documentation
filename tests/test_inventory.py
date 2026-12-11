import subprocess
from pathlib import Path

from pdd.inventory.scanner import scan_repo


def test_scan_minimal_repo_finds_docs_and_code():
    inventory = scan_repo(Path("examples/minimal-repo"))
    paths = {item.path for item in inventory.files}
    assert "README.md" in paths
    assert "src/example.py" in paths
    assert inventory.unknowns == []


def test_inventory_serializes_roundtrip():
    inventory = scan_repo(Path("examples/minimal-repo"))
    data = inventory.to_dict()
    assert data["schema"] == "pdd.inventory.v1"
    assert len(data["files"]) >= 2


def test_scan_honors_git_ignores_without_losing_tracked_or_new_sources(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", tmp_path, *args])

    git("init", "-q")
    (tmp_path / "tracked.md").write_text("# Tracked\n")
    git("add", "tracked.md")
    (tmp_path / ".gitignore").write_text("*.md\n!public.md\n")
    (tmp_path / ".git/info/exclude").write_text("scratch.py\n")
    for name in ("local.md", "public.md", "scratch.py", "new.py"):
        (tmp_path / name).write_text("# Test source\n")
    code = tmp_path / "src"
    code.mkdir()
    (code / ".gitignore").write_text("generated.py\n")
    (code / "generated.py").write_text("pass\n")
    (tmp_path / "nested.py").symlink_to(tmp_path / "new.py")

    inventory = {item.path for item in scan_repo(tmp_path).files}
    assert inventory == {"tracked.md", "public.md", "new.py"}
