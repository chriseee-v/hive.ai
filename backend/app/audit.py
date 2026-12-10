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
    # One row per meaningful user/device action. Deliberately excludes clicks,
    # polling and page renders; a "view" row is written at most once per page
    # per device per half hour. Never stores prompts, chat text or secrets.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS audit_actions ("
        "id TEXT PRIMARY KEY, category TEXT NOT NULL, action TEXT NOT NULL, "
        "tenant_id TEXT NOT NULL, user_id TEXT, user_email TEXT, role TEXT, "
        "target TEXT, detail_json TEXT, outcome TEXT, ip TEXT, user_agent TEXT, "
        "source TEXT, created_at TEXT NOT NULL)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS audit_actions_tenant ON audit_actions(tenant_id, created_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS audit_actions_category ON audit_actions(category, created_at DESC)")
    return conn


def _category(action: str) -> str:
    prefix = action.split(".", 1)[0]
    return prefix if prefix in {"access", "auth", "agents", "tasks", "tools", "invites", "devices", "settings", "data"} else "other"


def _clip(value: Any, limit: int) -> str:
    return str(value or "")[:limit]


def record_action(
    action: str,
    *,
    tenant_id: str,
    user_email: str = "",
    user_id: str = "",
    role: str = "",
    target: str = "",
    detail: dict[str, Any] | None = None,
    outcome: str = "ok",
    ip: str = "",
    user_agent: str = "",
    source: str = "api",
) -> None:
    """Append one meaningful action. Callers pass only safe, chosen fields."""
    if not action or not tenant_id:
        return
    with _connect() as conn:
        conn.execute(
            "INSERT INTO audit_actions(id, category, action, tenant_id, user_id, user_email, role, target, detail_json, outcome, ip, user_agent, source, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()), _category(action), _clip(action, 80), _clip(tenant_id, 200),
                _clip(user_id, 200), _clip(user_email, 200), _clip(role, 40), _clip(target, 300),
                json.dumps(detail or {}, ensure_ascii=False, default=str)[:4000],
                _clip(outcome, 40), _clip(ip, 60), _clip(user_agent, 300), _clip(source, 40),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.execute("DELETE FROM audit_actions WHERE id NOT IN (SELECT id FROM audit_actions ORDER BY created_at DESC LIMIT 20000)")


def list_actions(
    *,
    tenant_id: str,
    is_owner: bool = False,
    limit: int = 300,
    category: str = "",
) -> list[dict[str, Any]]:
    """Recent actions for one tenant (owners see every tenant)."""
    limit = max(1, min(int(limit), 2000))
    query = "SELECT * FROM audit_actions"
    clauses: list[str] = []
    params: list[Any] = []
    if not is_owner:
        clauses.append("tenant_id = ?")
        params.append(tenant_id)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    result = []
    for row in rows:
        try:
            detail = json.loads(row["detail_json"] or "{}")
        except json.JSONDecodeError:
            detail = {}
        result.append({
            "id": row["id"], "category": row["category"], "action": row["action"],
            "tenant_id": row["tenant_id"], "user_id": row["user_id"], "user_email": row["user_email"],
            "role": row["role"], "target": row["target"], "detail": detail, "outcome": row["outcome"],
            "ip": row["ip"], "user_agent": row["user_agent"], "source": row["source"],
            "created_at": row["created_at"],
        })
    return result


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
