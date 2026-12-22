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
LAUNCHER = "#!{0}\nfrom pdd.cli import main\nraise SystemExit(main())\n"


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
    (dest / "bin" / "pdd").write_text(LAUNCHER.format(dest / "bin" / "python"), encoding="utf-8")
    (dest / "bin" / "pdd").chmod(0o755)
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


def test_changed_former_command_is_refused_before_any_link_moves(installer, capsys, tmp_path):
    first_tool = tmp_path / "uv" / "tools" / "pdd"
    second_tool = tmp_path / "pipx" / "venvs" / "pdd"
    fake_create(sys.executable, first_tool, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    fake_create(sys.executable, second_tool, "pdd @ git+https://example.invalid/old.git@" + "d" * 40)
    (tmp_path / "bin").mkdir()
    os.symlink(first_tool / "bin" / "pdd", tmp_path / "bin" / "pdd")
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--restore-command")
    (tmp_path / "bin" / "pdd").unlink()
    os.symlink(second_tool / "bin" / "pdd", tmp_path / "bin" / "pdd")
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["status"], result["reason"]) == (1, "refused", "command_changed")
    assert state(tmp_path) == before
    assert os.readlink(tmp_path / "home" / "current") == FIRST[:8]


def test_leftover_temporary_link_is_refused_without_moving_current(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    os.symlink("elsewhere", tmp_path / "home" / ".current.{0}".format(os.getpid()))
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["reason"]) == (1, "temporary_link_exists")
    assert state(tmp_path) == before


def test_command_link_failure_puts_current_back(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST, "--bin", str(tmp_path / "other-bin"))
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin").chmod(0o555)
    try:
        code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    finally:
        (tmp_path / "bin").chmod(0o755)
    assert (code, result["reason"]) == (1, "link_failed")
    assert os.readlink(tmp_path / "home" / "current") == FIRST[:8]
    assert list((tmp_path / "bin").iterdir()) == []


def test_activation_refuses_a_command_that_cannot_run(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    (tmp_path / "home" / SECOND[:8] / "bin" / "pdd").chmod(0o644)
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["reason"]) == (1, "rule_differs")
    assert state(tmp_path) == before
    assert os.readlink(tmp_path / "home" / "current") == FIRST[:8]


def test_restore_refuses_a_former_command_that_is_gone(installer, capsys, tmp_path):
    former = tmp_path / "uv" / "tools" / "pdd"
    fake_create(sys.executable, former, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (tmp_path / "bin").mkdir()
    os.symlink(os.path.relpath(former / "bin" / "pdd", tmp_path / "bin"), tmp_path / "bin" / "pdd")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"]) == (0, "linked")
    former.rename(tmp_path / "uv" / "tools" / "moved")
    before = state(tmp_path / "bin")
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["reason"]) == (1, "previous_command_unusable")
    assert state(tmp_path / "bin") == before


def site_of(dest):
    return next(dest.glob("lib/python*/site-packages"))


def add_file(dest, relative, content):
    site = site_of(dest)
    path = site / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    record = site / "pdd-0.3.4.dist-info" / "RECORD"
    record.write_text(record.read_text(encoding="utf-8") + record_line(site, path) + "\n", encoding="utf-8")


def test_relative_home_and_bin_give_a_working_command(installer, capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = installer.main(["--home", "home", "--bin", "bin", "--rule-sha256", RULE, "--commit", FIRST])
    capsys.readouterr()
    assert code == 0
    assert os.path.isabs(os.readlink(tmp_path / "bin" / "pdd"))
    done = subprocess.run([str(tmp_path / "bin" / "pdd")], capture_output=True, text=True, cwd=str(tmp_path.parent))
    assert done.stdout.strip() == RULE


def test_package_file_missing_from_record_is_refused(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    record = site_of(tmp_path / "home" / SECOND[:8]) / "pdd-0.3.4.dist-info" / "RECORD"
    record.write_text("".join(line for line in record.read_text(encoding="utf-8").splitlines(True) if "cli.py" not in line), encoding="utf-8")
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["reason"]) == (1, "files_unrecorded")
    assert state(tmp_path) == before


def test_journal_that_does_not_store_a_decision_is_refused(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    add_file(tmp_path / "home" / SECOND[:8], "pdd/resources/decisions.json", "{}")
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["reason"]) == (1, "journal_failed")
    assert state(tmp_path) == before


def test_launcher_not_listed_by_pdd_is_left_alone(installer, capsys, tmp_path):
    venv = tmp_path / "venv"
    fake_create(sys.executable, venv, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (venv / "tools").mkdir()
    (venv / "tools" / "pdd").write_text(LAUNCHER.format(venv / "bin" / "python"), encoding="utf-8")
    (venv / "tools" / "pdd").chmod(0o755)
    (tmp_path / "bin").mkdir()
    os.symlink(venv / "tools" / "pdd", tmp_path / "bin" / "pdd")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"]) == (3, "foreign")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(venv / "tools" / "pdd")


def test_probe_ignores_the_callers_python_path(installer, capsys, tmp_path, monkeypatch):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    other = "9" * 64
    shadow = tmp_path / "shadow" / "pdd"
    shadow.mkdir(parents=True)
    (shadow / "__init__.py").write_text("", encoding="utf-8")
    (shadow / "cli.py").write_text(CLI.format(other), encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(shadow.parent))
    before = state(tmp_path / "home")
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND, "--rule-sha256", other)
    assert (code, result["reason"]) == (1, "rule_differs")
    assert state(tmp_path / "home") == before


def test_link_through_a_linked_folder_is_judged_by_its_real_target(installer, capsys, tmp_path):
    venv = tmp_path / "venv"
    fake_create(sys.executable, venv, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (tmp_path / "other" / "sub").mkdir(parents=True)
    (tmp_path / "other" / "pdd").write_text("other", encoding="utf-8")
    os.symlink(tmp_path / "other" / "sub", venv / "bin" / "alias")
    (tmp_path / "bin").mkdir()
    os.symlink(str(venv / "bin" / "alias") + "/../pdd", tmp_path / "bin" / "pdd")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"]) == (3, "foreign")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(venv / "bin" / "alias") + "/../pdd"


def test_restore_judges_the_former_target_by_its_real_path(installer, capsys, tmp_path):
    venv = tmp_path / "venv"
    fake_create(sys.executable, venv, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (tmp_path / "bin").mkdir()
    os.symlink(venv / "bin" / "pdd", tmp_path / "bin" / "pdd")
    run(installer, capsys, tmp_path, "--commit", FIRST)
    (tmp_path / "other" / "sub").mkdir(parents=True)
    (tmp_path / "other" / "pdd").write_text("other", encoding="utf-8")
    os.symlink(tmp_path / "other" / "sub", venv / "bin" / "alias")
    (tmp_path / "home" / "previous-pdd").write_text(str(venv / "bin" / "alias") + "/../pdd", encoding="utf-8")
    before = state(tmp_path / "bin")
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["reason"]) == (1, "previous_command_unusable")
    assert state(tmp_path / "bin") == before


def test_command_changed_during_installation_moves_nothing(installer, capsys, tmp_path, monkeypatch):
    first_tool = tmp_path / "uv" / "tools" / "pdd"
    second_tool = tmp_path / "pipx" / "venvs" / "pdd"
    fake_create(sys.executable, first_tool, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    fake_create(sys.executable, second_tool, "pdd @ git+https://example.invalid/old.git@" + "d" * 40)
    (tmp_path / "bin").mkdir()
    os.symlink(first_tool / "bin" / "pdd", tmp_path / "bin" / "pdd")

    def racing(python, dest, requirement):
        fake_create(python, dest, requirement)
        (tmp_path / "bin" / "pdd").unlink()
        os.symlink(second_tool / "bin" / "pdd", tmp_path / "bin" / "pdd")

    monkeypatch.setattr(installer, "create", racing)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["reason"]) == (1, "command_changed")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(second_tool / "bin" / "pdd")
    assert not (tmp_path / "home" / "current").is_symlink()
    assert not (tmp_path / "home" / "previous-pdd").exists()


def former_through_a_folder(tmp_path):
    venv = tmp_path / "venv"
    fake_create(sys.executable, venv, "pdd @ git+https://example.invalid/old.git@" + "c" * 40)
    (venv / "bin" / "ordinary").mkdir()
    (tmp_path / "bin").mkdir()
    raw = os.path.relpath(venv / "bin", tmp_path / "bin") + "/ordinary/../pdd"
    os.symlink(raw, tmp_path / "bin" / "pdd")
    return venv, raw


def test_restore_keeps_the_command_when_a_folder_before_dotdot_is_gone(installer, capsys, tmp_path):
    venv, raw = former_through_a_folder(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["replaced"]) == (0, raw)
    (venv / "bin" / "ordinary").rename(venv / "bin" / "moved")
    before = state(tmp_path / "bin")
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["reason"]) == (1, "previous_command_unusable")
    assert state(tmp_path / "bin") == before


def test_restore_gives_back_a_raw_path_that_still_works(installer, capsys, tmp_path):
    venv, raw = former_through_a_folder(tmp_path)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    code, result = run(installer, capsys, tmp_path, "--restore-command")
    assert (code, result["status"]) == (0, "restored")
    assert os.readlink(tmp_path / "bin" / "pdd") == raw
    done = subprocess.run([str(tmp_path / "bin" / "pdd")], capture_output=True, text=True)
    assert done.stdout.strip() == RULE


def test_takeover_leaves_a_command_whose_raw_path_is_broken(installer, capsys, tmp_path):
    venv, raw = former_through_a_folder(tmp_path)
    (venv / "bin" / "ordinary").rename(venv / "bin" / "moved")
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["command"]["state"]) == (3, "foreign")
    assert os.readlink(tmp_path / "bin" / "pdd") == raw


def test_home_through_an_alias_and_dotdot_is_created_where_the_system_finds_it(installer, capsys, tmp_path):
    (tmp_path / "physical" / "child").mkdir(parents=True)
    os.symlink(tmp_path / "physical" / "child", tmp_path / "alias")
    home = str(tmp_path / "alias") + "/../home"
    argv = ["--home", home, "--bin", str(tmp_path / "bin"), "--rule-sha256", RULE, "--commit", FIRST]
    code = installer.main(argv)
    first = json.loads(capsys.readouterr().out)
    assert (code, first["status"]) == (0, "installed")
    assert (tmp_path / "physical" / "home" / FIRST[:8] / "bin" / "pdd").is_file()
    assert not (tmp_path / "home").exists()
    code = installer.main(argv)
    assert (code, json.loads(capsys.readouterr().out)["status"]) == (0, "unchanged")


@pytest.mark.parametrize("origin", ["[]", '{"url": "x", "vcs_info": null}'])
def test_mistyped_origin_is_refused_as_unreadable(installer, capsys, tmp_path, origin):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    run(installer, capsys, tmp_path, "--commit", SECOND)
    run(installer, capsys, tmp_path, "--commit", FIRST)
    (site_of(tmp_path / "home" / SECOND[:8]) / "pdd-0.3.4.dist-info" / "direct_url.json").write_text(origin, encoding="utf-8")
    before = state(tmp_path)
    code, result = run(installer, capsys, tmp_path, "--commit", SECOND)
    assert (code, result["status"], result["reason"]) == (1, "refused", "distribution_unreadable")
    assert state(tmp_path) == before


def test_recreated_command_is_reported_as_activated(installer, capsys, tmp_path):
    run(installer, capsys, tmp_path, "--commit", FIRST)
    (tmp_path / "bin" / "pdd").unlink()
    code, result = run(installer, capsys, tmp_path, "--commit", FIRST)
    assert (code, result["status"], result["command"]["state"]) == (0, "activated", "linked")
    assert os.readlink(tmp_path / "bin" / "pdd") == str(tmp_path / "home" / "current" / "bin" / "pdd")
