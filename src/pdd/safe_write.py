from __future__ import annotations

import ctypes
import errno
import os
import shutil
import sys
import time
import uuid
from collections.abc import Mapping
from pathlib import Path

from pdd.resources import message

SETTLE_SECONDS = 0.02
_UNSUPPORTED = {errno.ENOTSUP, errno.EOPNOTSUPP, errno.EINVAL, errno.ENOSYS}


def _native(source: Path, target: Path, *, exchange: bool) -> bool:
    first, second = os.fsencode(source), os.fsencode(target)
    try:
        if sys.platform == "darwin":
            failed = ctypes.CDLL(None, use_errno=True).renamex_np(first, second, 2 if exchange else 4)
        elif sys.platform == "linux":
            failed = ctypes.CDLL(None, use_errno=True).renameat2(-100, first, -100, second, 2 if exchange else 1)
        else:
            return False
    except AttributeError:
        return False
    if failed and (code := ctypes.get_errno()) not in _UNSUPPORTED:
        raise OSError(code, os.strerror(code), str(target))
    return not failed


def _move(source: Path, target: Path) -> None:
    if _native(source, target, exchange=False):
        return
    try:
        os.link(source, target, follow_symlinks=False)
    except FileExistsError:
        raise
    except (OSError, NotImplementedError):
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target)) from None
        os.rename(source, target)
    else:
        os.unlink(source)


def _swap(temporary: Path, path: Path) -> None:
    present = os.path.lexists(temporary), os.path.lexists(path)
    if present == (True, True):
        if not _native(temporary, path, exchange=True):
            aside = _beside(path)
            _move(path, aside)
            try:
                _move(temporary, path)
            except FileExistsError:
                raise _changed([path], [aside]) from None
            except OSError:
                _move(aside, path)
                raise
            _move(aside, temporary)
    elif present == (True, False):
        _move(temporary, path)
    elif present == (False, True):
        _move(path, temporary)


def _beside(path: Path) -> Path:
    return path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")


def read(path: Path) -> bytes | str | None:
    if path.is_symlink():
        return os.readlink(path)
    return path.read_bytes() if path.exists() else None


def _stage(path: Path, content: bytes | None) -> Path:
    temporary = _beside(path)
    if content is None:
        return temporary
    handle = temporary.open("xb")
    try:
        with handle:
            handle.write(content)
        if path.exists():
            shutil.copymode(path, temporary)
    except OSError:
        temporary.unlink()
        raise
    return temporary


def _changed(paths: list[Path], kept: list[Path]) -> ValueError:
    text = message("error.write.changed", names=", ".join(sorted(str(path) for path in paths)))
    return ValueError(text + (message("error.write.kept", names=", ".join(map(str, kept))) if kept else ""))


def _exchange_all(before: Mapping[Path, bytes | None], staged: Mapping[Path, Path]) -> None:
    done: list[Path] = []
    try:
        for path, temporary in staged.items():
            if read(path) != before[path]:
                raise _changed([path], [])
            try:
                _swap(temporary, path)
            except FileExistsError:
                raise _changed([path], []) from None
            done.append(path)
        time.sleep(SETTLE_SECONDS)
        if edited := [path for path, temporary in staged.items() if read(temporary) != before[path]]:
            raise _changed(edited, [])
    except BaseException:
        for path in reversed(done):
            _swap(staged[path], path)
        raise


def replace_files(
    before: Mapping[Path, bytes | None], after: Mapping[Path, bytes | None], *, rewrite: bool = False,
) -> None:
    changed = [path for path in after if rewrite or after[path] != before[path]]
    staged: dict[Path, Path] = {}
    if not changed:
        return
    for path in changed:
        if path.exists() and not os.access(path, os.W_OK):
            raise PermissionError(errno.EACCES, message("error.write.read_only"), str(path))
    expected = after
    try:
        for path in changed:
            staged[path] = _stage(path, after[path])
        _exchange_all(before, staged)
        expected = before
    finally:
        kept = []
        for path, temporary in staged.items():
            if (found := read(temporary)) is not None and found == expected[path]:
                temporary.unlink()
            elif found is not None:
                kept.append(temporary)
        if kept:
            raise _changed(changed, kept)


def _refuse_link(path: Path) -> None:
    if path.is_symlink() and path.parent != Path("/dev"):
        raise ValueError(message("error.write.linked", name=path))


def detach(path: Path) -> None:
    _refuse_link(path)
    if path.is_file() and path.stat().st_nlink > 1:
        content = {path: path.read_bytes()}
        replace_files(content, content, rewrite=True)


def write_file(path: str | Path, content: bytes) -> None:
    target = Path(path)
    _refuse_link(target)
    if target.exists() and not target.is_file() or target.parent == Path("/dev"):
        target.write_bytes(content)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    replace_files({target: read(target)}, {target: content})
