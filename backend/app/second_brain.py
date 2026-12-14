"""Second Brain (Hivedeck) - lightweight vault: memory facts, sources, wiki notes.

Inspired by Javis OS Second Brain, adapted to Hivedeck's local-first store.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from . import knowledge_graph, store
from .store import new_id, now_iso


def _kg_capture(text: str, kind: str, source: str, tenant_id: str | None) -> None:
    """Mirror a fact into the tenant's knowledge graph (best effort).

    Explicit facts (kind=fact / manual / voice / ingest) are trusted and
    upserted as entities+relations; everything else only fills the review
    candidate queue, so automatic prose never invents graph facts.
    """
    try:
        knowledge_graph.use_tenant(tenant_id)
        from .memory_extract import extract_candidates

        proposals = extract_candidates(text, knowledge_graph.all_entity_names())
        relations = [c for c in proposals if c.get("kind") == "relation"]
        # Trusted path stores relations only; standalone entity mentions from
        # prose are mostly fragments ("Yeah", "Give") and pollute the graph.
        entities = [c for c in proposals if c.get("kind") == "entity" and len(str(c.get("name") or "").split()) >= 2]
        if kind == "fact" or source in {"manual", "voice", "ingest"}:
            knowledge_graph.remember_knowledge(None, entities, relations)
        else:
            knowledge_graph.propose_candidates(None, text)
    except Exception:
        pass


def _safe_tenant(tenant_id: str | None) -> str:
    t = (tenant_id or "local").strip().lower()
    t = re.sub(r"[^a-z0-9._@+-]+", "_", t) or "local"
    return t[:120]


def _root(tenant_id: str | None = None) -> Path:
    root = store.data_dir() / "brain" / _safe_tenant(tenant_id)
    for name in ("sources", "wiki", "memory"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", (text or "").strip().lower()).strip("-")
    return s[:60] or new_id()[:8]


def _facts_name(tenant_id: str | None) -> str:
    return f"brain_facts.{_safe_tenant(tenant_id)}.json"


def _facts(tenant_id: str | None = None) -> list[dict[str, Any]]:
    return store.read_json(_facts_name(tenant_id), [])


def _save_facts(rows: list[dict[str, Any]], tenant_id: str | None = None) -> None:
    store.write_json(_facts_name(tenant_id), rows[:2000])


def remember(text: str, kind: str = "fact", source: str = "manual", tags: list[str] | None = None, tenant_id: str | None = None) -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise ValueError("text is required")
    rows = _facts(tenant_id)
    # Consolidation: an identical fact updates the existing record instead of
    # piling up duplicates (every retry used to add another copy).
    norm = re.sub(r"\s+", " ", text).strip().lower()
    for existing in rows:
        if re.sub(r"\s+", " ", str(existing.get("text", ""))).strip().lower() == norm:
            existing["updated_at"] = now_iso()
            existing["count"] = int(existing.get("count") or 1) + 1
            _save_facts(rows, tenant_id)
            return existing
    row = {
        "id": new_id(),
        "text": text[:4000],
        "kind": str(kind or "fact")[:40],
        "source": str(source or "manual")[:40],
        "tags": [str(t)[:40] for t in (tags or [])][:12],
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "count": 1,
    }
    rows.insert(0, row)
    _save_facts(rows, tenant_id)
    mem = _root(tenant_id) / "memory" / "MEMORY.md"
    line = f"- [{row['kind']}] {row['text']} ({row['created_at']})\n"
    prev = mem.read_text(encoding="utf-8") if mem.exists() else "# Hivedeck Memory\n\n"
    mem.write_text(prev + line, encoding="utf-8")
    _kg_capture(row["text"], row["kind"], row["source"], tenant_id)
    return row


def list_facts(q: str = "", limit: int = 100, tenant_id: str | None = None) -> list[dict[str, Any]]:
    ql = (q or "").strip().lower()
    rows = _facts(tenant_id)
    if ql:
        rows = [r for r in rows if ql in str(r.get("text", "")).lower() or ql in " ".join(r.get("tags") or []).lower()]
    return rows[: max(1, min(limit, 500))]


def write_note(area: str, title: str, content: str, tenant_id: str | None = None) -> dict[str, Any]:
    area = "wiki" if area == "wiki" else "sources"
    title = str(title or "").strip() or f"Note {time.strftime('%Y-%m-%d %H:%M')}"
    content = str(content or "").strip()
    if not content:
        raise ValueError("content is required")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{_slug(title)}.md"
    path = _root(tenant_id) / area / name
    body = f"# {title}\n\n{content}\n"
    path.write_text(body, encoding="utf-8")
    return {"id": name, "area": area, "title": title, "path": str(path), "created_at": now_iso()}


def list_notes(area: str = "sources", q: str = "", limit: int = 100, tenant_id: str | None = None) -> list[dict[str, Any]]:
    area = "wiki" if area == "wiki" else "sources"
    ql = (q or "").strip().lower()
    rows = []
    for path in sorted((_root(tenant_id) / area).glob("*.md"), reverse=True):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        title = path.stem
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        snippet = re.sub(r"\s+", " ", text).strip()[:220]
        if ql and ql not in title.lower() and ql not in text.lower():
            continue
        rows.append({"id": path.name, "area": area, "title": title, "snippet": snippet, "updated_at": path.stat().st_mtime})
        if len(rows) >= limit:
            break
    return rows


def read_note(area: str, note_id: str, tenant_id: str | None = None) -> dict[str, Any]:
    area = "wiki" if area == "wiki" else "sources"
    safe = Path(note_id).name
    path = _root(tenant_id) / area / safe
    if not path.exists():
        raise FileNotFoundError("note not found")
    text = path.read_text(encoding="utf-8", errors="replace")
    title = safe
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    return {"id": safe, "area": area, "title": title, "content": text, "path": str(path)}


def ingest(title: str, content: str, remember_fact: bool = True, tenant_id: str | None = None) -> dict[str, Any]:
    note = write_note("sources", title, content, tenant_id=tenant_id)
    fact = None
    if remember_fact:
        summary = re.sub(r"\s+", " ", content).strip()[:240]
        fact = remember(f"Source: {title}. {summary}", kind="source", source="ingest", tags=["source", _slug(title)[:24]], tenant_id=tenant_id)
    clean = re.sub(r"\s+", " ", content).strip()[:1200]
    wiki = write_note("wiki", title, f"Summary\n\n{clean}\n\nSource: [[{note['id']}]]\n", tenant_id=tenant_id)
    return {"source": note, "wiki": wiki, "fact": fact}


def context_for(prompt: str, tenant_id: str | None = None, limit: int = 6) -> str:
    """Small context block for agent prompts."""
    q = (prompt or "").strip()
    facts = [f for f in list_facts(q=q, limit=limit, tenant_id=tenant_id) if f.get("kind") != "activity"]
    if not facts and not q:
        # Empty query = general context request. For a real prompt with no
        # matching facts, inject NOTHING: falling back to the latest facts
        # poisoned unrelated/trivial tasks with irrelevant memory.
        facts = [f for f in list_facts(q="", limit=min(4, limit), tenant_id=tenant_id) if f.get("kind") != "activity"]
    notes = list_notes("wiki", q=q, limit=2, tenant_id=tenant_id) + list_notes("sources", q=q, limit=2, tenant_id=tenant_id)
    lines: list[str] = []
    # Knowledge graph first: relations around entities mentioned in the prompt.
    try:
        knowledge_graph.use_tenant(tenant_id)
        graph_items = knowledge_graph.context_for(q, limit=4)
        if graph_items:
            lines.append("Second Brain knowledge graph:")
            for item in graph_items:
                lines.append(f"- {item.get('content', '')[:300]}")
    except Exception:
        pass
    if facts:
        lines.append("Second Brain memory:")
        for f in facts[:limit]:
            lines.append(f"- {str(f.get('text',''))[:300]}")
    if notes:
        lines.append("Relevant brain notes:")
        for n in notes[:4]:
            lines.append(f"- [{n.get('area')}] {n.get('title')}: {n.get('snippet','')[:180]}")
    return "\n".join(lines).strip()


def _graph_stats(tenant_id: str | None) -> dict[str, Any]:
    try:
        knowledge_graph.use_tenant(tenant_id)
        return knowledge_graph.stats()
    except Exception:
        return {}


def view(q: str = "", tenant_id: str | None = None) -> dict[str, Any]:
    root = _root(tenant_id)
    try:
        knowledge_graph.use_tenant(tenant_id)
        graph = knowledge_graph.inspect(query=q, limit=60)
    except Exception:
        graph = {"entities": [], "relations": [], "stats": {}}
    return {
        "graph": graph,
        "facts": list_facts(q=q, limit=50, tenant_id=tenant_id),
        "sources": list_notes("sources", q=q, limit=30, tenant_id=tenant_id),
        "wiki": list_notes("wiki", q=q, limit=30, tenant_id=tenant_id),
        "stats": {
            "facts": len(_facts(tenant_id)),
            "sources": len(list((root / "sources").glob("*.md"))),
            "wiki": len(list((root / "wiki").glob("*.md"))),
            "graph": _graph_stats(tenant_id),
        },
        "root": str(root),
    }
