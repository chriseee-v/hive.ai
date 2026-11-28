"""Review inbox: copies of emails that chats send, with decisions.

The reference board's Review page is not a task-approval list - it is an inbox of
email copies with attachments and two decisions ("Approve" / "Needs changes")
that travel back to the sending chat.  This module keeps the same shape: items
live in a folder, carry metadata, and hold their attachment bytes on disk.
"""
from __future__ import annotations

import base64
import re
from typing import Any

from . import store
from .store import data_dir, new_id, now_iso

FOLDERS = ("inbox", "approved", "removed")
MAX_ATTACHMENTS = 6
MAX_BYTES = 8 * 1024 * 1024
SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _dir() -> Any:
    folder = data_dir() / "review"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _load() -> list[dict[str, Any]]:
    return store.read_json("review.json", [])


def _save(items: list[dict[str, Any]]) -> None:
    store.write_json("review.json", items[:500])


def _meta(item: dict[str, Any]) -> dict[str, Any]:
    return {**item, "attachments": [{key: value for key, value in attachment.items() if key != "content"} for attachment in item.get("attachments", [])]}


def _store_attachment(item_id: str, index: int, name: str, content: bytes) -> dict[str, Any]:
    safe = SAFE.sub("-", name).strip("-")[:80] or f"attachment-{index}"
    folder = _dir() / item_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / safe).write_bytes(content)
    return {"id": new_id(), "name": name[:120], "file": safe, "size": len(content)}


def add(body: dict[str, Any]) -> dict[str, Any]:
    subject = str(body.get("subject") or "").strip()
    if not subject:
        raise ValueError("A review item needs a subject")
    sender = str(body.get("from") or "chat").strip()[:120]
    text = str(body.get("body") or "")[:20000]
    item_id = new_id()
    attachments: list[dict[str, Any]] = []
    raw = body.get("attachments")
    if raw is not None and not isinstance(raw, list):
        raise ValueError("attachments must be a list")
    for index, attachment in enumerate((raw or [])[:MAX_ATTACHMENTS]):
        if not isinstance(attachment, dict):
            raise ValueError("each attachment must be an object")
        name = str(attachment.get("name") or f"attachment-{index}")
        encoded = str(attachment.get("content") or "")
        try:
            content = base64.b64decode(encoded, validate=True)
        except Exception as exc:  # noqa: BLE001 - any decode failure is the same 400
            raise ValueError(f"attachment {name} is not valid base64") from exc
        if len(content) > MAX_BYTES:
            raise ValueError(f"attachment {name} is larger than 8 MB")
        attachments.append(_store_attachment(item_id, index, name, content))
    item = {
        "id": item_id,
        "subject": subject[:200],
        "from": sender,
        "body": text,
        "folder": "inbox",
        "decision": None,
        "decision_note": "",
        "attachments": attachments,
        "source": str(body.get("source") or "api")[:40],
        "thread_id": str(body.get("thread_id") or "")[:80],
        "created_at": now_iso(),
        "decided_at": None,
    }
    items = _load()
    items.insert(0, item)
    _save(items)
    return _meta(item)


def view(folder: str | None = None) -> dict[str, Any]:
    items = _load()
    counts = {name: sum(1 for item in items if item.get("folder") == name) for name in FOLDERS}
    selected = folder if folder in FOLDERS else None
    rows = [item for item in items if selected is None or item.get("folder") == selected]
    rows.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return {"items": [_meta(item) for item in rows], "counts": counts, "folder": selected or "all"}


def get_item(identifier: str) -> dict[str, Any]:
    item = next((entry for entry in _load() if entry.get("id") == identifier), None)
    if not item:
        raise ValueError("Review item was not found")
    return _meta(item)


def decide(identifier: str, decision: str, note: str = "") -> dict[str, Any]:
    if decision not in {"approved", "changes"}:
        raise ValueError("decision must be approved or changes")
    items = _load()
    for index, item in enumerate(items):
        if item.get("id") != identifier:
            continue
        folder = "approved" if decision == "approved" else "inbox"
        items[index] = {**item, "decision": decision, "decision_note": note.strip()[:2000], "folder": folder, "decided_at": now_iso()}
        _save(items)
        return _meta(items[index])
    raise ValueError("Review item was not found")


def apply(body: dict[str, Any]) -> dict[str, Any]:
    op = str(body.get("op") or "").strip()
    identifier = str(body.get("id") or "")

    if op == "decide":
        return {"item": decide(identifier, str(body.get("decision") or "approved"), str(body.get("note") or ""))}

    if op == "move":
        folder = str(body.get("folder") or "inbox")
        if folder not in FOLDERS:
            raise ValueError(f"folder must be one of {', '.join(FOLDERS)}")
        items = _load()
        for index, item in enumerate(items):
            if item.get("id") == identifier:
                items[index] = {**item, "folder": folder}
                _save(items)
                return {"item": _meta(items[index])}
        raise ValueError("Review item was not found")

    if op == "delete":
        items = _load()
        _save([item for item in items if item.get("id") != identifier])
        folder = _dir() / identifier
        if folder.is_dir():
            for path in folder.iterdir():
                path.unlink(missing_ok=True)
            folder.rmdir()
        return {"deleted": identifier}

    raise ValueError("Unknown review action")


def attachment(identifier: str, name: str) -> tuple[bytes, str]:
    item = next((entry for entry in _load() if entry.get("id") == identifier), None)
    if not item:
        raise ValueError("Review item was not found")
    safe = SAFE.sub("-", name).strip("-")[:80]
    path = _dir() / identifier / safe
    if not path.is_file():
        raise ValueError("Attachment was not found")
    return path.read_bytes(), str(item.get("from") or "")
