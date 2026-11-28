"""Append-only local audit storage for real Command Centre events."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _path() -> Path:
    configured = os.getenv("COMMAND_CENTRE_AUDIT_DB", "").strip()
    path = Path(configured) if configured else Path(__file__).resolve().parents[2] / ".run" / "command-centre-audit.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_path(), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS audit_events (id TEXT PRIMARY KEY, sequence INTEGER, event_type TEXT NOT NULL, task_id TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE INDEX IF NOT EXISTS audit_events_created ON audit_events(created_at DESC)")
    return conn


def append(sequence: int, event_type: str, task_id: str, payload: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO audit_events(id, sequence, event_type, task_id, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), sequence, event_type, task_id, json.dumps(payload, ensure_ascii=False, default=str), datetime.now(timezone.utc).isoformat()),
        )
        conn.execute("DELETE FROM audit_events WHERE id NOT IN (SELECT id FROM audit_events ORDER BY created_at DESC LIMIT 5000)")


def list_events(limit: int = 500, task_id: str | None = None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 5000))
    with _connect() as conn:
        if task_id:
            rows = conn.execute("SELECT * FROM audit_events WHERE task_id = ? ORDER BY created_at DESC LIMIT ?", (task_id, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        result = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
            except json.JSONDecodeError:
                payload = {"raw": row["payload_json"]}
            result.append({"id": row["id"], "sequence": row["sequence"], "type": row["event_type"], "task_id": row["task_id"], "payload": payload, "created_at": row["created_at"]})
        return result
