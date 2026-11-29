"""Supabase cloud storage: profiles, invites and logs.

Uses PostgREST with the service-role key (SUPABASE_SECRET_KEY). If the tables
have not been created yet, writes fall back to local JSONL files so nothing
breaks. Auth itself only needs the publishable key.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import store

SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL", "")).rstrip("/")
PUBLISHABLE = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("VITE_SUPABASE_PUBLISHABLE_KEY", "")).strip()
SECRET = os.getenv("SUPABASE_SECRET_KEY", "").strip()

_LOG_QUEUE: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=2000)
_LOCAL = "cloud-fallback.jsonl"


def configured() -> bool:
    return bool(SUPABASE_URL and (SECRET or PUBLISHABLE))


def _request(method: str, path: str, body=None, service: bool = True, params=None):
    if not configured():
        raise RuntimeError("Supabase is not configured")
    key = SECRET if service and SECRET else PUBLISHABLE
    url = SUPABASE_URL + path
    if params:
        from urllib.parse import urlencode
        url += "?" + urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    headers = {"apikey": key, "Accept": "application/json"}
    if data:
        headers["Content-Type"] = "application/json"
    if service and SECRET:
        headers["Authorization"] = "Bearer " + SECRET
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def auth_request(method: str, path: str, body=None, token: str | None = None):
    """Auth endpoints use the publishable key; a user token is optional."""
    if not SUPABASE_URL or not PUBLISHABLE:
        raise RuntimeError("Supabase auth is not configured")
    url = SUPABASE_URL + "/auth/v1" + path
    data = json.dumps(body).encode() if body is not None else None
    headers = {"apikey": PUBLISHABLE, "Accept": "application/json"}
    if data:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def signup(email: str, password: str, display_name: str = ""):
    status, data = auth_request("POST", "/signup", {"email": email, "password": password,
                                                    "data": {"display_name": display_name}})
    return status, data


def login(email: str, password: str):
    return auth_request("POST", "/token?grant_type=password", {"email": email, "password": password})


def user(token: str):
    return auth_request("GET", "/user", token=token)


def _local_append(row: dict[str, Any]) -> None:
    path = store.data_dir() / _LOCAL
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def save_invite(record: dict[str, Any]) -> None:
    row = {
        "code": record["code"],
        "url": record["url"],
        "owner_id": record.get("owner_id"),
        "machine_label": record.get("machine_label", ""),
        "expires_at": record.get("expires_at"),
    }
    try:
        status, result = _request("POST", "/rest/v1/hivedeck_invites", row,
                                  params={"on_conflict": "code"})
        if status >= 400:
            raise RuntimeError(str(result))
        return
    except Exception:
        _local_append({"kind": "invite", **row})


def get_invite(code: str) -> dict[str, Any] | None:
    try:
        status, rows = _request("GET", "/rest/v1/hivedeck_invites",
                                params={"code": "eq." + code, "select": "*", "limit": "1"})
        if status == 200 and rows:
            return rows[0]
    except Exception:
        pass
    try:
        for line in (store.data_dir() / _LOCAL).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("kind") == "invite" and row.get("code") == code:
                return row
    except Exception:
        pass
    return None


def queue_log(source: str, level: str, message: str, metadata=None, user_id=None) -> None:
    try:
        _LOG_QUEUE.put_nowait({
            "ts": datetime.now(timezone.utc).isoformat(),
            "source": source[:40],
            "level": level[:16],
            "message": str(message)[:2000],
            "metadata": metadata or {},
            "user_id": user_id,
        })
    except queue.Full:
        pass


def _flush():
    batch = []
    while True:
        try:
            batch.append(_LOG_QUEUE.get(timeout=5))
        except queue.Empty:
            if batch:
                _flush_batch(batch)
                batch = []
            continue
        while len(batch) < 100:
            try:
                batch.append(_LOG_QUEUE.get_nowait())
            except queue.Empty:
                break
        if batch:
            _flush_batch(batch)
            batch = []


def _flush_batch(batch):
    try:
        status, _ = _request("POST", "/rest/v1/hivedeck_logs", batch,
                             params={"columns": "ts,source,level,message,metadata,user_id"})
        if status < 400:
            return
    except Exception:
        pass
    for row in batch:
        try:
            _local_append({"kind": "log", **row})
        except Exception:
            pass


_started = False


def start_shipper():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_flush, daemon=True).start()


class LogHandler(logging.Handler):
    def emit(self, record):
        try:
            queue_log("backend", record.levelname.lower(), record.getMessage())
        except Exception:
            pass
