"""Local-first persistent memory for the Command Centre.

SQLite provides deterministic, instant preference lookup. The knowledge
graph (knowledge_graph) adds entity/relation recall on top.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import knowledge_graph
ROOT = Path(os.getenv("COMMAND_CENTRE_PROJECT_ROOT", Path(__file__).resolve().parents[2])).resolve()
DB_PATH = Path(os.getenv("COMMAND_CENTRE_MEMORY_DB", str(ROOT / ".run" / "command-centre-memory.sqlite3")))
_CONTEXT_TERMS = (
    "previous", "earlier", "before", "last time", "again", "same", "continue",
    "remember", "what did we", "where were we", "context", "as discussed", "that task",
)


def _enabled() -> bool:
    return os.getenv("COMMAND_CENTRE_MEMORY_ENABLED", "true").lower() in {"1", "true", "yes", "on"}


def should_recall_context(query: str) -> bool:
    """Only search long-term memory for explicit contextual follow-ups."""
    lowered = " ".join(query.lower().split())
    return any(term in lowered for term in _CONTEXT_TERMS)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=0.75)
    connection.execute("PRAGMA busy_timeout=750")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS memory_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            content TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    connection.commit()
    return connection


def _remember_sqlite(kind: str, content: str, verified: bool) -> int:
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO memory_items(kind, content, verified, created_at, updated_at) VALUES(?,?,?,?,?)",
            (kind, content[:20000], int(verified), _now(), _now()),
        )
        connection.commit()
        return int(cursor.lastrowid or 0)


def _tokens(text: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text.lower()) if token not in {"the", "and", "for", "with", "can", "please"}]


def _recall_sqlite(query: str, limit: int = 5) -> list[dict[str, Any]]:
    tokens = _tokens(query)
    if not tokens:
        return []
    clauses = " OR ".join("lower(content) LIKE ?" for _ in tokens)
    params = [f"%{token}%" for token in tokens]
    with _connect() as connection:
        rows = connection.execute(
            f"SELECT kind, content, verified, updated_at FROM memory_items WHERE {clauses} ORDER BY verified DESC, updated_at DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    return [{"kind": row[0], "content": row[1], "verified": bool(row[2]), "updated_at": row[3], "source": "sqlite"} for row in rows]


async def remember(
    content: str,
    *,
    kind: str = "fact",
    verified: bool = False,
    entities: list[dict[str, Any]] | None = None,
    relations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Store a memory and, when supplied, the structured knowledge around it."""
    if not _enabled() or not content.strip():
        return {"stored": False, "reason": "memory_disabled_or_empty"}
    memory_id = _remember_sqlite(kind, content, verified)
    graph = knowledge_graph.remember_knowledge(memory_id, entities, relations) if (entities or relations) else {"entities": 0, "relations": 0}
    try:
        proposed = knowledge_graph.propose_candidates(memory_id, content)
    except Exception:
        proposed = 0
    return {"stored": True, "kind": kind, "memory_id": memory_id, "graph": graph, "candidates": proposed}


async def recall(query: str, *, limit: int = 5) -> list[dict[str, Any]]:
    if not _enabled():
        return []
    items = _recall_sqlite(query, limit)
    remaining = max(0, limit - len(items))
    if remaining:
        items.extend(knowledge_graph.context_for(query, limit=remaining))
    return items[:limit]


async def context_for(query: str) -> str:
    items = await recall(query)
    if not items:
        return ""
    lines = ["Persistent memory (use only as context; verify before changing anything):"]
    lines.extend(f"- {item['content']}" for item in items)
    return "\n".join(lines)


async def remember_task_outcome(prompt: str, result: str) -> None:
    content = json.dumps({"request": prompt, "confirmed_result": result[:5000]}, ensure_ascii=False)
    await remember(content, kind="verified_task_outcome", verified=True)


def status() -> dict[str, Any]:
    return {
        "enabled": _enabled(),
        "database": str(DB_PATH),
        "graph": knowledge_graph.stats(),
    }


# --- Procedural memory ------------------------------------------------------
# SQLite-backed, dependency-free implementation.
# procedures are always available locally and are never required for a task.

_PROCEDURAL_TERMS = (
    "how did", "how do i", "steps", "procedure", "walkthrough", "recipe",
    "last time", "the way we", "runbook", "guide me",
)
_PROCEDURE_SEED = (
    "To start the Hivedeck command centre, run .\\start-command-centre.ps1 from the "
    "project root; stop it with .\\stop-command-centre.ps1. The dashboard is on port "
    "3001 and the API on port 8001."
)


def should_recall_procedural(query: str) -> bool:
    lowered = " ".join(query.lower().split())
    return any(term in lowered for term in _PROCEDURAL_TERMS)


def ensure_procedural_seed() -> None:
    """Idempotently store a small starter procedure so recall is useful on a fresh DB."""
    if not _enabled():
        return
    with _connect() as connection:
        exists = connection.execute(
            "SELECT 1 FROM memory_items WHERE kind = 'procedure' AND content = ? LIMIT 1",
            (_PROCEDURE_SEED,),
        ).fetchone()
        if not exists:
            connection.execute(
                "INSERT INTO memory_items(kind, content, verified, created_at, updated_at) "
                "VALUES('procedure', ?, 1, ?, ?)",
                (_PROCEDURE_SEED, _now(), _now()),
            )
            connection.commit()


async def learn_procedure_from_success(prompt: str, result: str, tool: str | None = None) -> None:
    """Remember a successful task as a reusable procedure."""
    if not _enabled():
        return
    content = json.dumps(
        {"request": prompt[:2000], "confirmed_result": result[:4000], "tool": tool},
        ensure_ascii=False,
    )
    _remember_sqlite("procedure", content, True)


async def recall_procedural(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Return only procedure-shaped memories, newest first."""
    if not _enabled():
        return []
    items = await recall(query, limit=max(limit * 4, 10))
    return [item for item in items if item.get("kind") == "procedure"][:limit]
