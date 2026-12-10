"""Provider-neutral mail adapter.

When no OAuth client is configured, endpoints return 501/404 so the deck can
show an honest "Mail connection is not available" state. With Gmail OAuth
configured (GOOGLE_CLIENT_ID/SECRET), it supports connect, list, actions and
send through the Gmail REST API. Tokens are kept server-side only.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any

from . import store

SCOPES = "https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/gmail.send"
GMAIL_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GMAIL_TOKEN = "https://oauth2.googleapis.com/token"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"


def _dir() -> Path:
    p = store.data_dir() / "mail"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _accounts_path() -> Path:
    return _dir() / "accounts.json"


def configured() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())


def _read() -> dict[str, Any]:
    try:
        return json.loads(_accounts_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict[str, Any]) -> None:
    tmp = _accounts_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _accounts_path())


def accounts(owner_id: str | None = None) -> list[dict[str, Any]]:
    """List only the caller's accounts.

    owner_id=None is the owner/global view. A regular tenant passes its own
    tenant id; accounts without an owner_id (legacy records) are never exposed
    to a regular tenant. See security_best_practices_report.md F-02.
    """
    rows = []
    for acc in _read().values():
        if not str(acc.get("id") or ""):
            continue
        if owner_id is not None and str(acc.get("owner_id") or "") != str(owner_id):
            continue
        rows.append({
            "id": acc["id"], "address": acc.get("address", ""), "name": acc.get("name"),
            "provider": acc.get("provider", "gmail"),
            "status": "error" if acc.get("error") else "connected",
            **({"error": acc["error"]} if acc.get("error") else {}),
        })
    return rows


def authorize_url(provider: str, return_url: str, owner_id: str = "") -> str:
    if provider != "gmail" or not configured():
        raise RuntimeError("NOT_CONFIGURED")
    state = secrets.token_urlsafe(24)
    pending = _read().setdefault("__pending", {})
    # Bind the OAuth state to the initiating tenant so the callback cannot be
    # used to attach another user's mailbox to an arbitrary account.
    pending[state] = {"t": time.time(), "return_url": return_url, "owner_id": str(owner_id or "")}
    _write(_read())
    params = {
        "client_id": os.getenv("GOOGLE_CLIENT_ID").strip(),
        "redirect_uri": os.getenv("GOOGLE_REDIRECT_URI", "https://hivedeck.perch-kingsnake.ts.net/api/mail/callback").strip(),
        "response_type": "code", "scope": SCOPES, "state": state,
        "access_type": "offline", "prompt": "consent",
    }
    return GMAIL_AUTH + "?" + urllib.parse.urlencode(params)


def _http(url: str, token: str | None = None, method: str = "GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def callback(code: str, state: str) -> str:
    db = _read()
    pending = db.get("__pending", {}).pop(state, None)
    if not pending or time.time() - pending.get("t", 0) > 900:
        raise RuntimeError("Invalid or expired mail sign-in state")
    _write(db)
    payload = {
        "code": code,
        "client_id": os.getenv("GOOGLE_CLIENT_ID").strip(),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET").strip(),
        "redirect_uri": os.getenv("GOOGLE_REDIRECT_URI", "https://hivedeck.perch-kingsnake.ts.net/api/mail/callback").strip(),
        "grant_type": "authorization_code",
    }
    req = urllib.request.Request(GMAIL_TOKEN, data=urllib.parse.urlencode(payload).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=25) as r:
        tok = json.load(r)
    access = tok.get("access_token")
    if not access:
        raise RuntimeError("Gmail did not return an access token")
    st, profile = _http(GMAIL_API + "/profile", access)
    address = profile.get("emailAddress", "unknown") if st == 200 else "unknown"
    aid = secrets.token_hex(6)
    db = _read()
    db[aid] = {"id": aid, "provider": "gmail", "address": address, "access_token": access,
               "refresh_token": tok.get("refresh_token"), "expiry": time.time() + tok.get("expires_in", 3600),
               "owner_id": str(pending.get("owner_id") or "")}
    _write(db)
    return pending.get("return_url") or "https://hivedeck.perch-kingsnake.ts.net/?tab=Inbox"


def _token(aid: str, owner_id: str | None = None) -> str:
    acc = _read().get(aid)
    if not acc or not str(acc.get("id") or ""):
        raise KeyError("Unknown mail account")
    # Object-level authorization: a tenant can only use its own account.
    if owner_id is not None and str(acc.get("owner_id") or "") != str(owner_id):
        raise KeyError("Unknown mail account")
    return acc.get("access_token", "")


def _msg(row: dict[str, Any]) -> dict[str, Any]:
    headers = {h.get("name", "").lower(): h.get("value", "") for h in row.get("payload", {}).get("headers", [])}
    labels = row.get("labelIds") or []
    folder = "trash" if "TRASH" in labels else "archive" if "ARCHIVE" in labels else "sent" if "SENT" in labels else "drafts" if "DRAFT" in labels else "inbox"
    att = []
    def walk(parts):
        for part in parts or []:
            if part.get("filename"):
                att.append({"id": part.get("attachmentId", part.get("filename")), "name": part["filename"], "size": int(part.get("body", {}).get("size") or 0)})
            walk(part.get("parts"))
    walk(row.get("payload", {}).get("parts"))
    snippet = row.get("snippet", "")
    return {
        "id": row["id"], "subject": headers.get("subject", "(no subject)"),
        "from": headers.get("from", ""), "to": [headers.get("to", "")],
        "body": snippet, "preview": snippet[:160], "received_at": row.get("internalDate", "0"),
        "folder": folder, "unread": "UNREAD" in labels, "starred": "STARRED" in labels,
        "attachments": att,
    }


def messages(aid: str, folder: str = "inbox", cursor: str | None = None, limit: int = 30,
             owner_id: str | None = None) -> dict[str, Any]:
    token = _token(aid, owner_id)
    q = ""
    if folder in {"inbox", "starred", "sent", "drafts", "archive", "trash"}:
        q = "label:" + folder.upper()
    params = {"maxResults": limit, "q": q}
    if cursor:
        params["pageToken"] = cursor
    url = GMAIL_API + "/messages?" + urllib.parse.urlencode(params)
    st, data = _http(url, token)
    if st != 200:
        raise RuntimeError("Could not list Gmail messages")
    rows = [_msg(m) for m in data.get("messages", [])]
    return {"messages": rows, "counts": {"inbox": len(rows)}, "next_cursor": data.get("nextPageToken")}


def action(aid: str, mid: str, op: str, owner_id: str | None = None) -> dict[str, Any]:
    token = _token(aid, owner_id)
    add = []
    remove = []
    mapping = {"read": (["UNREAD"], []), "unread": ([], ["UNREAD"]),
               "star": ([], ["STARRED"]), "unstar": (["STARRED"], []),
               "archive": (["INBOX"], ["ARCHIVE"]), "delete": ([], ["TRASH"])}
    if op not in mapping:
        raise ValueError("Unknown mail action")
    radd, rremove = mapping[op]
    remove += rremove
    add += radd
    body = {"addLabelIds": add, "removeLabelIds": remove}
    st, data = _http(f"{GMAIL_API}/messages/{mid}/modify", token, "POST", body)
    return {"ok": st == 200, "result": data}


def attachment(aid: str, mid: str, attachment_id: str, owner_id: str | None = None) -> tuple[bytes, str]:
    token = _token(aid, owner_id)
    st, data = _http(f"{GMAIL_API}/messages/{mid}/attachments/{attachment_id}", token)
    if st != 200 or not data.get("data"):
        raise RuntimeError("Attachment not found")
    return base64.urlsafe_b64decode(data["data"] + "==="), data.get("name") or "attachment"


def send(aid: str, to: list[str], subject: str, body: str, reply_to: str | None = None,
         owner_id: str | None = None) -> dict[str, Any]:
    token = _token(aid, owner_id)
    acc = _read().get(aid, {})
    sender = acc.get("address", "me")
    lines = [f"From: {sender}", "To: " + ", ".join(to), f"Subject: {subject}", "MIME-Version: 1.0", "Content-Type: text/plain; charset=UTF-8", "", body]
    raw = base64.urlsafe_b64encode("\r\n".join(lines).encode()).decode()
    payload = {"raw": raw}
    if reply_to:
        payload["threadId"] = reply_to
    st, data = _http(GMAIL_API + "/messages/send", token, "POST", payload)
    return {"id": data.get("id"), "status": "sent" if st == 200 else "queued"}
