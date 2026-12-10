"""Hybrid ranking for account memories.

Embeddings when the local ONNX model is available, lexical overlap otherwise.
Ranking is an optimization, never a dependency: it degrades quietly and the
caller still receives every memory in a deterministic order.
"""

from __future__ import annotations

import re
from typing import Any

from . import brain_vector

_STOP = {
    "the", "and", "for", "with", "that", "this", "what", "when", "where", "how",
    "does", "did", "can", "you", "your", "please", "tell", "about", "from",
    "have", "has", "was", "were", "are", "is", "my", "me", "i", "we", "our",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", str(text or "").lower()) if t not in _STOP]


def lexical_score(query: str, text: str) -> float:
    """Fraction of query terms present, with a small bonus for exact phrase."""
    wanted = set(_tokens(query))
    if not wanted:
        return 0.0
    found = wanted & set(_tokens(text))
    score = len(found) / len(wanted)
    phrase = " ".join(_tokens(query))
    if phrase and phrase in " ".join(_tokens(text)):
        score += 0.25
    return min(1.0, score)


def rank_memories(query: str, memories: list[dict[str, Any]], limit: int = 12) -> list[dict[str, Any]]:
    """Order memories by relevance to the query; keeps unranked rows only if asked."""
    if not memories:
        return []
    limit = max(1, min(int(limit), len(memories)))
    query = str(query or "").strip()
    if not query:
        return memories[:limit]
    texts = [f"{m.get('memory_key', '')} {m.get('content', '')}"[:2000] for m in memories]
    lexical = [lexical_score(query, text) for text in texts]
    vectors = brain_vector.embed([query[:2000]] + texts)
    if vectors is not None and len(vectors) == len(texts) + 1:
        # Vectors are normalized, so the dot product is cosine similarity.
        semantic = vectors[1:] @ vectors[0]
        scores = [0.75 * float(s) + 0.25 * l for s, l in zip(semantic, lexical)]
    else:
        scores = lexical
    order = sorted(range(len(memories)), key=lambda index: scores[index], reverse=True)
    ranked: list[dict[str, Any]] = []
    for index in order[:limit]:
        row = dict(memories[index])
        row["score"] = round(float(scores[index]), 4)
        ranked.append(row)
    return ranked
