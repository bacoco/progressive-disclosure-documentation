import argparse
import base64
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPOSITORY = "https://github.com/bacoco/progressive-disclosure-documentation.git"
RULE_CALL = "from pdd.cli import main; raise SystemExit(main())"
VERSION_CALL = "import sys; sys.exit(sys.version_info < (3, 11))"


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


def check_environment(dest, commit, repository, rule):
    if dest.is_symlink() or not dest.is_dir():
        raise Refused("not_a_folder", dest)
    info = distribution(dest)
    try:
        origin = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
        rows = list(csv.reader((info / "RECORD").read_text(encoding="utf-8").splitlines()))
    except (OSError, ValueError):
        raise Refused("distribution_unreadable", info)
    if origin.get("url") != repository or origin.get("vcs_info", {}).get("commit_id") != commit:
        raise Refused("origin_differs", info)
    site = info.parent
    for row in rows:
        if len(row) < 2 or not row[1]:
            continue
        path = Path(os.path.normpath(site / row[0]))
        if not path.is_file() or file_digest(path) != row[1]:
            raise Refused("files_differ", path)
    result = subprocess.run(
        [str(dest / "bin" / "python"), "-I", "-c", RULE_CALL, "rule", "--sha256"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or result.stdout.strip() != rule:
        raise Refused("rule_differs", dest)


def pdd_environment(link):
    target = Path(os.path.normpath(link.parent / os.readlink(link)))
    return target.name == "pdd" and len(list(target.parent.parent.glob("lib/python*/site-packages/pdd-*.dist-info"))) == 1


def claim_command(command, home):
    record = home / "previous-pdd"
    former = os.readlink(command)
    if record.exists():
        if record.read_text(encoding="utf-8").rstrip("\n") != former:
            raise Refused("command_changed", command)
    else:
        record.write_text(former, encoding="utf-8")
    return former


def restore(args):
    command = args.bin / "pdd"
    record = args.home / "previous-pdd"
    target = args.home / "current" / "bin" / "pdd"
    if not (command.is_symlink() and os.readlink(command) == str(target)):
        raise Refused("command_not_ours", command)
    if not record.is_file():
        raise Refused("no_previous_command", record)
    former = record.read_text(encoding="utf-8").rstrip("\n")
    point(command, former)
    return {"status": "restored", "command": {"path": str(command), "state": "restored", "target": former}}


def point(link, target):
    temporary = link.parent / (".{0}.{1}".format(link.name, os.getpid()))
    os.symlink(target, temporary)
    os.replace(temporary, link)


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
    status = "unchanged"
    if dest.exists() or dest.is_symlink():
        check_environment(dest, args.commit, args.repository, args.rule_sha256)
    else:
        if subprocess.run([args.python, "-c", VERSION_CALL]).returncode != 0:
            raise Refused("python_too_old", Path(args.python))
        args.home.mkdir(parents=True, exist_ok=True)
        try:
            create(args.python, dest, "pdd @ git+{0}@{1}".format(args.repository, args.commit))
        except (OSError, subprocess.CalledProcessError):
            raise Refused("install_failed", dest)
        check_environment(dest, args.commit, args.repository, args.rule_sha256)
        status = "installed"
    previous = os.readlink(current) if current.is_symlink() else None
    if previous != name:
        point(current, name)
        if status == "unchanged":
            status = "activated"
    former = None
    if command.is_symlink() and os.readlink(command) == str(target):
        command_state = "linked"
    elif command.is_symlink() and pdd_environment(command):
        former = claim_command(command, args.home)
        point(command, str(target))
        if status == "unchanged":
            status = "activated"
        command_state = "linked"
    elif command.is_symlink() or command.exists():
        command_state = "foreign"
    else:
        args.bin.mkdir(parents=True, exist_ok=True)
        os.symlink(str(target), command)
        command_state = "linked"
    return {
        "status": status,
        "commit": args.commit,
        "environment": str(dest),
        "current": name,
        "previous": previous,
        "rule_sha256": args.rule_sha256,
        "command": {"path": str(command), "state": command_state, "target": str(target), "replaced": former},
    }


def main(argv=None):
    args = arguments(argv)
    try:
        result = restore(args) if args.restore_command else install(args)
    except Refused as refusal:
        print(json.dumps({"status": "refused", "reason": refusal.reason, "path": str(refusal.path)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 3 if result["command"]["state"] == "foreign" else 0


if __name__ == "__main__":
    sys.exit(main())
