from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path

from pdd.resources import message

RECOVERY = Path(".pdd/recovery")
GENERATED = Path(".pdd/recovery-generated")
RECEIPT = "expected.json"
_OWN = {".gitignore", RECEIPT}
_UNRECORDED = re.compile(r".+\.[0-9a-f]{32}")


def open_folder(recovery: Path, contents: Mapping[str, list[bytes | None]]) -> list[Path]:
    made: list[Path] = []
    folder = recovery / uuid.uuid4().hex
    try:
        for entry in (recovery.parent, recovery, folder):
            if entry == folder or not entry.is_dir():
                entry.mkdir()
                made.append(entry)
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
        expected = {name: [hashlib.sha256(text).hexdigest() for text in texts if text is not None]
                    for name, texts in contents.items()}
        (folder / RECEIPT).write_text(json.dumps(expected, indent=2), encoding="utf-8")
        for name in contents:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        close_folder(made)
        raise ValueError(message("error.recovery.folder", name=recovery, reason=error.strerror)) from error
    return made


def close_folder(made: list[Path]) -> None:
    with suppress(OSError):
        if made and all(_folder(path) for path in _kept(made[-1])):
            for path in sorted(made[-1].rglob("*"), reverse=True):
                path.rmdir() if _folder(path) else path.unlink()
            for entry in reversed(made):
                entry.rmdir()


def _folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _kept(folder: Path) -> list[Path]:
    return [path for path in sorted(folder.rglob("*")) if path.relative_to(folder).as_posix() not in _OWN]


def _receipt(folder: Path) -> dict[str, object]:
    try:
        expected = json.loads((folder / RECEIPT).read_bytes())
    except (OSError, ValueError):
        return {}
    return expected if isinstance(expected, dict) else {}


def _differs(path: Path, digests: object) -> bool:
    try:
        return not isinstance(digests, list) or hashlib.sha256(path.read_bytes()).hexdigest() not in digests
    except OSError:
        return True


def _unproven(folder: Path) -> list[Path]:
    expected = _receipt(folder)
    found = []
    for path in _kept(folder):
        digests = expected.get(path.relative_to(folder).as_posix())
        if _folder(path):
            continue
        if path.suffix == ".tmp" or (digests is not None or path.suffix == ".former") and _differs(path, digests):
            found.append(path)
    return found


def to_recover(root: Path, artifacts: Path | None = None) -> list[str]:
    artifacts = root / ".pdd" if artifacts is None else artifacts
    found = []
    for recovery in (artifacts / RECOVERY.name, artifacts / GENERATED.name):
        if artifacts.is_symlink() or not _folder(recovery):
            continue
        for entry in sorted(recovery.iterdir()):
            if _folder(entry):
                found += _unproven(entry)
            elif _UNRECORDED.fullmatch(entry.name):
                found.append(entry)
    return [Path(os.path.relpath(path, root)).as_posix() for path in found]


def prune(recovery: Path, keep: Path) -> None:
    for folder in sorted(recovery.iterdir()) if _folder(recovery) else ():
        if folder == keep or not _folder(folder):
            continue
        expected = _receipt(folder)
        files = [path for path in _kept(folder) if not _folder(path)]
        names = [path.relative_to(folder).as_posix() for path in files]
        if all(not path.is_symlink() and name in expected and not _differs(path, expected[name])
               for path, name in zip(files, names)):
            with suppress(OSError):
                for path in files:
                    path.unlink()
                close_folder([folder])


def completed(result: dict[str, object], finish: Callable[[], dict[str, object]]) -> dict[str, object]:
    try:
        return {**finish(), **result}
    except (OSError, ValueError) as error:
        if not result["changed"]:
            raise
        return {**result, "error": str(error)}
