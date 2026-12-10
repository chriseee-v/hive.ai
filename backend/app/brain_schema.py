"""Compact, stable record shapes for the Second Brain.

Agents should never have to parse raw JSON blobs, embeddings or 20k-character
task results. Every brain tool returns these normalized records: a short
``summary`` plus an ``id``/``type`` pair that can be passed to
``hivedeck_brain_fetch`` when full detail is genuinely needed.
"""
from __future__ import annotations

import re
from typing import Any

VERSION = 1
SUMMARY_MAX = 280


def _text(value: Any, limit: int = SUMMARY_MAX) -> str:
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    return s[:limit]


def schema() -> dict[str, Any]:
    return {
        "version": VERSION,
        "principle": "query returns compact summaries; fetch returns full detail by id+type",
        "record_types": {
            "fact": {
                "id": "string", "type": "fact", "summary": "<=280 chars",
                "kind": "string", "tags": "string[]", "source": "string", "updated_at": "ISO date",
            },
            "outcome": {
                "id": "string", "type": "outcome", "summary": "<=280 chars (the task)",
                "result_preview": "<=400 chars", "score": "number when ranked", "created_at": "ISO date",
            },
            "note": {
                "id": "string", "type": "note", "area": "sources|wiki", "title": "string",
                "summary": "<=280 chars", "updated_at": "number (mtime)",
            },
        },
        "usage_rules": [
            "Call hivedeck_brain_query once with a short natural-language query instead of reading the whole brain.",
            "Only call hivedeck_brain_fetch for an id you actually need in full.",
            "Results are capped; ask for a larger limit only when necessary.",
            "Embeddings and full result bodies are never returned by query.",
        ],
    }


def fact(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row.get("id") or ""),
        "type": "fact",
        "summary": _text(row.get("summary") or row.get("text")),
        "kind": str(row.get("kind") or "fact"),
        "tags": [str(t) for t in (row.get("tags") or [])][:12],
        "source": str(row.get("source") or ""),
        "updated_at": str(row.get("updated_at") or ""),
    }


def outcome(row: dict[str, Any]) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": str(row.get("id") or ""),
        "type": "outcome",
        "summary": _text(row.get("summary") or row.get("prompt")),
    }
    if "score" in row:
        item["score"] = row.get("score")
    item["result_preview"] = _text(row.get("result_preview") or row.get("result"), 400)
    if row.get("created_at"):
        item["created_at"] = str(row.get("created_at"))
    return item


def note(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row.get("id") or ""),
        "type": "note",
        "area": str(row.get("area") or "sources"),
        "title": str(row.get("title") or ""),
        "summary": _text(row.get("snippet") or row.get("summary")),
        "updated_at": row.get("updated_at"),
    }


def envelope(query: str, items: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    kept = items[:limit]
    return {
        "format_version": VERSION,
        "query": str(query or ""),
        "count": len(kept),
        "items": kept,
        "hint": "Use hivedeck_brain_fetch with type+id only for records you need in full.",
    }
