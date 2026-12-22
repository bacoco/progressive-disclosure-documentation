from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path, PurePosixPath

from pdd.decision_format import problem
from pdd.resources import message
from pdd.secret_guard import is_secret_path, masked

try:
    import fcntl
except ImportError:
    fcntl = None

JOURNAL = PurePosixPath("docs/decisions")
_RESERVED = (JOURNAL, PurePosixPath("docs/pdd"), PurePosixPath(".pdd"), PurePosixPath(".git"))
_REVISION = re.compile(r"[0-9]{4,}\.json")


class DecisionError(Exception):
    def __init__(self, code: str, **details: object) -> None:
        super().__init__(code)
        self.code = code
        self.details = details

    def payload(self) -> dict[str, object]:
        return {"error": {"code": self.code, "message": message(f"decision.{self.code}"), "details": self.details}}


def _git(root: Path, *args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return subprocess.run(["git", "-C", root, *args],
                          input=stdin, capture_output=True, env=environment)


def _uses_git(root: Path) -> bool:
    return any((folder / ".git").exists() for folder in (root, *root.parents))


def project_root(repo: str | Path) -> Path:
    try:
        root = Path(repo).resolve(strict=True)
    except OSError:
        raise DecisionError("invalid_repository") from None
    if not root.is_dir():
        raise DecisionError("invalid_repository")
    if _uses_git(root):
        found = _git(root, "rev-parse", "--show-toplevel")
        if found.returncode or Path(os.fsdecode(found.stdout.removesuffix(b"\n"))).resolve() != root:
            raise DecisionError("invalid_repository")
    return root


def base_commit(root: Path) -> str | None:
    if not _uses_git(root):
        return None
    found = _git(root, "rev-parse", "--quiet", "--verify", "HEAD")
    return None if found.returncode else found.stdout.decode().strip()


def require_versionable(root: Path, paths: list[str]) -> None:
    if not _uses_git(root):
        return
    found = _git(root, "check-ignore", "-z", "--stdin", stdin=b"\0".join(map(os.fsencode, paths)) + b"\0")
    if found.returncode == 0:
        raise DecisionError("not_versionable")
    if found.returncode != 1:
        raise DecisionError("io_error", reason="git check-ignore")


def tracked_versions(root: Path) -> dict[str, set[int]]:
    if not _uses_git(root):
        return {}
    listings = [_git(root, "ls-files", "-z", "--", str(JOURNAL))]
    if base_commit(root):
        listings.append(_git(root, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", f"{JOURNAL}/"))
    if any(found.returncode for found in listings):
        raise DecisionError("io_error", reason="git journal files")
    versions: dict[str, set[int]] = {}
    for name in b"".join(found.stdout for found in listings).split(b"\0"):
        path = PurePosixPath(os.fsdecode(name))
        if path.parent.parent == JOURNAL and _REVISION.fullmatch(path.name):
            versions.setdefault(path.parent.name, set()).add(int(path.stem))
    return versions


def require_unused(root: Path, identifier: str, version: int) -> None:
    relative = JOURNAL / identifier / f"{version:04d}.json"
    if base_commit(root) is None or os.path.lexists(_plain(root, relative)):
        return
    found = _git(root, "log", "-1", "--full-history", "--format=%H", "HEAD", "--", str(relative))
    if found.returncode:
        raise DecisionError("io_error", reason="git log")
    if found.stdout:
        raise DecisionError("missing_revision", id=identifier, versions=[version])


def _plain(root: Path, relative: PurePosixPath) -> Path:
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise DecisionError("invalid_path")
    return path


def _premise(root: Path, name: str) -> Path:
    relative = PurePosixPath(name)
    folded = PurePosixPath(name.casefold())
    if (relative.is_absolute() or ".." in relative.parts or relative.as_posix() != name or "\\" in name
            or not name.isprintable() or any(folded.is_relative_to(folder) for folder in _RESERVED)
            or is_secret_path(folded)):
        raise DecisionError("invalid_path")
    path = _plain(root, relative)
    if not path.is_file():
        raise DecisionError("invalid_path")
    return path


def fingerprint(root: Path, name: str) -> str:
    return hashlib.sha256(_premise(root, name).read_bytes()).hexdigest()


def premise_state(root: Path, name: str, expected: str) -> str:
    try:
        return "unchanged" if fingerprint(root, name) == expected else "changed"
    except (DecisionError, OSError):
        return "missing"


def _revisions(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    try:
        names = [path for path in folder.iterdir() if _REVISION.fullmatch(path.name)]
    except OSError:
        raise DecisionError("invalid_history") from None
    return sorted(names, key=lambda path: int(path.stem))


def exists(root: Path, identifier: str) -> bool:
    return bool(_revisions(_plain(root, JOURNAL / identifier)))


def _is_history(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(_revisions(path))
    except DecisionError:
        return True


def identifiers(root: Path, tracked: dict[str, set[int]]) -> list[str]:
    journal = _plain(root, JOURNAL)
    found = [path.name for path in journal.iterdir() if _is_history(path)] if journal.is_dir() else []
    return sorted({*found, *tracked})


def require_present(root: Path, identifier: str, tracked: dict[str, set[int]]) -> None:
    present = {int(path.stem) for path in _revisions(_plain(root, JOURNAL / identifier))}
    if missing := tracked.get(identifier, set()) - present:
        raise DecisionError("missing_revision", id=identifier, versions=sorted(missing))


def load(root: Path, identifier: str, tracked: dict[str, set[int]] | None = None) -> list[dict]:
    require_present(root, identifier, tracked_versions(root) if tracked is None else tracked)
    paths = _revisions(_plain(root, JOURNAL / identifier))
    if not paths:
        raise DecisionError("not_found")
    revisions = []
    for version, path in enumerate(paths, 1):
        try:
            revision = None if path.is_symlink() else json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            revision = None
        if path.name != f"{version:04d}.json" or problem(revision, identifier, version):
            raise DecisionError("invalid_history")
        revisions.append(masked(revision))
    return revisions


@contextmanager
def replacement_lock(root: Path) -> Iterator[None]:
    if fcntl is None:
        raise DecisionError("lock_unavailable")
    handle = os.open(_plain(root, JOURNAL), os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def publish(root: Path, revision: dict) -> str:
    relative = JOURNAL / revision["id"] / f"{revision['version']:04d}.json"
    target = _plain(root, relative)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        raise DecisionError("invalid_path") from None
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        handle = temporary.open("x", encoding="utf-8", newline="\n")
    except FileExistsError as error:
        raise DecisionError("io_error", reason=error.strerror) from None
    try:
        with handle:
            handle.write(json.dumps(revision, indent=2, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, target)
    finally:
        with suppress(OSError):
            temporary.unlink()
    return relative.as_posix()
