"""Local JSON stores for the admin surfaces ported from the reference board.

The reference app keeps each feature in a small JSON document under a single
writable folder.  We do the same so a feature can be added, inspected and
backed up without a migration step.  Writes are atomic (temp file + replace).
"""
from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def data_dir() -> Path:
    configured = os.getenv("COMMAND_CENTRE_ADMIN_DIR", "").strip()
    folder = Path(configured) if configured else Path(__file__).resolve().parents[2] / ".run" / "admin"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def read_json(name: str, default: Any) -> Any:
    path = data_dir() / name
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(name: str, value: Any) -> None:
    path = data_dir() / name
    handle_fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temp_name, path)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise
