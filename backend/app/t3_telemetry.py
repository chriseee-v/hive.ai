"""Read-only projection of the local T3 Code state database.

This deliberately reads T3's projections instead of inventing a second agent
registry. T3 remains the owner of coding-agent sessions and collaboration.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any


def _db_path() -> Path:
    root = Path(__file__).resolve().parents[2]
    return Path(os.getenv("COMMAND_CENTRE_T3_HOME", str(root / ".run" / "t3-code-command-centre"))) / "userdata" / "statev2.sqlite"


def _rows(connection: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    connection.row_factory = sqlite3.Row
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def read() -> dict[str, Any]:
    path = _db_path()
    if not path.is_file():
        return {"available": False, "database": str(path), "threads": [], "runs": [], "subagents": [], "provider_sessions": []}
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=1)
        try:
            threads = _rows(connection, """
                SELECT thread_id, title, default_provider, runtime_mode, interaction_mode,
                       created_at, updated_at, archived_at, provider_instance_id
                FROM orchestration_v2_projection_threads
                WHERE deleted_at IS NULL
                ORDER BY updated_at DESC LIMIT 100
            """)
            runs = _rows(connection, """
                SELECT run_id, thread_id, provider, status, requested_at, completed_at, provider_instance_id
                FROM orchestration_v2_projection_runs
                ORDER BY requested_at DESC LIMIT 100
            """)
            subagents = _rows(connection, """
                SELECT subagent_id, thread_id, provider, status, origin, started_at, completed_at,
                       updated_at, driver, provider_instance_id, completion_delivery_state
                FROM orchestration_v2_projection_subagents
                ORDER BY updated_at DESC LIMIT 100
            """)
            provider_sessions = _rows(connection, """
                SELECT provider_session_id, thread_id, provider, status, model, updated_at,
                       driver, provider_instance_id
                FROM orchestration_v2_projection_provider_sessions
                ORDER BY updated_at DESC LIMIT 100
            """)
        finally:
            connection.close()
        return {"available": True, "database": str(path), "threads": threads, "runs": runs, "subagents": subagents, "provider_sessions": provider_sessions}
    except (OSError, sqlite3.Error) as exc:
        return {"available": False, "database": str(path), "error": str(exc), "threads": [], "runs": [], "subagents": [], "provider_sessions": []}
