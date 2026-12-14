"""Local-first knowledge graph for the Command Centre.

Entities are nodes and relations are edges. Relations are temporally
versioned: a newer fact for the same triple closes the previous edge
(``valid_to``) instead of deleting it, so recall can answer both "what is true
now" and "what was true then".

The graph is a *derived* index next to the memory store, never the only copy
of a fact: memories remain authoritative in SQLite (local) or
``account_memories`` (Cloud, see docs/knowledge-graph.md).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.getenv("COMMAND_CENTRE_PROJECT_ROOT", Path(__file__).resolve().parents[2])).resolve()
DB_PATH = Path(os.getenv("COMMAND_CENTRE_GRAPH_DB", str(ROOT / ".run" / "command-centre-graph.sqlite3")))
MAX_DEPTH = 3
MAX_NAME = 240


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _enabled() -> bool:
    return os.getenv("COMMAND_CENTRE_MEMORY_ENABLED", "true").lower() in {"1", "true", "yes", "on"}


# --- Tenant isolation -------------------------------------------------------
# The original graph was single-user (one SQLite file). The deployed deck is
# multi-tenant, so each tenant gets its own graph file. Callers select the
# tenant with use_tenant(); the default "local" keeps single-user/test use.
import contextvars as _contextvars

_TENANT: _contextvars.ContextVar[str] = _contextvars.ContextVar("kg_tenant", default="local")


def _safe_tenant(tenant: str | None) -> str:
    t = re.sub(r"[^a-z0-9._@+-]+", "_", str(tenant or "local").strip().lower())
    return (t or "local")[:120]


def use_tenant(tenant: str | None) -> str:
    """Select the tenant whose graph subsequent calls in this context use."""
    value = _safe_tenant(tenant)
    _TENANT.set(value)
    return value


def current_tenant() -> str:
    return _TENANT.get()


def _db_path() -> Path:
    tenant = _TENANT.get()
    if tenant == "local":
        return DB_PATH
    return ROOT / ".run" / "graph" / f"{tenant}.sqlite3"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=0.75)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=750")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS kg_entities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            entity_type TEXT NOT NULL DEFAULT 'concept',
            properties TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS kg_entities_name ON kg_entities(name COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS kg_relations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_entity_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
            to_entity_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
            relation TEXT NOT NULL,
            fact TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'manual',
            memory_id INTEGER,
            valid_from TEXT NOT NULL,
            valid_to TEXT,
            created_at TEXT NOT NULL,
            CHECK (from_entity_id <> to_entity_id)
        );
        CREATE INDEX IF NOT EXISTS kg_relations_from ON kg_relations(from_entity_id, relation);
        CREATE INDEX IF NOT EXISTS kg_relations_to ON kg_relations(to_entity_id);
        CREATE INDEX IF NOT EXISTS kg_relations_current ON kg_relations(valid_to);
        CREATE TABLE IF NOT EXISTS kg_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            name TEXT,
            entity_type TEXT,
            relation_from TEXT,
            relation_to TEXT,
            relation TEXT,
            fact TEXT,
            evidence TEXT,
            memory_id INTEGER,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS kg_candidates_pending
            ON kg_candidates(kind, ifnull(name, ''), ifnull(relation_from, ''), ifnull(relation_to, ''), ifnull(relation, ''))
            WHERE status = 'pending';
        CREATE INDEX IF NOT EXISTS kg_candidates_status ON kg_candidates(status, id DESC);
        """
    )
    connection.commit()
    return connection


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()[:MAX_NAME]


def _clean(value: Any, limit: int = 4000) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _row_entity(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "entity_key": row["entity_key"],
        "name": row["name"],
        "entity_type": row["entity_type"],
        "properties": json.loads(row["properties"] or "{}"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row_relation(row: sqlite3.Row) -> dict[str, Any]:
    data = {
        "id": row["id"],
        "from_key": row["from_key"],
        "from_name": row["from_name"],
        "relation": row["relation"],
        "to_key": row["to_key"],
        "to_name": row["to_name"],
        "fact": row["fact"],
        "source": row["source"],
        "memory_id": row["memory_id"],
        "valid_from": row["valid_from"],
        "valid_to": row["valid_to"],
        "current": row["valid_to"] is None,
    }
    return data


_RELATION_SELECT = """
    SELECT r.id, r.relation, r.fact, r.source, r.memory_id, r.valid_from, r.valid_to,
           f.entity_key AS from_key, f.name AS from_name,
           t.entity_key AS to_key, t.name AS to_name
    FROM kg_relations r
    JOIN kg_entities f ON f.id = r.from_entity_id
    JOIN kg_entities t ON t.id = r.to_entity_id
"""


def upsert_entity(name: str, entity_type: str = "concept", properties: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create or update one entity, keyed by its case-insensitive name."""
    clean_name = _clean(name, MAX_NAME)
    if not clean_name:
        raise ValueError("entity name is required")
    key = _key(clean_name)
    kind = _clean(entity_type, 60) or "concept"
    incoming = properties or {}
    stamp = _now()
    with _connect() as connection:
        existing = connection.execute("SELECT * FROM kg_entities WHERE entity_key = ?", (key,)).fetchone()
        if existing is None:
            row = connection.execute(
                "INSERT INTO kg_entities(entity_key, name, entity_type, properties, created_at, updated_at) VALUES(?,?,?,?,?,?) RETURNING *",
                (key, clean_name, kind, json.dumps(incoming, ensure_ascii=False), stamp, stamp),
            ).fetchone()
        else:
            current = _row_entity(existing)
            merged = {**current["properties"], **incoming}
            # A generic re-mention must not erase a more specific type.
            merged_kind = current["entity_type"] if kind == "concept" else kind
            row = connection.execute(
                "UPDATE kg_entities SET name = ?, entity_type = ?, properties = ?, updated_at = ? WHERE id = ? RETURNING *",
                (clean_name, merged_kind, json.dumps(merged, ensure_ascii=False), stamp, current["id"]),
            ).fetchone()
        connection.commit()
        return _row_entity(row)


def upsert_relation(
    source: str,
    target: str,
    relation: str = "related_to",
    fact: str = "",
    *,
    source_kind: str = "manual",
    memory_id: int | None = None,
) -> dict[str, Any]:
    """Record a fact on an edge, closing the previous version of that triple.

    ``source`` and ``target`` are entity names (or entity keys); missing
    entities are created as ``concept`` nodes.
    """
    from_entity = upsert_entity(source)
    to_entity = upsert_entity(target)
    label = _clean(relation, 80).lower().replace(" ", "_") or "related_to"
    text = _clean(fact)
    origin = _clean(source_kind, 40) or "manual"
    stamp = _now()
    with _connect() as connection:
        current = connection.execute(
            "SELECT * FROM kg_relations WHERE from_entity_id = ? AND to_entity_id = ? AND relation = ? AND valid_to IS NULL ORDER BY id DESC LIMIT 1",
            (from_entity["id"], to_entity["id"], label),
        ).fetchone()
        if current is not None and current["fact"] == text:
            connection.execute("UPDATE kg_relations SET source = ?, memory_id = COALESCE(?, memory_id) WHERE id = ?", (origin, memory_id, current["id"]))
            connection.commit()
            row = connection.execute(_RELATION_SELECT + " WHERE r.id = ?", (current["id"],)).fetchone()
            return _row_relation(row)
        if current is not None:
            # Supersede, never delete: the old fact keeps its validity window.
            connection.execute("UPDATE kg_relations SET valid_to = ? WHERE id = ?", (stamp, current["id"]))
        inserted = connection.execute(
            "INSERT INTO kg_relations(from_entity_id, to_entity_id, relation, fact, source, memory_id, valid_from, created_at) VALUES(?,?,?,?,?,?,?,?) RETURNING id",
            (from_entity["id"], to_entity["id"], label, text, origin, memory_id, stamp, stamp),
        ).fetchone()
        connection.commit()
        row = connection.execute(_RELATION_SELECT + " WHERE r.id = ?", (inserted["id"],)).fetchone()
        return _row_relation(row)


def invalidate(source: str, relation: str, target: str | None = None) -> int:
    """Close current edges matching a triple (or every edge of a relation label)."""
    label = _clean(relation, 80).lower().replace(" ", "_")
    clauses = ["r.valid_to IS NULL", "r.relation = ?"]
    params: list[Any] = [label]
    from_key = _key(source)
    if from_key:
        clauses.append("f.entity_key = ?")
        params.append(from_key)
    if target is not None:
        clauses.append("t.entity_key = ?")
        params.append(_key(target))
    sql = "UPDATE kg_relations SET valid_to = ? WHERE id IN (SELECT r.id FROM kg_relations r JOIN kg_entities f ON f.id = r.from_entity_id JOIN kg_entities t ON t.id = r.to_entity_id WHERE " + " AND ".join(clauses) + ")"
    with _connect() as connection:
        cursor = connection.execute(sql, (_now(), *params))
        connection.commit()
        return cursor.rowcount


def neighbors(entity_key: str, depth: int = 2, as_of: str | None = None) -> list[dict[str, Any]]:
    """Return relations reachable from an entity within ``depth`` hops."""
    key = _key(entity_key)
    if not key:
        return []
    depth = max(0, min(int(depth), MAX_DEPTH))
    instant = as_of or _now()
    temporal = "r.valid_from <= ? AND (r.valid_to IS NULL OR r.valid_to > ?)"
    with _connect() as connection:
        rows = connection.execute(
            f"""
            WITH RECURSIVE reach(entity_id, depth, via_relation_id) AS (
                SELECT id, 0, NULL FROM kg_entities WHERE entity_key = ?
                UNION
                SELECT CASE WHEN r.from_entity_id = reach.entity_id THEN r.to_entity_id ELSE r.from_entity_id END,
                       reach.depth + 1,
                       r.id
                FROM reach
                JOIN kg_relations r
                  ON (r.from_entity_id = reach.entity_id OR r.to_entity_id = reach.entity_id)
                 AND {temporal}
                WHERE reach.depth < ?
            )
            {_RELATION_SELECT}
            JOIN reach ON reach.via_relation_id = r.id
            WHERE reach.depth > 0
            GROUP BY r.id
            ORDER BY r.id
            """,
            (key, instant, instant, depth),
        ).fetchall()
    return [_row_relation(row) for row in rows]


def relations_for(entity_keys: list[str], include_expired: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    keys = [_key(k) for k in entity_keys if _key(k)]
    if not keys:
        return []
    placeholders = ",".join("?" for _ in keys)
    sql = _RELATION_SELECT + f" WHERE (f.entity_key IN ({placeholders}) OR t.entity_key IN ({placeholders}))"
    params: list[Any] = [*keys, *keys]
    if not include_expired:
        sql += " AND r.valid_to IS NULL"
    sql += " ORDER BY r.valid_to IS NOT NULL, r.id DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))
    with _connect() as connection:
        rows = connection.execute(sql, params).fetchall()
    return [_row_relation(row) for row in rows]


def _tokens(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9_-]{2,}", str(text or "").lower())
    return [token for token in tokens if token not in {"the", "and", "for", "with", "can", "please", "that", "this", "what", "when", "where", "how"}]


def search_entities(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Rank entities by how many query tokens their name or key contains."""
    tokens = _tokens(query)
    if not tokens:
        return []
    clauses = " OR ".join("name LIKE ?" for _ in tokens)
    params = [f"%{token}%" for token in tokens]
    with _connect() as connection:
        rows = connection.execute(f"SELECT * FROM kg_entities WHERE {clauses} LIMIT 200", params).fetchall()
    scored = []
    for row in rows:
        haystack = (row["name"] + " " + row["entity_key"]).lower()
        score = sum(1 for token in tokens if token in haystack)
        scored.append((score, row["entity_type"] != "concept", row["updated_at"], _row_entity(row)))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [item[3] for item in scored[: max(1, min(int(limit), 50))]]


def context_for(query: str, limit: int = 6) -> list[dict[str, Any]]:
    """Hybrid recall: graph facts around entities mentioned in the query."""
    if not _enabled():
        return []
    matches = search_entities(query, limit=4)
    # Strong-match gate: search_entities ranks by substring token hits, so a
    # generic query token ("open") can recall an unrelated entity
    # ("OpenClaw") and poison the prompt with irrelevant relations. Only
    # entities that share a whole word with the query count as mentioned.
    query_tokens = _tokens(query)

    def _strong(entity: dict[str, Any]) -> bool:
        words = set(re.findall(r"[a-z0-9]+", f"{entity.get('name', '')} {entity.get('entity_key', '')}".lower()))
        return any(token in words for token in query_tokens)

    matches = [entity for entity in matches if _strong(entity)]
    if not matches:
        return []
    seen: set[int] = set()
    items: list[dict[str, Any]] = []
    for entity in matches:
        for relation in neighbors(entity["entity_key"], depth=2):
            if relation["id"] in seen:
                continue
            seen.add(relation["id"])
            fact = f" ({relation['fact']})" if relation["fact"] else ""
            items.append(
                {
                    "kind": "graph_relation",
                    "content": f"{relation['from_name']} --{relation['relation']}--> {relation['to_name']}{fact}",
                    "verified": False,
                    "source": "knowledge_graph",
                    "entity": entity["name"],
                }
            )
            if len(items) >= max(1, min(int(limit), 20)):
                return items
    return items


def remember_knowledge(memory_id: int | None, entities: list[dict[str, Any]] | None = None, relations: list[dict[str, Any]] | None = None) -> dict[str, int]:
    """Store explicit structured knowledge that arrived with a memory."""
    from .memory_extract import is_plausible_entity

    stored_entities = 0
    stored_relations = 0
    for entity in entities or []:
        if not isinstance(entity, dict):
            continue
        name = str(entity.get("name") or entity.get("key") or "").strip()
        if not name or not is_plausible_entity(name):
            continue
        upsert_entity(
            name,
            str(entity.get("type") or entity.get("entity_type") or "concept"),
            entity.get("properties") if isinstance(entity.get("properties"), dict) else None,
        )
        stored_entities += 1
    for relation in relations or []:
        if not isinstance(relation, dict):
            continue
        source = relation.get("from") or relation.get("source")
        target = relation.get("to") or relation.get("target")
        if not source or not target:
            continue
        if not is_plausible_entity(str(source)) or not is_plausible_entity(str(target)):
            continue
        upsert_relation(
            str(source),
            str(target),
            str(relation.get("relation") or "related_to"),
            str(relation.get("fact") or ""),
            source_kind=str(relation.get("source") or "memory"),
            memory_id=memory_id,
        )
        stored_relations += 1
    return {"entities": stored_entities, "relations": stored_relations}


def all_entity_names() -> list[str]:
    with _connect() as connection:
        return [row[0] for row in connection.execute("SELECT name FROM kg_entities ORDER BY name").fetchall()]


def propose_candidates(memory_id: int | None, content: str) -> int:
    """Extract reviewable candidates from a memory. Never writes to the graph."""
    from .memory_extract import extract_candidates

    proposals = extract_candidates(content, all_entity_names())
    if not proposals:
        return 0
    stamp = _now()
    inserted = 0
    with _connect() as connection:
        for item in proposals:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO kg_candidates(kind, name, entity_type, relation_from, relation_to, relation, fact, evidence, memory_id, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    item.get("kind"),
                    item.get("name"),
                    item.get("entity_type"),
                    item.get("from"),
                    item.get("to"),
                    item.get("relation"),
                    item.get("fact"),
                    item.get("evidence"),
                    memory_id,
                    stamp,
                ),
            )
            inserted += cursor.rowcount
        connection.commit()
    return inserted


def _row_candidate(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def list_candidates(status: str = "pending", limit: int = 100) -> list[dict[str, Any]]:
    state = _clean(status, 20) or "pending"
    with _connect() as connection:
        rows = connection.execute(
            "SELECT * FROM kg_candidates WHERE status = ? ORDER BY id DESC LIMIT ?",
            (state, max(1, min(int(limit), 500))),
        ).fetchall()
    return [_row_candidate(row) for row in rows]


def decide_candidate(candidate_id: int, approve: bool) -> dict[str, Any] | None:
    """Approve or reject one candidate. Approval is the only write path."""
    with _connect() as connection:
        row = connection.execute("SELECT * FROM kg_candidates WHERE id = ?", (candidate_id,)).fetchone()
    if row is None or row["status"] != "pending":
        return None
    candidate = _row_candidate(row)
    applied = False
    if approve:
        if candidate["kind"] == "entity" and candidate.get("name"):
            upsert_entity(candidate["name"], candidate.get("entity_type") or "concept")
            applied = True
        elif candidate["kind"] == "relation" and candidate.get("relation_from") and candidate.get("relation_to"):
            upsert_relation(
                candidate["relation_from"],
                candidate["relation_to"],
                candidate.get("relation") or "related_to",
                candidate.get("fact") or "",
                source_kind="extracted",
                memory_id=candidate.get("memory_id"),
            )
            applied = True
    state = "approved" if approve else "rejected"
    with _connect() as connection:
        cursor = connection.execute(
            "UPDATE kg_candidates SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
            (state, _now(), candidate_id),
        )
        connection.commit()
    if cursor.rowcount == 0:
        return None
    return {**candidate, "status": state, "applied": applied}


def stats() -> dict[str, Any]:
    try:
        with _connect() as connection:
            entities = connection.execute("SELECT COUNT(*) FROM kg_entities").fetchone()[0]
            current = connection.execute("SELECT COUNT(*) FROM kg_relations WHERE valid_to IS NULL").fetchone()[0]
            expired = connection.execute("SELECT COUNT(*) FROM kg_relations WHERE valid_to IS NOT NULL").fetchone()[0]
            pending = connection.execute("SELECT COUNT(*) FROM kg_candidates WHERE status = 'pending'").fetchone()[0]
        return {"enabled": _enabled(), "database": str(_db_path()), "entities": entities, "relations": current, "superseded": expired, "pending_candidates": pending}
    except Exception as exc:  # pragma: no cover - diagnostics must never break a task
        return {"enabled": _enabled(), "database": str(_db_path()), "error": repr(exc)}


def inspect(query: str = "", limit: int = 50) -> dict[str, Any]:
    """Read-only view used by the API/UI: matched entities and their edges."""
    with _connect() as connection:
        if query.strip():
            entities = search_entities(query, limit=limit)
        else:
            entities = [_row_entity(row) for row in connection.execute("SELECT * FROM kg_entities ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()]
        keys = [entity["entity_key"] for entity in entities]
        relations = relations_for(keys, include_expired=True, limit=limit * 4)
        # An edge may point at a node outside the page; include those endpoints
        # so a renderer never has to draw a connection to a missing node.
        known = {entity["entity_key"] for entity in entities}
        missing = sorted({key for relation in relations for key in (relation["from_key"], relation["to_key"]) if key not in known})
        if missing:
            placeholders = ",".join("?" for _ in missing)
            entities += [_row_entity(row) for row in connection.execute(f"SELECT * FROM kg_entities WHERE entity_key IN ({placeholders})", missing).fetchall()]
        return {"stats": stats(), "entities": entities, "relations": relations}
