from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pdd.safe_write import write_file


def write_receipt(out_dir: str | Path, name: str, payload: dict[str, Any]) -> Path:
    path = Path(out_dir) / f"{name}.json"
    write_file(path, json.dumps(payload, indent=2).encode("utf-8"))
    return path
