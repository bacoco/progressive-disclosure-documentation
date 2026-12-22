from __future__ import annotations

import os
import re
from collections import deque
from collections.abc import Iterable, Mapping
from pathlib import Path

from pdd.markdown_code import MarkdownReader

MAX_HOPS = 4
_MARK = b"\xef\xbb\xbf"
_LONE_RETURN = re.compile(rb"\r(?!\n)")
_IMPORT = re.compile(rb"(?:^|(?<=\s))@((?:\\ |[^\s\\\x00])+)")


def _read(text: bytes) -> tuple[int, MarkdownReader]:
    skipped = len(_MARK) if text.startswith(_MARK) else 0
    return skipped, MarkdownReader(_LONE_RETURN.sub(b"\n", text[skipped:])).read()


def active_matches(pattern: re.Pattern[bytes], text: bytes) -> list[tuple[int, re.Match[bytes]]]:
    skipped, reader = _read(text)
    return [(skipped + found.start(), found) for found in pattern.finditer(reader.text)
            if reader.is_active(found.start())]


def headings(text: bytes) -> list[tuple[int, bytes]]:
    skipped, reader = _read(text)
    return [(skipped + start, title) for start, title in reader.headings]


def active_text(text: bytes) -> bytes:
    skipped, reader = _read(text)
    visible = bytearray(text)
    for start, end in reader.spans:
        visible[skipped + start:skipped + end] = b" " * (end - start)
    return bytes(visible)


def active_imports(text: bytes) -> list[str]:
    return [os.fsdecode(found[1].replace(b"\\ ", b" ")) for _, found in active_matches(_IMPORT, text)]


def real(path: str | Path) -> Path:
    return Path(os.path.realpath(path))


def read_instructions(
    entries: Iterable[Path], *, imports: bool, contents: Mapping[Path, bytes] | None = None,
    within: Path | None = None,
) -> dict[Path, bytes]:
    contents = contents or {}
    found: dict[Path, bytes] = {}
    pending = deque((path, 0) for path in entries)
    while pending:
        path, hops = pending.popleft()
        key = real(path)
        if (key in found or within and not key.is_relative_to(within)
                or not (key in contents or os.path.isfile(key))):
            continue
        text = found[key] = contents[key] if key in contents else key.read_bytes()
        if imports and hops < MAX_HOPS:
            pending.extend((path.parent / os.path.expanduser(name), hops + 1) for name in active_imports(text))
    return found
