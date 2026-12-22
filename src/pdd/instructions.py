from __future__ import annotations

import os
import re
from collections import deque
from collections.abc import Iterable, Mapping
from pathlib import Path

from pdd.markdown_code import inactive_spans, is_active

MAX_HOPS = 4
_IMPORT = re.compile(rb"(?:^|(?<=\s))@((?:\\ |[^\s\\\x00])+)")


def active_imports(text: bytes) -> list[str]:
    spans = inactive_spans(text)
    return [os.fsdecode(found[1].replace(b"\\ ", b" ")) for found in _IMPORT.finditer(text)
            if is_active(spans, found.start())]


def real(path: str | Path) -> Path:
    return Path(os.path.realpath(path))


def read_instructions(
    entries: Iterable[Path], *, imports: bool, contents: Mapping[Path, bytes] | None = None,
) -> dict[Path, bytes]:
    contents = contents or {}
    found: dict[Path, bytes] = {}
    pending = deque((path, 0) for path in entries)
    while pending:
        path, hops = pending.popleft()
        key = real(path)
        if key in found or not (key in contents or os.path.isfile(key)):
            continue
        text = found[key] = contents[key] if key in contents else key.read_bytes()
        if imports and hops < MAX_HOPS:
            pending.extend((path.parent / os.path.expanduser(name), hops + 1) for name in active_imports(text))
    return found
