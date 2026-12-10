"""Tracked GitHub repositories with live star counts.

Simple watchlist stored as JSON. Each entry is refreshed on demand or when
listed (with a small staleness window) by hitting the public GitHub repo API.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from . import github_repos, store

FILE = "github-stars.json"
STALE_S = 300  # refresh cached counts after 5 minutes on list


def _load() -> list[dict[str, Any]]:
    data = store.read_json(FILE, [])
    return data if isinstance(data, list) else []


def _save(rows: list[dict[str, Any]]) -> None:
    store.write_json(FILE, rows)


def _normalize(url_or_repo: str) -> tuple[str, str, str]:
    raw = (url_or_repo or "").strip()
    # Accept owner/repo shorthand
    if raw and "/" in raw and "github.com" not in raw and not raw.startswith("http"):
        parts = raw.split("/")
        if len(parts) == 2 and all(parts):
            owner, repo = parts[0], parts[1].removesuffix(".git")
            return owner, repo, f"https://github.com/{owner}/{repo}"
    owner, repo = github_repos.parse_repo(raw)
    return owner, repo, f"https://github.com/{owner}/{repo}"


def _fetch(owner: str, repo: str) -> dict[str, Any]:
    meta = github_repos._github_meta(owner, repo)  # noqa: SLF001 - shared helper
    return {
        "stars": meta.get("stars"),
        "forks": meta.get("forks"),
        "language": meta.get("language"),
        "description": meta.get("description"),
        "updated_at": meta.get("updated_at"),
        "fetched_at": int(time.time()),
        "error": None if meta else "Could not fetch from GitHub",
    }


def _visible(row: dict[str, Any], tenant_id: str, is_owner: bool) -> bool:
    owner_tenant = str(row.get("tenant_id") or "")
    return owner_tenant == tenant_id or (is_owner and not owner_tenant)


def list_repos(refresh: bool = False, tenant_id: str = "", is_owner: bool = False) -> dict[str, Any]:
    all_rows = _load()
    rows = [r for r in all_rows if _visible(r, tenant_id, is_owner)]
    now = int(time.time())
    changed = False
    for row in rows:
        fetched = int(row.get("fetched_at") or 0)
        if refresh or not fetched or now - fetched > STALE_S:
            try:
                row.update(_fetch(str(row["owner"]), str(row["repo"])))
            except Exception as exc:  # pragma: no cover - defensive
                row["error"] = str(exc)[:200]
                row["fetched_at"] = now
            changed = True
    if changed:
        _save(all_rows)
    rows_sorted = sorted(rows, key=lambda r: (-(r.get("stars") or -1), str(r.get("repo") or "").lower()))
    total = sum(int(r.get("stars") or 0) for r in rows_sorted)
    return {"repos": rows_sorted, "total_stars": total, "count": len(rows_sorted)}


def add_repo(url_or_repo: str, tenant_id: str = "") -> dict[str, Any]:
    owner, repo, url = _normalize(url_or_repo)
    rows = _load()
    key = f"{owner.lower()}/{repo.lower()}"
    for row in rows:
        if str(row.get("tenant_id") or "") == tenant_id and f"{str(row.get('owner','')).lower()}/{str(row.get('repo','')).lower()}" == key:
            row.update(_fetch(owner, repo))
            _save(rows)
            return row
    row: dict[str, Any] = {
        "id": store.new_id(),
        "owner": owner,
        "repo": repo,
        "url": url,
        "added_at": store.now_iso(),
        "tenant_id": tenant_id,
    }
    row.update(_fetch(owner, repo))
    rows.append(row)
    _save(rows)
    return row


def remove_repo(repo_id: str, tenant_id: str = "", is_owner: bool = False) -> dict[str, Any]:
    rows = _load()
    kept = [
        r for r in rows
        if not (
            _visible(r, tenant_id, is_owner)
            and (str(r.get("id")) == repo_id or f"{r.get('owner')}/{r.get('repo')}".lower() == repo_id.lower())
        )
    ]
    if len(kept) == len(rows):
        raise KeyError("Repo not found")
    _save(kept)
    return {"ok": True, "id": repo_id}
