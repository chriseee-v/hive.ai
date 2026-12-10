"""One-time pairing for browser clients on a trusted LAN or Tailscale network."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_lock = threading.Lock()


def _path() -> Path:
    path = Path(os.getenv("COMMAND_CENTRE_REMOTE_PAIRING_FILE", "").strip() or (Path(__file__).resolve().parents[2] / ".run" / "remote-pairing.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"pending": {}, "tokens": []}
    except (OSError, json.JSONDecodeError):
        return {"pending": {}, "tokens": []}


def _save(data: dict[str, Any]) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(_path())


def _prune(data: dict[str, Any]) -> None:
    now = int(time.time())
    data.setdefault("pending", {})
    data["pending"] = {key: value for key, value in data["pending"].items() if int(value.get("expires_at", 0)) > now}
    data["tokens"] = [item for item in data.get("tokens", []) if int(item.get("expires_at", 0)) > now]


def start(device_name: str = "iPad", ip: str = "", ua: str = "") -> dict[str, Any]:
    with _lock:
        data = _load(); _prune(data)
        request_id = str(uuid.uuid4())
        code = f"{secrets.randbelow(1_000_000):06d}"
        data["pending"][request_id] = {
            "device_name": device_name.strip()[:80] or "Browser device",
            "code": code,
            "token": secrets.token_urlsafe(32),
            "ip": str(ip or "")[:80],
            "ua": str(ua or "")[:300],
            "created_at": int(time.time()),
            "expires_at": int(time.time()) + 300,
            "approved": False,
        }
        _save(data)
        return {"request_id": request_id, "code": code, "expires_at": data["pending"][request_id]["expires_at"], "state": "waiting_for_approval"}


def approve(code: str, *, user_id: str = "", user_email: str = "", tenant_id: str = "") -> dict[str, Any]:
    """Approve one pending pairing. The approving identity is bound to the
    resulting token, so a paired device can only ever act as that person."""
    with _lock:
        data = _load(); _prune(data)
        for request_id, item in data["pending"].items():
            if secrets.compare_digest(str(item.get("code", "")), str(code).strip()):
                item["approved"] = True
                item["approved_by"] = {
                    "user_id": str(user_id or "")[:200],
                    "user_email": str(user_email or "")[:200],
                    "tenant_id": str(tenant_id or "")[:200],
                    "at": int(time.time()),
                }
                _save(data)
                return {"state": "approved", "request_id": request_id, "device_name": item.get("device_name"), "expires_at": item.get("expires_at")}
        return {"state": "not_found"}


def deny(code: str) -> dict[str, Any]:
    """Cancel one pending pairing request by its code."""
    with _lock:
        data = _load(); _prune(data)
        for request_id, item in list(data["pending"].items()):
            if secrets.compare_digest(str(item.get("code", "")), str(code).strip()):
                del data["pending"][request_id]
                _save(data)
                return {"state": "denied", "device_name": item.get("device_name")}
        return {"state": "not_found"}


def pending() -> list[dict[str, Any]]:
    """The pairing requests waiting for approval, newest first."""
    with _lock:
        data = _load(); _prune(data); _save(data)
        return sorted(
            (
                {
                    "request_id": request_id,
                    "code": item.get("code"),
                    "device_name": item.get("device_name"),
                    "ip": item.get("ip") or "",
                    "ua": item.get("ua") or "",
                    "ts": item.get("created_at"),
                    "exp": item.get("expires_at"),
                }
                for request_id, item in data["pending"].items()
                if not item.get("approved")
            ),
            key=lambda item: -(item.get("ts") or 0),
        )


def poll(request_id: str, code: str) -> dict[str, Any]:
    with _lock:
        data = _load(); _prune(data)
        item = data["pending"].get(request_id)
        if not item or not secrets.compare_digest(str(item.get("code", "")), str(code).strip()):
            _save(data); return {"state": "not_found"}
        if not item.get("approved"):
            _save(data); return {"state": "waiting_for_approval", "expires_at": item.get("expires_at")}
        token = str(item["token"])
        expires_at = int(time.time()) + 30 * 24 * 3600
        bound = item.get("approved_by") or {}
        data["tokens"].append({
            "hash": hashlib.sha256(token.encode()).hexdigest(),
            "device_name": item.get("device_name"),
            "created_at": int(time.time()),
            "expires_at": expires_at,
            "user_id": bound.get("user_id", ""),
            "user_email": bound.get("user_email", ""),
            "tenant_id": bound.get("tenant_id", ""),
        })
        del data["pending"][request_id]
        _save(data)
        return {"state": "paired", "token": token, "device_name": item.get("device_name"), "expires_at": expires_at}


def issue(device_name: str = "Browser device", ip: str = "", ua: str = "", *, user_id: str = "", user_email: str = "", tenant_id: str = "") -> dict[str, Any]:
    """Create a paired token without a code (used when rotating every device out)."""
    token = secrets.token_urlsafe(32)
    expires_at = int(time.time()) + 30 * 24 * 3600
    with _lock:
        data = _load(); _prune(data)
        data["tokens"].append({
            "hash": hashlib.sha256(token.encode()).hexdigest(),
            "device_name": device_name.strip()[:80] or "Browser device",
            "ip": str(ip or "")[:80],
            "ua": str(ua or "")[:300],
            "created_at": int(time.time()),
            "expires_at": expires_at,
            "user_id": str(user_id or "")[:200],
            "user_email": str(user_email or "")[:200],
            "tenant_id": str(tenant_id or "")[:200],
        })
        _save(data)
    return {"state": "paired", "token": token, "device_name": device_name, "expires_at": expires_at}


def token_record(value: str) -> dict[str, Any] | None:
    """The stored record for a paired token, including its bound identity."""
    if not value:
        return None
    digest = hashlib.sha256(value.encode()).hexdigest()
    with _lock:
        data = _load(); _prune(data); _save(data)
        for item in data.get("tokens", []):
            if secrets.compare_digest(str(item.get("hash", "")), digest):
                return dict(item)
    return None


def valid_token(value: str) -> bool:
    return token_record(value) is not None


def revoke_hash_prefix(prefix: str) -> int:
    """Revoke every paired token whose stored hash starts with this prefix (a device's short id)."""
    if not prefix:
        return 0
    with _lock:
        data = _load()
        kept = [item for item in data.get("tokens", []) if not str(item.get("hash", "")).startswith(prefix)]
        removed = len(data.get("tokens", [])) - len(kept)
        if removed:
            data["tokens"] = kept
            _save(data)
        return removed


def revoke_all() -> dict[str, Any]:
    """Revoke every paired browser token and cancel pending pairing requests."""
    with _lock:
        data = _load()
        count = len(data.get("tokens", []))
        pending = len(data.get("pending", {}))
        data["tokens"] = []
        data["pending"] = {}
        _save(data)
        return {"revoked_tokens": count, "cancelled_requests": pending}
