import base64
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RULE = "5b8b5a7af37745dab26302f56baa6543b06fb2270fd0b5bf305d6fe44f3164d0"
FIRST = "a" * 40
SECOND = "b" * 40
CLI = "def main():\n    print({0!r})\n    return 0\n"


@pytest.fixture
def installer(monkeypatch):
    spec = importlib.util.spec_from_file_location("pdd_install", ROOT / "scripts" / "pdd_install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "create", fake_create)
    return module


def record_line(site, path):
    digest = base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest()).rstrip(b"=").decode()
    return "{0},sha256={1},{2}".format(os.path.relpath(path, site), digest, path.stat().st_size)


def fake_create(python, dest, requirement):
    subprocess.run([python, "-m", "venv", "--without-pip", str(dest)], check=True)
    site = next(dest.glob("lib/python*/site-packages"))
    repository, commit = requirement.split("git+", 1)[1].rsplit("@", 1)
    package = site / "pdd"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "cli.py").write_text(CLI.format(RULE), encoding="utf-8")
    (dest / "bin" / "pdd").write_text("pdd", encoding="utf-8")
    info = site / "pdd-0.3.4.dist-info"
    info.mkdir()
    origin = {"url": repository, "vcs_info": {"commit_id": commit, "vcs": "git"}}
    (info / "direct_url.json").write_text(json.dumps(origin), encoding="utf-8")
    files = [package / "__init__.py", package / "cli.py", dest / "bin" / "pdd", info / "direct_url.json"]
    lines = [record_line(site, path) for path in files] + ["pdd-0.3.4.dist-info/RECORD,,"]
    (info / "RECORD").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(installer, capsys, tmp_path, *extra):
    argv = ["--home", str(tmp_path / "home"), "--bin", str(tmp_path / "bin"), "--rule-sha256", RULE]
    code = installer.main(argv + list(extra))
    return code, json.loads(capsys.readouterr().out)


def state(root):
    found = {}
    for path in sorted(root.rglob("*")):
        key = str(path.relative_to(root))
        if path.is_symlink():
            found[key] = ("link", os.readlink(path))
        elif path.is_file():
            found[key] = ("file", path.read_bytes(), path.stat().st_mtime_ns)
    return found


def test_install_links_command_and_rerun_changes_nothing(installer, capsys, tmp_path):
    code, first = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, first["status"], first["command"]["state"]) == (0, "installed", "linked")
    assert os.readlink(tmp_path / "home" / "current") == FIRST[:8]
    assert os.readlink(tmp_path / "bin" / "pdd") == str(tmp_path / "home" / "current" / "bin" / "pdd")
    before = state(tmp_path)
    code, again = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, again["status"]) == (0, "unchanged")
    assert state(tmp_path) == before


def test_update_and_rollback_only_move_current(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    code, update = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, update["status"], update["previous"]) == (0, "installed", FIRST[:8])
    kept = state(tmp_path / "home" / FIRST[:8])
    code, rollback = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, rollback["status"], rollback["previous"]) == (0, "activated", SECOND[:8])
    assert os.readlink(tmp_path / "home" / "current") == FIRST[:8]
    assert state(tmp_path / "home" / FIRST[:8]) == kept


def test_divergent_environment_is_refused_and_kept(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    edited = next((tmp_path / "home" / FIRST[:8]).glob("lib/python*/site-packages/pdd/cli.py"))
    edited.write_text(CLI.format("0" * 64), encoding="utf-8")
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["status"], result["reason"]) == (1, "refused", "files_differ")
    assert state(tmp_path) == before
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND, "--repository", "https://example.invalid/pdd.git")
    assert (code, result["reason"]) == (1, "origin_differs")
    assert state(tmp_path) == before


def test_other_tool_command_is_left_alone(installer, capsys, tmp_path):
    other = tmp_path / "other" / "bin"
    other.mkdir(parents=True)
    (other / "pdd").write_text("other", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    os.symlink(other / "pdd", tmp_path / "bin" / "pdd")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["status"], result["command"]["state"]) == (3, "installed", "foreign")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(other / "pdd")
    (tmp_path / "bin" / "pdd").unlink()
    (tmp_path / "bin" / "pdd").write_text("program", encoding="utf-8")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"]) == (3, "foreign")
    assert (tmp_path / "bin" / "pdd").read_text(encoding="utf-8") == "program"


def test_former_pdd_command_is_replaced_then_restored(installer, capsys, tmp_path):
    former = tmp_path / "uv" / "tools" / "pdd"
    fake_create(sys.executable, former, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (tmp_path / "bin").mkdir()
    os.symlink(former / "bin" / "pdd", tmp_path / "bin" / "pdd")
    untouched = state(former)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"], result["command"]["replaced"]) == (0, "linked", str(former / "bin" / "pdd"))
    assert (tmp_path / "home" / "previous-pdd").read_text(encoding="utf-8") == str(former / "bin" / "pdd")
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["status"]) == (0, "restored")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(former / "bin" / "pdd")
    assert state(former) == untouched
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["reason"]) == (1, "command_not_ours")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["status"], result["command"]["state"]) == (0, "activated", "linked")


def test_failed_installation_moves_no_link(installer, capsys, tmp_path, monkeypatch):
    def failing(python, dest, requirement):
        raise subprocess.CalledProcessError(1, "pip")

    monkeypatch.setattr(installer, "create", failing)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["reason"]) == (1, "install_failed")
    assert not (tmp_path / "home" / "current").is_symlink()
    assert not (tmp_path / "bin" / "pdd").exists()


def test_current_that_is_not_a_link_is_refused_before_writing(installer, capsys, tmp_path):
    (tmp_path / "home" / "current").mkdir(parents=True)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["reason"]) == (1, "current_not_link")
    assert sorted(p.name for p in (tmp_path / "home").iterdir()) == ["current"]
