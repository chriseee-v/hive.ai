"""Live changes: one row per change another chat makes on a live system.

A chat POSTs /changes/rows with the review token and a small JSON row; a second
POST with the same (project, id) replaces that row, so "in progress" can become
"verified".  The board reads GET /api/changes and shows the rows newest first;
the page is read-only.

Stored as JSON lines in CHANGES_DIR/changes.jsonl (written whole through a temp
file), newest KEEP rows kept.  Only the last DAYS India-time days stay live;
older rows, and any row pushed past KEEP, move to changes-archive.jsonl in the
same folder.  The archive keeps up to ARCHIVE_KEEP rows and downloads as JSON.

The reference implementation used fcntl for cross-process locks.  This Windows
port keeps a process lock and the same write order (archive first, live file
second), which is enough for the single backend process that serves the deck.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from . import store

KEEP = 1000
DAYS = 5
ARCHIVE_KEEP = 20000
IST = timezone(timedelta(hours=5, minutes=30))
MAX_BODY = 8 * 1024
RESULTS = ("verified", "rolled back", "in progress", "failed")
ORIGINS = ("agent", "manual")
LIMITS = {"id": 20, "what": 300, "backup": 80, "check_how": 200, "check_url": 500, "machine": 80}
PROJECT = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")
CTRL = re.compile(r"[\x00-\x1f\x7f]")
_lock = threading.RLock()
_archive_cache: list[Any] = [None, []]


def _dir() -> Path:
    configured = os.getenv("COMMAND_CENTRE_CHANGES_DIR", "").strip()
    folder = Path(configured) if configured else store.data_dir() / "changes"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def path() -> Path:
    return _dir() / "changes.jsonl"


def apath() -> Path:
    return _dir() / "changes-archive.jsonl"


def now() -> float:
    return time.time()


def cutoff() -> float:
    """Rows before this (India-time midnight DAYS-1 days ago) belong in the archive."""
    day = datetime.fromtimestamp(now(), IST).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=DAYS - 1)
    return day.timestamp()


def today() -> str:
    return datetime.fromtimestamp(now(), IST).strftime("%Y-%m-%d")


def _epoch(ts: Any) -> float | None:
    """ISO 8601 with an offset -> seconds, else None."""
    if not isinstance(ts, str) or not 10 <= len(ts) <= 40:
        return None
    value = ts.strip()
    value = value[:-1] + "+00:00" if value[-1:] in ("Z", "z") else value
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.timestamp() if parsed.tzinfo is not None else None


def clean(body: Any) -> tuple[dict[str, Any] | None, str | None]:
    """A posted row checked field by field. Returns (row, None) or (None, error)."""
    if not isinstance(body, dict):
        return None, "send a JSON object"
    row: dict[str, Any] = {}
    project = body.get("project")
    if not isinstance(project, str) or not PROJECT.match(project):
        return None, "project: 1-40 characters, a-z 0-9 and -"
    row["project"] = project
    for key, required in (("id", True), ("what", True), ("backup", False), ("check_how", False)):
        value = body.get(key)
        if value is None or value == "":
            if required:
                return None, f"{key}: required"
            continue
        if not isinstance(value, str):
            return None, f"{key}: must be text"
        value = CTRL.sub(" ", value).strip()
        if required and not value:
            return None, f"{key}: required"
        if len(value) > LIMITS[key]:
            return None, f"{key}: at most {LIMITS[key]} characters"
        if value:
            row[key] = value
    stamp = _epoch(body.get("ts"))
    if stamp is None:
        return None, "ts: ISO 8601 with an offset, e.g. 2026-11-08T02:57:00+05:30"
    row["ts"] = str(body["ts"]).strip()
    row["t"] = stamp
    result = body.get("result")
    if result not in RESULTS:
        return None, "result: one of " + ", ".join(RESULTS)
    row["result"] = result
    url = body.get("check_url")
    if url not in (None, ""):
        if not isinstance(url, str) or len(url) > LIMITS["check_url"] or CTRL.search(url) or " " in url:
            return None, "check_url: an https:// link"
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return None, "check_url: must start with https://"
        row["check_url"] = url
    origin = body.get("origin", "agent")
    if origin not in ORIGINS:
        return None, "origin: one of " + ", ".join(ORIGINS)
    row["origin"] = origin
    machine = body.get("machine")
    if machine not in (None, ""):
        if not isinstance(machine, str) or len(machine) > LIMITS["machine"] or CTRL.search(machine):
            return None, "machine: at most 80 characters"
        row["machine"] = machine.strip()
    return row, None


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("project") and row.get("id"):
            rows.append(row)
    return rows


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle_fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows))
        os.replace(temp_name, path)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise


def _order(row: dict[str, Any]) -> tuple[float, float]:
    return (row.get("t", 0), row.get("at", 0))


def load() -> list[dict[str, Any]]:
    """Every live row (unsorted). A missing file is empty."""
    with _lock:
        return _read(path())


def _locked(change: Callable[[list[dict[str, Any]], list[dict[str, Any]]], tuple[list[dict[str, Any]], list[dict[str, Any]], Any]]) -> Any:
    """Run change(live, archive) under the store lock; write the archive first, then the live file."""
    with _lock:
        live, archive = _read(path()), _read(apath())
        archive_before = list(archive)
        live, archive, out = change(live, archive)
        cut = cutoff()
        live.sort(key=_order)
        move = [row for row in live if row.get("t", 0) < cut]
        live = [row for row in live if row.get("t", 0) >= cut]
        if len(live) > KEEP:
            move += live[:-KEEP]
            live = live[-KEEP:]
        live_keys = {(row["project"], row["id"]) for row in live}
        kept = [row for row in archive if (row["project"], row["id"]) not in live_keys]
        if move:
            moved_keys = {(row["project"], row["id"]) for row in move}
            kept = sorted([row for row in kept if (row["project"], row["id"]) not in moved_keys] + move, key=_order)
        kept = kept[-ARCHIVE_KEEP:]
        if kept != archive_before:
            _write(apath(), kept)
        _write(path(), live)
        return out


def upsert(body: Any) -> tuple[int, dict[str, Any]]:
    """Store one posted row. Returns (code, answer): 201 new, 200 replaced, 400 bad field."""
    row, error = clean(body)
    if error:
        return 400, {"error": error}
    row["at"] = now()
    key = (row["project"], row["id"])

    def change(live: list[dict[str, Any]], archive: list[dict[str, Any]]):
        hit = [item for item in live + archive if (item.get("project"), item.get("id")) == key]
        live = [item for item in live if (item.get("project"), item.get("id")) != key] + [row]
        archive = [item for item in archive if (item.get("project"), item.get("id")) != key]
        return live, archive, 200 if hit else 201

    return _locked(change), {"ok": True}


def settle() -> None:
    """Move rows that have aged past cutoff() to the archive."""
    if path().exists():
        _locked(lambda live, archive: (live, archive, None))


def archived() -> list[dict[str, Any]]:
    """Every archived row, newest first (cached until the file changes)."""
    try:
        stats = apath().stat()
        key = (stats.st_mtime_ns, stats.st_size)
    except OSError:
        return []
    if _archive_cache[0] != key:
        rows = _read(apath())
        _archive_cache[:] = [key, sorted(rows, key=_order, reverse=True)]
    return _archive_cache[1]


KEYS = ("project", "id", "ts", "t", "what", "backup", "result", "check_url", "check_how", "origin", "machine")


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in KEYS if key in row}


def archive_doc() -> dict[str, Any]:
    """The download: every older row, newest first."""
    rows = [_public(row) for row in archived()]
    return {
        "saved": datetime.fromtimestamp(now(), IST).isoformat(timespec="seconds"),
        "before": datetime.fromtimestamp(cutoff(), IST).isoformat(),
        "count": len(rows),
        "rows": rows,
    }


def listing(project: str = "", limit: int = 300) -> dict[str, Any]:
    """What the page shows: the last DAYS days newest first, every project seen, and the archive count."""
    rows = load()
    cut = cutoff()
    if any(row.get("t", 0) < cut for row in rows):
        settle()
        rows = load()
    older = len(archived())
    projects = sorted({str(row["project"]) for row in rows})
    if project:
        rows = [row for row in rows if row["project"] == project]
    rows.sort(key=_order, reverse=True)
    return {
        "rows": [_public(row) for row in rows[: max(1, min(limit, KEEP))]],
        "projects": projects,
        "total": len(rows),
        "older": older,
        "days": DAYS,
        "rev": rev(),
    }


def rev() -> str:
    """Moves whenever a row lands (the live feed carries only this; the page fetches rows when it moves)."""
    try:
        stats = path().stat()
        return f"{stats.st_mtime_ns:x}-{stats.st_size:x}"
    except OSError:
        return ""
