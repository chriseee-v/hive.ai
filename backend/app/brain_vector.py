"""Vector-like retrieval over Hivedeck's Second Brain task outcomes.

Uses TF-IDF cosine similarity (numpy) so the orchestrator can reuse prior work
instead of repeating a task from scratch. No external service or model needed.
"""
from __future__ import annotations

import math
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from . import store
from .store import new_id, now_iso

_FILE = "brain_task_outcomes.json"
_STOP = {
    "the", "and", "for", "with", "what", "that", "this", "you", "your", "about", "please",
    "have", "from", "into", "just", "like", "make", "can", "does", "are", "was", "were",
    "will", "would", "should", "tell", "give", "need", "using", "use", "how", "when",
}


def _tokenize(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2 and w not in _STOP]
    bigrams = [f"{a}_{b}" for a, b in zip(words, words[1:])]
    return words + bigrams


def _rows(tenant: str | None = None) -> list[dict[str, Any]]:
    data = store.read_json(_FILE, []) or []
    if not isinstance(data, list):
        return []
    if tenant:
        data = [r for r in data if isinstance(r, dict) and (r.get("tenant_id") or "") == tenant]
    return [r for r in data if isinstance(r, dict)]


def record_outcome(prompt: str, result: str, agent: str = "", tenant: str | None = None) -> dict[str, Any]:
    rows = _rows()
    row = {
        "id": new_id(),
        "prompt": str(prompt or "")[:4000],
        "result": str(result or "")[:20000],
        "agent": str(agent or "")[:120],
        "tenant_id": str(tenant or ""),
        "created_at": now_iso(),
    }
    rows.insert(0, row)
    store.write_json(_FILE, rows[:1000])
    return row


def _vectors(query: str, rows: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    docs = [f"{r.get('prompt','')} {r.get('result','')}" for r in rows] + [query]
    counts = [Counter(_tokenize(d)) for d in docs]
    vocab: dict[str, int] = {}
    for c in counts:
        for token in c:
            if token not in vocab:
                vocab[token] = len(vocab)
    n_docs = len(docs)
    matrix = np.zeros((n_docs, max(1, len(vocab))), dtype=np.float32)
    df = Counter()
    for c in counts:
        for token in c:
            df[token] += 1
    for i, c in enumerate(counts):
        for token, freq in c.items():
            idf = math.log((1 + n_docs) / (1 + df[token])) + 1
            matrix[i, vocab[token]] = (1 + math.log(freq)) * idf
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    matrix = matrix / norms
    return matrix[:-1], matrix[-1]


def search(query: str, tenant: str | None = None, limit: int = 5, min_score: float = 0.12) -> list[dict[str, Any]]:
    rows = _rows(tenant)
    if not rows or not str(query or "").strip():
        return []
    doc_vecs, q_vec = _vectors(query, rows)
    if not doc_vecs.size:
        return []
    scores = doc_vecs @ q_vec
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


def reuse_block(query: str, tenant: str | None = None, limit: int = 3) -> str:
    hits = search(query, tenant, limit=limit, min_score=0.2)
    if not hits:
        return ""
    lines = ["Second Brain reusable outcomes (reuse/adapt these instead of starting from scratch):"]
    for h in hits:
        lines.append(f"- [{h.get('score')}] Task: {h.get('prompt','')[:300]}")
        lines.append(f"  Result: {h.get('result_preview','')[:500]}")
    return "\n".join(lines)

def backfill_from_facts(tenant: str | None = None) -> int:
    """One-time import of legacy 'task_outcome' memory facts into the vector store."""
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
        existing = _rows(tenant)
        if any(str(r.get("prompt", ""))[:200] == prompt[:200] for r in existing):
            continue
        record_outcome(prompt, result, "task", tenant)
        added += 1
    return added
