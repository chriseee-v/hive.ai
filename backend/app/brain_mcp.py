"""Second Brain as callable tools instead of a prompt dump.

Every endpoint here is a small, bounded, on-demand operation so any agent can
call the brain through the Hivedeck MCP server (or plain HTTP) when it needs
memory. Nothing from the brain is injected into agent prompts automatically.

Responses use the compact, normalized records from ``brain_schema``: a short
summary plus an id/type pair for progressive detail via ``hivedeck_brain_fetch``.
"""
from __future__ import annotations

from typing import Any

from . import brain_schema, brain_vector, second_brain


def tools() -> list[dict[str, Any]]:
    """Tool schemas, also exposed so agents can discover the brain on demand."""
    def obj(props=None, required=None):
        return {
            "type": "object", "properties": props or {},
            **({"required": required} if required else {}),
        }
    return [
        {
            "name": "hivedeck_brain_schema",
            "description": "Read the compact record schema and usage rules for the Second Brain. Call first if unsure.",
            "inputSchema": obj(),
        },
        {
            "name": "hivedeck_brain_query",
            "description": ("Single entry point: find facts, past task outcomes and notes in one compact result. "
                            "Returns short summaries with id+type; call hivedeck_brain_fetch only for detail you need."),
            "inputSchema": obj({
                "query": {"type": "string", "description": "Short natural-language query."},
                "kinds": {"type": "array", "items": {"type": "string"}, "description": "facts, outcomes, notes (default all)."},
                "limit": {"type": "integer", "description": "Max results (1-20, default 8)."},
            }, ["query"]),
        },
        {
            "name": "hivedeck_brain_fetch",
            "description": "Fetch full detail for one brain record by type and id from hivedeck_brain_query.",
            "inputSchema": obj({
                "type": {"type": "string", "description": "fact, outcome or note."},
                "id": {"type": "string", "description": "Record id returned by query."},
                "area": {"type": "string", "description": "sources or wiki (notes only)."},
            }, ["type", "id"]),
        },
        {
            "name": "hivedeck_brain_recall",
            "description": "Legacy: compact ready-made recall block for prior task outcomes. Prefer hivedeck_brain_query.",
            "inputSchema": obj({
                "query": {"type": "string", "description": "What to recall."},
                "limit": {"type": "integer", "description": "Max results (1-10, default 3)."},
            }, ["query"]),
        },
        {
            "name": "hivedeck_brain_search",
            "description": "Legacy: ranked task-outcome search returning normalized summaries (no embeddings).",
            "inputSchema": obj({
                "query": {"type": "string", "description": "Search query."},
                "limit": {"type": "integer", "description": "Max results (1-10, default 5)."},
            }, ["query"]),
        },
        {
            "name": "hivedeck_brain_facts",
            "description": "Legacy: compact fact list, optionally filtered by text.",
            "inputSchema": obj({
                "q": {"type": "string", "description": "Optional text filter."},
                "limit": {"type": "integer", "description": "Max results (1-50, default 10)."},
            }),
        },
        {
            "name": "hivedeck_brain_notes",
            "description": "Legacy: compact note index (title + summary), not full note bodies.",
            "inputSchema": obj({
                "area": {"type": "string", "description": "sources or wiki (default sources)."},
                "q": {"type": "string", "description": "Optional text filter."},
                "limit": {"type": "integer", "description": "Max results (1-50, default 10)."},
            }),
        },
        {
            "name": "hivedeck_brain_remember",
            "description": "Save a durable fact to the Second Brain (use only for genuinely useful facts).",
            "inputSchema": obj({
                "text": {"type": "string", "description": "Fact to store."},
                "kind": {"type": "string", "description": "fact, source, task, etc. (default fact)."},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "Optional tags."},
            }, ["text"]),
        },
        {
            "name": "hivedeck_agents",
            "description": "Find registered swarm agents by name/description. Use instead of a giant agent roster injected into every prompt.",
            "inputSchema": obj({
                "q": {"type": "string", "description": "Optional search term."},
                "limit": {"type": "integer", "description": "Max results (1-25, default 10)."},
            }),
        },
    ]


def _limit(value: Any, default: int, high: int) -> int:
    try:
        return max(1, min(int(value or default), high))
    except (TypeError, ValueError):
        return default


def _query_str(value: Any) -> str:
    return str(value or "").strip()


def recall(query: str, tenant: str | None, limit: int = 3) -> dict[str, Any]:
    query = _query_str(query)
    if not query:
        raise ValueError("query is required")
    block = brain_vector.reuse_block(query, tenant, _limit(limit, 3, 10))
    return {"format_version": brain_schema.VERSION, "query": query, "context": block[:6000]}


def search(query: str, tenant: str | None, limit: int = 5) -> dict[str, Any]:
    query = _query_str(query)
    if not query:
        raise ValueError("query is required")
    rows = brain_vector.search(query, tenant, _limit(limit, 5, 10))
    return brain_schema.envelope(query, [brain_schema.outcome(r) for r in rows], _limit(limit, 5, 10))


def facts(q: str, tenant: str | None, limit: int = 10) -> dict[str, Any]:
    q = _query_str(q)
    limit = _limit(limit, 10, 50)
    rows = second_brain.list_facts(q=q, limit=limit, tenant_id=tenant)
    return brain_schema.envelope(q, [brain_schema.fact(r) for r in rows], limit)


def notes(area: str, q: str, tenant: str | None, limit: int = 10) -> dict[str, Any]:
    q = _query_str(q)
    limit = _limit(limit, 10, 50)
    rows = second_brain.list_notes(area=area, q=q, limit=limit, tenant_id=tenant)
    return brain_schema.envelope(q, [brain_schema.note(r) for r in rows], limit)


def query(
    query_text: str,
    tenant: str | None,
    kinds: list[str] | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """One compact answer across facts, outcomes and notes."""
    query_text = _query_str(query_text)
    if not query_text:
        raise ValueError("query is required")
    limit = _limit(limit, 8, 20)
    wanted = {str(k).lower().rstrip("s") for k in (kinds or ["fact", "outcome", "note"])}
    items: list[dict[str, Any]] = []

    if "outcome" in wanted:
        for row in brain_vector.search(query_text, tenant, limit=limit, min_score=0.3):
            items.append(brain_schema.outcome(row))
    if "fact" in wanted:
        for row in second_brain.list_facts(q=query_text, limit=limit, tenant_id=tenant):
            items.append(brain_schema.fact(row))
    if "note" in wanted:
        for area in ("wiki", "sources"):
            for row in second_brain.list_notes(area=area, q=query_text, limit=limit, tenant_id=tenant):
                items.append(brain_schema.note(row))

    # Ranked outcomes first, then facts/notes; keep the answer bounded.
    items.sort(key=lambda r: (r["type"] != "outcome", -(float(r.get("score") or 0))))
    return brain_schema.envelope(query_text, items, limit)


def fetch(record_type: str, record_id: str, area: str, tenant: str | None) -> dict[str, Any]:
    """Full detail for a single record; only called for records actually needed."""
    record_type = str(record_type or "").strip().lower().rstrip("s")
    record_id = str(record_id or "").strip()
    if not record_id:
        raise ValueError("id is required")
    if record_type == "note":
        return second_brain.read_note(area=area, note_id=record_id, tenant_id=tenant)
    if record_type == "fact":
        for row in second_brain.list_facts(limit=500, tenant_id=tenant):
            if str(row.get("id")) == record_id:
                return {"type": "fact", "id": record_id, "text": str(row.get("text") or "")[:12000],
                        "kind": row.get("kind"), "tags": row.get("tags"), "source": row.get("source")}
        raise FileNotFoundError("fact not found")
    if record_type == "outcome":
        for row in brain_vector._rows(tenant):
            if str(row.get("id")) == record_id:
                return {"type": "outcome", "id": record_id, "prompt": str(row.get("prompt") or "")[:4000],
                        "result": str(row.get("result") or "")[:12000], "agent": row.get("agent")}
        raise FileNotFoundError("outcome not found")
    raise ValueError("type must be fact, outcome or note")


def remember(text: str, kind: str, tags: list[str] | None, tenant: str | None) -> dict[str, Any]:
    row = second_brain.remember(
        text=str(text or "").strip(), kind=str(kind or "fact")[:40],
        source="mcp", tags=tags or [], tenant_id=tenant,
    )
    return brain_schema.fact(row)
