"""Semantic retrieval over Hivedeck's Second Brain task outcomes.

Primary path: ONNX embeddings (fastembed, bge-small) with cosine similarity.
Fallback: TF-IDF cosine when the embedding model is unavailable.

Applies agentic-design memory patterns:
  * Episodic Memory Retrieval & Injection  -> reuse_block()
  * Memory Consolidation, Decay & Contradiction Resolution -> record_outcome()
"""
from __future__ import annotations

import math
import os
import re
import threading
from collections import Counter
from typing import Any

import numpy as np

from . import store
from .store import new_id, now_iso

_FILE = "brain_task_outcomes.json"
_MAX_ROWS = int(os.getenv("HIVEDECK_BRAIN_MAX_ROWS", "1000"))
_DUP_COSINE = 0.95
_STOP = {
    "the", "and", "for", "with", "what", "that", "this", "you", "your", "about", "please",
    "have", "from", "into", "just", "like", "make", "can", "does", "are", "was", "were",
    "will", "would", "should", "tell", "give", "need", "using", "use", "how", "when",
}
# Extra imperative/filler words stripped when deriving a short outcome topic,
# so prompts like "can u tell me how many agents are there" become the clean
# topic "agents" instead of a raw sentence fragment.
_TOPIC_STOP = _STOP | {
    "u", "me", "my", "we", "our", "there", "many", "much", "more", "voice",
    "command", "exactly", "reply", "test", "steps", "step", "first", "then",
    "keep", "short", "call", "check", "inspect", "list", "show", "explain",
    "describe", "create", "write", "send", "get", "got", "see", "look", "sentinal",
    "sentinel", "task", "completed", "complete", "result", "do", "did",
    "done", "ok", "okay", "bearer", "token", "authorization", "any", "these",
    "those", "this", "that", "there", "here", "just", "like",
}


def _outcome_topic(prompt: str) -> str:
    """Short clean topic slug (max 4 words) for a completed-task graph edge.

    Derived from prompt keywords only — never from the result transcript and
    never a raw sentence. Returns "" when no meaningful topic remains, in
    which case no graph edge is minted for the outcome.
    """
    kept: list[str] = []
    for word in re.findall(r"[a-z0-9]+", str(prompt or "").lower()):
        if word in _TOPIC_STOP or len(word) <= 2 or len(word) > 24 or word.isdigit():
            continue
        if word not in kept:
            kept.append(word)
    topic = " ".join(kept[:4]).strip()[:48].strip()
    return topic if len(topic) >= 3 else ""

_EMBED_LOCK = threading.Lock()
_EMBEDDER: Any = None
_EMBED_TRIED = False


def _embedder():
    global _EMBEDDER, _EMBED_TRIED
    if _EMBED_TRIED:
        return _EMBEDDER
    with _EMBED_LOCK:
        if _EMBED_TRIED:
            return _EMBEDDER
        _EMBED_TRIED = True
        try:
            from fastembed import TextEmbedding

            _EMBEDDER = TextEmbedding(model_name=os.getenv("HIVEDECK_EMBED_MODEL", "BAAI/bge-small-en-v1.5"))
        except Exception:
            _EMBEDDER = None
    return _EMBEDDER


def embeddings_available() -> bool:
    return _embedder() is not None


def _embed(texts: list[str]) -> np.ndarray | None:
    model = _embedder()
    if model is None or not texts:
        return None
    try:
        vectors = np.array(list(model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return vectors / norms
    except Exception:
        return None


def embed(texts: list[str]) -> np.ndarray | None:
    """Public embedding helper for other memory modules (None when unavailable)."""
    return _embed(texts)


def _tokenize(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2 and w not in _STOP]
    bigrams = [f"{a}_{b}" for a, b in zip(words, words[1:])]
    return words + bigrams


def _rows(tenant: str | None = None) -> list[dict[str, Any]]:
    """Rows for exactly one tenant.

    Fail closed: without a tenant this returns nothing. There is deliberately
    no 'all tenants' read, so a forgotten argument can never expose another
    profile's memory.
    """
    if not tenant:
        return []
    data = store.read_json(_FILE, []) or []
    if not isinstance(data, list):
        return []
    return [
        r for r in data
        if isinstance(r, dict) and (r.get("tenant_id") or "") == tenant
    ]


def _save(rows: list[dict[str, Any]], tenant: str | None = None) -> None:
    """Save a tenant's rows while keeping other tenants untouched, with a cap."""
    if not tenant:
        return  # fail closed: never write a shared/global bucket
    everything = store.read_json(_FILE, []) or []
    if not isinstance(everything, list):
        everything = []
    others = [r for r in everything if not (isinstance(r, dict) and (r.get("tenant_id") or "") == (tenant or ""))]
    merged = others + rows[:_MAX_ROWS]
    merged.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    store.write_json(_FILE, merged[: _MAX_ROWS * 4])


def _doc_text(row: dict[str, Any]) -> str:
    return f"{row.get('prompt', '')} {row.get('result', '')}"


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)


def record_outcome(prompt: str, result: str, agent: str = "", tenant: str | None = None) -> dict[str, Any]:
    rows = _rows(tenant)
    # Embed the intent (prompt) plus a short result preview: embedding the full
    # result made similar tasks with different outputs fail to match.
    text = f"{prompt} {str(result or '')[:800]}"
    vec = _embed([text[:3000]])

    # Consolidation: near-identical episodes update the existing record
    # instead of growing the store with duplicates.
    if vec is not None:
        for row in rows:
            stored = row.get("embedding")
            if not isinstance(stored, list) or len(stored) != int(vec.shape[1]):
                continue
            if _cosine(vec[0], np.array(stored, dtype=np.float32)) >= _DUP_COSINE:
                row.update({
                    "prompt": str(prompt or row.get("prompt", ""))[:4000],
                    "result": str(result or "")[:20000],
                    "agent": str(agent or row.get("agent", ""))[:120],
                    "updated_at": now_iso(),
                    "hits": int(row.get("hits") or 0) + 1,
                    "embedding": vec[0].tolist(),
                })
                _save(rows, tenant)
                _kg_outcome_capture(prompt, result, agent, tenant)
                return row

    row = {
        "id": new_id(),
        "prompt": str(prompt or "")[:4000],
        "result": str(result or "")[:20000],
        "agent": str(agent or "")[:120],
        "tenant_id": str(tenant or ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "hits": 0,
        "embedding": vec[0].tolist() if vec is not None else [],
    }
    rows.insert(0, row)
    _save(rows, tenant)
    _kg_outcome_capture(prompt, result, agent, tenant)
    return row


def _tfidf_scores(query: str, rows: list[dict[str, Any]]) -> np.ndarray:
    docs = [_doc_text(r) for r in rows] + [query]
    counts = [Counter(_tokenize(d)) for d in docs]
    vocab: dict[str, int] = {}
    for c in counts:
        for token in c:
            vocab.setdefault(token, len(vocab))
    matrix = np.zeros((len(docs), max(1, len(vocab))), dtype=np.float32)
    df = Counter()
    for c in counts:
        for token in c:
            df[token] += 1
    for i, c in enumerate(counts):
        for token, freq in c.items():
            matrix[i, vocab[token]] = (1 + math.log(freq)) * (math.log((1 + len(docs)) / (1 + df[token])) + 1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    matrix = matrix / norms
    return matrix[:-1] @ matrix[-1]


def _tfidf_search(query: str, rows: list[dict[str, Any]], limit: int, min_score: float) -> list[dict[str, Any]]:
    scores = _tfidf_scores(query, rows)
    out = []
    for i in np.argsort(-scores)[: max(1, min(limit, 25))]:
        score = float(scores[i])
        if score < min_score:
            continue
        row = dict(rows[int(i)])
        row["score"] = round(score, 4)
        row["result_preview"] = str(row.get("result", ""))[:400]
        out.append(row)
    return out


def search(query: str, tenant: str | None = None, limit: int = 5, min_score: float = 0.12) -> list[dict[str, Any]]:
    rows = _rows(tenant)
    if not rows or not str(query or "").strip():
        return []
    q_vec = _embed([str(query)[:2000]])
    if q_vec is not None:
        dim = int(q_vec.shape[1])
        missing = [r for r in rows if not isinstance(r.get("embedding"), list) or len(r.get("embedding") or []) != dim]
        if missing:
            got = _embed([_doc_text(r)[:6000] for r in missing])
            if got is not None:
                for r, v in zip(missing, got):
                    r["embedding"] = v.tolist()
                _save(rows, tenant)
        lexical = _tfidf_scores(query, rows)
        scored = []
        for idx, r in enumerate(rows):
            emb = r.get("embedding")
            if not isinstance(emb, list) or len(emb) != dim:
                continue
            # Hybrid: meaning from embeddings, precision from exact terms.
            score = 0.7 * _cosine(q_vec[0], np.array(emb, dtype=np.float32)) + 0.3 * float(np.clip(lexical[idx], 0, 1))
            scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        out = []
        for score, r in scored[: max(1, min(limit, 25))]:
            if score < max(min_score, 0.25):
                continue
            row = dict(r)
            row["score"] = round(score, 4)
            row["result_preview"] = str(row.get("result", ""))[:400]
            out.append(row)
        if out:
            return out
    return _tfidf_search(query, rows, limit, min_score)


def _kg_outcome_capture(prompt: str, result: str, agent: str, tenant: str | None) -> None:
    """Mirror a completed task into the tenant knowledge graph (best effort).

    Deliberately does NOT extract entities/relations from the raw prompt or
    result transcript: that minted junk nodes ("Creates Markdown", "Bearer",
    truncated sentences) with transcript text stuffed into the edge fact.
    The full prompt/result live in this outcome store (searchable, reusable);
    the graph gets exactly one clean edge — agent --completed_task--> topic —
    where topic is a short keyword slug of the prompt. Real knowledge
    relations ("X uses Y") belong to the trusted-facts/candidates path.
    """
    try:
        from . import knowledge_graph

        knowledge_graph.use_tenant(tenant)
        entities: list[dict[str, Any]] = []
        relations: list[dict[str, Any]] = []
        if agent:
            entities.append({"name": agent, "type": "agent"})
            topic = _outcome_topic(prompt)
            if topic and topic.lower() != str(agent).lower():
                relations.append({
                    "from": agent, "to": topic, "relation": "completed_task",
                    "fact": f"{agent} completed a task about {topic}",
                })
        knowledge_graph.remember_knowledge(None, entities, relations)
    except Exception:
        pass


def reuse_block(query: str, tenant: str | None = None, limit: int = 3) -> str:
    # Graph recall first: relations among entities named in the query.
    try:
        from . import knowledge_graph

        knowledge_graph.use_tenant(tenant)
        graph_items = knowledge_graph.context_for(query, limit=limit)
        if graph_items:
            lines = ["Second Brain knowledge graph (reuse these relationships/approaches):"]
            for item in graph_items:
                lines.append(f"- {item.get('content', '')[:400]}")
            return "\n".join(lines)
    except Exception:
        pass
    hits = search(query, tenant, limit=limit, min_score=0.55)
    if not hits:
        return ""
    lines = ["Second Brain reusable outcomes (reuse/adapt these instead of starting from scratch):"]
    for h in hits:
        lines.append(f"- [{h.get('score')}] Task: {str(h.get('prompt', ''))[:300]}")
        # Include enough of the outcome to reuse the approach, not just a gist.
        lines.append(f"  Result: {str(h.get('result') or h.get('result_preview', ''))[:1200]}")
    # Real reuse telemetry: count every injection, so metrics reflect usage.
    try:
        used = {h.get("id") for h in hits}
        rows = _rows(tenant)
        changed = False
        for row in rows:
            if row.get("id") in used:
                row["hits"] = int(row.get("hits") or 0) + 1
                changed = True
        if changed:
            _save(rows, tenant)
    except Exception:
        pass
    return "\n".join(lines)


def consolidate(tenant: str | None = None) -> dict[str, int]:
    """Merge near-duplicate episodes and drop empty records."""
    rows = _rows(tenant)
    kept: list[dict[str, Any]] = []
    merged = 0
    dim = None
    for row in sorted(rows, key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""), reverse=True):
        if not str(row.get("result") or "").strip():
            continue
        emb = row.get("embedding")
        dup = None
        if isinstance(emb, list) and emb:
            dim = dim or len(emb)
            if len(emb) == dim:
                v = np.array(emb, dtype=np.float32)
                for other in kept:
                    o = other.get("embedding")
                    if isinstance(o, list) and len(o) == dim and _cosine(v, np.array(o, dtype=np.float32)) >= _DUP_COSINE:
                        dup = other
                        break
        if dup is not None:
            dup["hits"] = int(dup.get("hits") or 0) + 1 + int(row.get("hits") or 0)
            merged += 1
        else:
            kept.append(row)
    _save(kept, tenant)
    return {"kept": len(kept), "merged": merged}


def backfill_from_facts(tenant: str | None = None) -> int:
    """Import legacy 'task_outcome' memory facts into the reusable store."""
    from . import second_brain

    added = 0
    for fact in second_brain.list_facts(q="", limit=500, tenant_id=tenant):
        text = str(fact.get("text") or "")
        if not text.startswith("Completed task:"):
            continue
        body = text[len("Completed task:"):].strip()
        if " -> " not in body:
            continue
        prompt, result = body.split(" -> ", 1)
        if any(str(r.get("prompt", ""))[:200] == prompt[:200] for r in _rows(tenant)):
            continue
        record_outcome(prompt, result, "task", tenant)
        added += 1
    if added:
        consolidate(tenant)
    return added
