from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from pdd.safe_write import detach


def fill_index(conn: sqlite3.Connection, documents: Iterable[tuple[str, str]]) -> int:
    conn.executescript(
        """
        DROP TABLE IF EXISTS docs;
        DROP TABLE IF EXISTS docs_fts;
        CREATE TABLE docs(id INTEGER PRIMARY KEY, path TEXT NOT NULL, content TEXT NOT NULL);
        CREATE VIRTUAL TABLE docs_fts USING fts5(path, content, content='docs', content_rowid='id');
        """
    )
    count = 0
    for path, content in documents:
        cur = conn.execute("INSERT INTO docs(path, content) VALUES (?, ?)", (path, content))
        conn.execute(
            "INSERT INTO docs_fts(rowid, path, content) VALUES (?, ?, ?)",
            (cur.lastrowid, path, content),
        )
        count += 1
    conn.commit()
    return count


def build_index(docs_dir: str | Path, out_path: str | Path) -> dict[str, object]:
    docs_root = Path(docs_dir)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    detach(target)
    conn = sqlite3.connect(target)
    try:
        count = fill_index(conn, (
            (path.relative_to(docs_root).as_posix(), path.read_text(encoding="utf-8", errors="replace"))
            for path in sorted(docs_root.rglob("*.md"))
        ))
        return {"schema": "pdd.index.v1", "path": str(target), "documents": count}
    finally:
        conn.close()
