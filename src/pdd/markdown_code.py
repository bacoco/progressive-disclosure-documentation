from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict

_FENCE = re.compile(rb"(`{3,})[^`\n]*(?:\n|\Z)|(~{3,})")
_HEADING = re.compile(rb"#{1,6}(?:[ \t\r\n]|\Z)")
_RULER = re.compile(rb"([-*_])(?:[ \t]*\1){2,}[ \t\r]*(?:\n|\Z)")
_UNDERLINE = re.compile(rb"(?:=+|-+)[ \t\r]*(?:\n|\Z)")
_ITEM = re.compile(rb"(?:[-*+]|([0-9]{1,9})[.)])(?=[ \t\r\n]|\Z)")
_INLINE = re.compile(rb"\\.|<!--(?:-?>)?|`+", re.S)
_TICKS = re.compile(rb"`+")
_QUOTE, _LIST = "quote", "list"


class _Line:
    def __init__(self, text: bytes, start: int, end: int) -> None:
        self.text, self.start, self.position, self.end = text, start, start, end
        self.column = 0

    def indentation(self) -> tuple[int, int]:
        position, column = self.position, self.column
        while position < self.end and self.text[position] in b" \t\r":
            column += 4 - column % 4 if self.text[position] == 9 else 1
            position += 1
        return position, column - self.column

    def blank(self) -> bool:
        return self.indentation()[0] == self.end

    def skip(self, columns: int) -> None:
        target = self.column + columns
        while self.column < target and self.position < self.end and self.text[self.position] in b" \t\r":
            stop = self.column + (4 - self.column % 4 if self.text[self.position] == 9 else 1)
            self.column = min(stop, target)
            self.position += stop <= target


class MarkdownReader:
    def __init__(self, text: bytes) -> None:
        self.text = text
        self.spans: list[tuple[int, int]] = []
        self.headings: list[tuple[int, bytes]] = []
        self.containers: list[list] = []
        self.leaf: object = None
        self.paragraph: list[tuple[int, int]] = []

    def _inline(self, pieces: list[tuple[int, int]]) -> None:
        joined = b"\n".join(self.text[start:end] for start, end in pieces)
        starts, offset = [], 0
        for start, end in pieces:
            starts.append(offset)
            offset += end - start + 1

        def absolute(position: int) -> int:
            index = bisect_right(starts, position) - 1
            return pieces[index][0] + position - starts[index]

        runs = defaultdict(list)
        for run in _TICKS.finditer(joined):
            runs[len(run[0])].append(run.start())
        cursor = 0
        while token := _INLINE.search(joined, cursor):
            cursor = token.end()
            if token[0] == b"<!--":
                closing = joined.find(b"-->", cursor)
                cursor = len(joined) if closing < 0 else closing + 3
            elif token[0].startswith(b"`"):
                same = runs[len(token[0])]
                index = bisect_right(same, token.start())
                if index == len(same):
                    continue
                cursor = same[index] + len(token[0])
            else:
                continue
            self.spans.append((absolute(token.start()), absolute(cursor - 1) + 1))

    def _finish(self) -> None:
        if self.paragraph:
            self._inline(self.paragraph)
        self.paragraph, self.leaf = [], None

    def _enter(self, line: _Line) -> int:
        for index, container in enumerate(self.containers):
            position, indent = line.indentation()
            if container[0] == _QUOTE:
                if indent > 3 or self.text[position:position + 1] != b">" or position == line.end:
                    return index
                line.skip(indent)
                line.position, line.column = position + 1, line.column + 1
                line.skip(1)
            elif position == line.end:
                if container[2]:
                    return index
            elif indent < container[1]:
                return index
            else:
                line.skip(container[1])
                container[2] = False
        return len(self.containers)

    def _continue(self, line: _Line) -> bool:
        position, indent = line.indentation()
        if self.leaf == "comment":
            self.spans.append((line.start, line.end))
            if b"-->" in self.text[line.position:line.end]:
                self.leaf = None
            return True
        if isinstance(self.leaf, bytes):
            self.spans.append((line.start, line.end))
            run = self.text[position:line.end].rstrip()
            if indent < 4 and run and run.startswith(self.leaf) and not run.strip(self.leaf[:1]):
                self.leaf = None
            return True
        return False

    def _open(self, line: _Line, matched: int) -> tuple[bool, bool]:
        whole, opened = matched == len(self.containers), False
        while True:
            position, indent = line.indentation()
            if position == line.end or indent > 3:
                return whole, opened
            interrupts = whole and not opened and self.leaf == "paragraph"
            item = _ITEM.match(self.text, position)
            if self.text[position:position + 1] == b">":
                container = [_QUOTE, 0, False]
                width = 1
            elif item and not _RULER.match(self.text, position):
                empty = not self.text[item.end():line.end].strip()
                if interrupts and (empty or item[1] and int(item[1]) != 1):
                    return whole, opened
                width = len(item[0])
                container = [_LIST, indent + width, empty]
            else:
                return whole, opened
            self._finish()
            if not opened:
                del self.containers[matched:]
            line.skip(indent)
            line.position, line.column, opened = position + width, line.column + width, True
            if container[0] == _LIST:
                spaces = line.indentation()[1]
                spaces = 1 if container[2] or spaces > 4 else spaces
                container[1] += spaces
                line.skip(spaces)
            else:
                line.skip(1)
            self.containers.append(container)

    def _place(self, line: _Line, matched: int, whole: bool, opened: bool) -> None:
        position, indent = line.indentation()
        following = self.leaf == "paragraph" and not opened
        rest = (position, line.end)
        fence = _FENCE.match(self.text, position) if indent < 4 else None
        comment = indent < 4 and self.text.startswith(b"<!--", position)
        heading = indent < 4 and _HEADING.match(self.text, position)
        underline = indent < 4 and following and whole and _UNDERLINE.match(self.text, position)
        ruler = underline or indent < 4 and _RULER.match(self.text, position)
        blank = position == line.end
        if following and not (blank or fence or comment or heading or ruler):
            self.paragraph.append(rest)
            return
        if underline:
            title = b"\n".join(self.text[start:end] for start, end in self.paragraph)
            self.headings.append((self.text.rfind(b"\n", 0, self.paragraph[0][0]) + 1, title))
        self._finish()
        if not opened:
            del self.containers[matched:]
        if blank or ruler:
            return
        if heading:
            self.headings.append((line.start, self.text[position:line.end]))
            self._inline([rest])
        elif fence or comment or indent > 3:
            self.spans.append((line.start, line.end))
            if fence:
                self.leaf = fence[1] or fence[2]
            elif comment and b"-->" not in self.text[position:line.end]:
                self.leaf = "comment"
        else:
            self.leaf, self.paragraph = "paragraph", [rest]

    def read(self) -> MarkdownReader:
        start = 0
        while start < len(self.text):
            end = self.text.find(b"\n", start)
            end = len(self.text) if end < 0 else end
            line = _Line(self.text, start, end)
            matched = self._enter(line)
            if matched < len(self.containers) and self.leaf != "paragraph":
                self.leaf = None
            if not self._continue(line):
                self._place(line, matched, *self._open(line, matched))
            start = end + 1
        self._finish()
        self.spans.sort()
        return self

    def is_active(self, position: int) -> bool:
        index = bisect_right(self.spans, (position, float("inf"))) - 1
        return index < 0 or position >= self.spans[index][1]
