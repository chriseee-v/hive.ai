"""Read T3 Code's provider caches so the deck can offer real model choices.

T3 Code stores the models it discovers for each provider in
``~/.t3/caches/<provider>.json``.  The swarm chat used to build its model
dropdown from the models already saved on agents, which collapsed every
opencode agent to a single choice.  These helpers expose the actual catalog.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def cache_dir() -> Path:
    configured = os.getenv("COMMAND_CENTRE_T3_CACHE_DIR", "").strip()
    return Path(configured) if configured else Path.home() / ".t3" / "caches"


def _path(provider: str) -> Path:
    if not SAFE_NAME.match(provider or ""):
        raise ValueError("Invalid provider name")
    return cache_dir() / f"{provider}.json"


def models(provider: str) -> dict[str, Any]:
    """Return the real model slugs for a provider from T3 Code's cache."""
    try:
        path = _path(provider)
    except ValueError as exc:
        return {"provider": provider, "models": [], "available": False, "error": str(exc)}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "provider": provider,
            "models": [],
            "available": False,
            "error": f"Provider cache unavailable ({type(exc).__name__})",
        }
    if not isinstance(data, dict):
        return {"provider": provider, "models": [], "available": False, "error": "Invalid cache format"}

    slugs: list[str] = []
    for item in data.get("models") or []:
        if isinstance(item, str) and item.strip():
            slugs.append(item.strip())
        elif isinstance(item, dict):
            slug = str(item.get("slug") or item.get("id") or "").strip()
            if slug:
                slugs.append(slug)
    slugs = list(dict.fromkeys(slugs))
    return {
        "provider": provider,
        "display_name": str(data.get("displayName") or provider),
        "checked_at": str(data.get("checkedAt") or ""),
        "source": str(path),
        "models": slugs,
        "available": True,
        "error": None,
    }


def providers() -> list[dict[str, Any]]:
    """Providers with a readable T3 cache on this host."""
    out: list[dict[str, Any]] = []
    try:
        paths = sorted(cache_dir().glob("*.json"))
    except OSError:
        return out
    for path in paths:
        name = path.stem
        if not SAFE_NAME.match(name):
            continue
        row = models(name)
        if row["available"] and row["models"]:
            out.append({"id": name, "display_name": row["display_name"], "count": len(row["models"])})
    return out
