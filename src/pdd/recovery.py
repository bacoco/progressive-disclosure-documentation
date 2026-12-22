from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path

from pdd.resources import message

RECOVERY = Path(".pdd/recovery")
RECEIPT = "expected.json"


def former_name(path: Path) -> str:
    return f"{path.name}.former"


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
    except OSError as error:
        close_folder(made)
        raise ValueError(message("error.recovery.folder", name=recovery, reason=error.strerror)) from error
    return made


def close_folder(made: list[Path]) -> None:
    own = {".gitignore", RECEIPT}
    with suppress(OSError):
        if made and {path.name for path in made[-1].iterdir()} <= own:
            for name in own:
                (made[-1] / name).unlink(missing_ok=True)
            for entry in reversed(made):
                entry.rmdir()


def _differs(path: Path, digests: list[str]) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() not in digests
    except OSError:
        return True


def to_recover(root: Path) -> list[str]:
    if any((root / entry).is_symlink() for entry in (RECOVERY.parent, RECOVERY)):
        return []
    found = []
    for receipt in sorted((root / RECOVERY).glob(f"*/{RECEIPT}")):
        try:
            expected = json.loads(receipt.read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(expected, dict):
            continue
        found += [path for path in sorted(receipt.parent.iterdir())
                  if path.suffix == ".tmp" or path.name in expected and _differs(path, expected[path.name])]
    return [path.relative_to(root).as_posix() for path in found]


def completed(result: dict[str, object], finish: Callable[[], dict[str, object]]) -> dict[str, object]:
    try:
        return {**finish(), **result}
    except (OSError, ValueError) as error:
        if not result["changed"]:
            raise
        return {**result, "error": str(error)}
