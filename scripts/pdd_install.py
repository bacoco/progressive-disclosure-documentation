import argparse
import base64
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = "https://github.com/bacoco/progressive-disclosure-documentation.git"
VERSION_CALL = "import sys; sys.exit(sys.version_info < (3, 11))"
PACKAGES = ("pdd", "pdd_mcp")
PROBE = {
    "id": "pdd-install-probe",
    "author": {"kind": "ai", "name": "pdd_install"},
    "state": "proposed",
    "title": "pdd-install-probe",
    "problem": "pdd-install-probe",
    "options": [{"title": "pdd-install-probe", "chosen": False, "reason": "pdd-install-probe"}],
    "sole_constraint": "pdd-install-probe",
    "before": "pdd-install-probe",
    "after_expected": "pdd-install-probe",
    "consequences": "pdd-install-probe",
}


class Refused(Exception):
    def __init__(self, reason, path):
        super().__init__(reason)
        self.reason = reason
        self.path = path


def arguments(argv):
    parser = argparse.ArgumentParser(prog="pdd_install")
    parser.add_argument("--commit", default="")
    parser.add_argument("--rule-sha256", default="")
    parser.add_argument("--restore-command", action="store_true")
    parser.add_argument("--home", type=Path, default=Path.home() / ".local" / "share" / "pdd-pilote")
    parser.add_argument("--bin", type=Path, default=Path.home() / ".local" / "bin")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--repository", default=REPOSITORY)
    return parser.parse_args(argv)


def create(python, dest, requirement):
    subprocess.run([python, "-m", "venv", str(dest)], check=True)
    subprocess.run(
        [str(dest / "bin" / "python"), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", requirement],
        check=True,
    )


def file_digest(path):
    digest = hashlib.sha256(path.read_bytes()).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def distribution(dest):
    found = sorted(dest.glob("lib/python*/site-packages/pdd-*.dist-info"))
    if len(found) != 1:
        raise Refused("distribution_unreadable", dest)
    return found[0]


def recorded(info):
    try:
        rows = list(csv.reader((info / "RECORD").read_text(encoding="utf-8").splitlines()))
    except (OSError, ValueError):
        raise Refused("distribution_unreadable", info)
    hashes = {}
    for row in rows:
        if len(row) >= 2 and row[1]:
            hashes[os.path.join(str(info.parent), row[0])] = row[1]
    return hashes


def identity(path):
    status = os.stat(str(path))
    return status.st_dev, status.st_ino


def check_environment(dest, commit, repository, rule):
    if dest.is_symlink() or not dest.is_dir():
        raise Refused("not_a_folder", dest)
    info = distribution(dest)
    try:
        origin = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("distribution_unreadable", info)
    if not isinstance(origin, dict) or not isinstance(origin.get("vcs_info"), dict):
        raise Refused("distribution_unreadable", info)
    if origin.get("url") != repository or origin.get("vcs_info", {}).get("commit_id") != commit:
        raise Refused("origin_differs", info)
    hashes = recorded(info)
    seen = set()
    for path, digest in hashes.items():
        if not os.path.isfile(path) or file_digest(Path(path)) != digest:
            raise Refused("files_differ", path)
        seen.add(identity(path))
    executable = dest / "bin" / "pdd"
    for path in [executable] + [p for top in PACKAGES for p in sorted((info.parent / top).rglob("*"))]:
        if path.is_file() and "__pycache__" not in path.parts and identity(path) not in seen:
            raise Refused("files_unrecorded", path)
    if output(executable, ["rule", "--sha256"]) != rule:
        raise Refused("rule_differs", executable)
    if (info.parent / "pdd" / "resources" / "decisions.json").is_file():
        if not journal_works(executable):
            raise Refused("journal_failed", executable)
        return "verified"
    return "absent"


def journal_works(executable):
    with tempfile.TemporaryDirectory() as root:
        if output(executable, ["decision", "record", json.dumps(PROBE), "--repo", root]) is None:
            return False
        read = output(executable, ["decision", "get", json.dumps({"id": PROBE["id"]}), "--repo", root])
        stored = Path(root) / "docs" / "decisions" / PROBE["id"] / "0001.json"
        try:
            content = json.loads(read)["revisions"][0]["content"]
        except (TypeError, ValueError, KeyError, IndexError):
            return False
        return stored.is_file() and content.get("title") == PROBE["title"]


def output(executable, arguments):
    if not executable.is_file() or not os.access(str(executable), os.X_OK):
        return None
    try:
        result = subprocess.run(
            [str(executable)] + arguments,
            capture_output=True,
            text=True,
            env=probe_environment(),
        )
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def probe_environment():
    kept = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON") and key != "__PYVENV_LAUNCHER__"}
    kept.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    return kept


def pdd_environment(raw):
    if not os.path.isfile(raw):
        return False
    target = Path(os.path.realpath(raw))
    found = sorted(target.parent.parent.glob("lib/python*/site-packages/pdd-*.dist-info"))
    if target.name != "pdd" or len(found) != 1:
        return False
    try:
        hashes = recorded(found[0])
    except Refused:
        return False
    listed = [digest for path, digest in hashes.items() if os.path.isfile(path) and identity(path) == identity(raw)]
    return len(listed) == 1 and file_digest(Path(raw)) == listed[0]


def command_plan(command, target, record):
    if command.is_symlink() and os.readlink(command) == str(target):
        return "linked", None
    if command.is_symlink() and pdd_environment(str(command)):
        former = os.readlink(command)
        if record.exists() and record.read_text(encoding="utf-8").rstrip("\n") != former:
            raise Refused("command_changed", command)
        return "take", former
    if command.is_symlink() or command.exists():
        return "foreign", None
    return "create", None


def restore(args):
    command = args.bin / "pdd"
    record = args.home / "previous-pdd"
    target = args.home / "current" / "bin" / "pdd"
    if not (command.is_symlink() and os.readlink(command) == str(target)):
        raise Refused("command_not_ours", command)
    if not record.is_file():
        raise Refused("no_previous_command", record)
    former = record.read_text(encoding="utf-8").rstrip("\n")
    former_path = Path(os.path.join(str(command.parent), former))
    if not pdd_environment(str(former_path)) or output(former_path, ["--help"]) is None:
        raise Refused("previous_command_unusable", former_path)
    point(command, former)
    return {"status": "restored", "command": {"path": str(command), "state": "restored", "target": former}}


def point(link, target):
    temporary = link.parent / (".{0}.{1}".format(link.name, os.getpid()))
    try:
        os.symlink(target, temporary)
    except FileExistsError:
        raise Refused("temporary_link_exists", temporary)
    os.replace(temporary, link)


def switch(current, name, previous, command, target, plan, former, record):
    if command_plan(command, target, record) != (plan, former):
        raise Refused("command_changed", command)
    if previous != name:
        point(current, name)
    try:
        if plan == "take":
            if not record.exists():
                record.write_text(former, encoding="utf-8")
            point(command, str(target))
        elif plan == "create":
            command.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(str(target), command)
    except (OSError, Refused) as error:
        if previous != name:
            if previous is None:
                os.unlink(current)
            else:
                point(current, previous)
        if isinstance(error, Refused):
            raise
        raise Refused("link_failed", command)


def install(args):
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit) or not re.fullmatch(r"[0-9a-f]{64}", args.rule_sha256):
        raise Refused("invalid_arguments", args.home)
    name = args.commit[:8]
    dest = args.home / name
    current = args.home / "current"
    if current.exists() and not current.is_symlink():
        raise Refused("current_not_link", current)
    command = args.bin / "pdd"
    target = current / "bin" / "pdd"
    record = args.home / "previous-pdd"
    plan, former = command_plan(command, target, record)
    status = "unchanged"
    if dest.exists() or dest.is_symlink():
        journal = check_environment(dest, args.commit, args.repository, args.rule_sha256)
    else:
        if subprocess.run([args.python, "-c", VERSION_CALL]).returncode != 0:
            raise Refused("python_too_old", Path(args.python))
        args.home.mkdir(parents=True, exist_ok=True)
        try:
            physical = Path(os.path.realpath(str(args.home)), name)
            create(args.python, physical, "pdd @ git+{0}@{1}".format(args.repository, args.commit))
        except (OSError, subprocess.CalledProcessError):
            raise Refused("install_failed", dest)
        journal = check_environment(dest, args.commit, args.repository, args.rule_sha256)
        status = "installed"
    previous = os.readlink(current) if current.is_symlink() else None
    switch(current, name, previous, command, target, plan, former, record)
    if status == "unchanged" and (previous != name or plan in ("take", "create")):
        status = "activated"
    command_state = "foreign" if plan == "foreign" else "linked"
    return {
        "status": status,
        "commit": args.commit,
        "environment": str(dest),
        "current": name,
        "previous": previous,
        "rule_sha256": args.rule_sha256,
        "journal": journal,
        "command": {"path": str(command), "state": command_state, "target": str(target), "replaced": former},
    }


def main(argv=None):
    args = arguments(argv)
    args.home = Path(os.getcwd(), args.home)
    args.bin = Path(os.getcwd(), args.bin)
    try:
        result = restore(args) if args.restore_command else install(args)
    except Refused as refusal:
        print(json.dumps({"status": "refused", "reason": refusal.reason, "path": str(refusal.path)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 3 if result["command"]["state"] == "foreign" else 0


if __name__ == "__main__":
    sys.exit(main())
