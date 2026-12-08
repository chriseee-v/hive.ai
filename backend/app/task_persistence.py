"""Durable task state for Hivedeck.

Task events and task snapshots are written to disk so a backend restart does
not erase what an agent did (durable execution / observability).

Layout under the admin data dir:
  task_events/<task_id>.jsonl   append-only event log, trimmed when large
  tasks/<task_id>.json         latest task snapshot
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import store

KEEP_EVENT_LINES = 500
TRIM_AT_LINES = 1500


def _task_id(value: str) -> str:
    # Task ids are UUIDs; never allow path traversal from an id.
    return Path(str(value or "")).name[:120] or "unknown"


def _events_dir() -> Path:
    folder = store.data_dir() / "task_events"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _tasks_dir() -> Path:
    folder = store.data_dir() / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def append_event(row: dict[str, Any]) -> None:
    task_id = _task_id(row.get("task_id", ""))
    path = _events_dir() / f"{task_id}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    try:
        if path.stat().st_size > 2_000_000:
            lines = path.read_text(encoding="utf-8").splitlines()
            if len(lines) > TRIM_AT_LINES:
                path.write_text("\n".join(lines[-KEEP_EVENT_LINES:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def load_events(task_id: str) -> list[dict[str, Any]]:
    path = _events_dir() / f"{_task_id(task_id)}.jsonl"
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    except OSError:
        return []
    return rows


def save_task(snapshot: dict[str, Any]) -> None:
    task_id = _task_id(snapshot.get("id", ""))
    if task_id == "unknown":
        return
    path = _tasks_dir() / f"{task_id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_tasks(limit: int = 300) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in _tasks_dir().glob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(row, dict) and row.get("id"):
            rows.append(row)
    rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return rows[:limit]
