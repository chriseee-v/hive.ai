"""Who is signed in to the Command Centre, one pass per device, plus the Audit trail.

The pairing flow in :mod:`remote_pairing` already issues one random token per
browser.  This module keeps the human-facing record around those tokens: the
address and browser it was seen from, when it first signed in and when it was
last seen, how many live streams or screen views it holds.  Only the SHA-256 of
a token is stored (pairing already never saves the raw pass).  Logging a device
out removes its token, so its next request is refused.

Three append-only files sit next to the JSON:

* ``audit.jsonl``   – sign-ins, wrong keys, new addresses, log-outs, pairing.
* ``actions.jsonl`` – one small, safe line per change through the API, and the
  pages a device opened (90 days, size-capped).

Every field written here is chosen by name; titles, notes, chat text, passwords,
OTPs and keys never reach the trail.  The reference behaviour is documented in
``docs/AUDIT.md`` and this port keeps its semantics on Windows.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import remote_pairing, store

KEEP_LOG = 2000
IDLE_DAYS = 90
TOUCH = 60
MAX_DAYS = 30

ACTS_DAYS = 90
ACTS_MAX = 8 * 1024 * 1024

SAFE = ("do", "cmd", "op", "action", "target", "on", "kind", "id", "all", "all_read", "read", "removed", "value")
_WORD = re.compile(r"[\w.:#/+ -]{1,40}")
_ROUTE = re.compile(r"#?[\w/-]{0,40}")

_lock = threading.RLock()
_alock = threading.Lock()
_pruned = 0.0
_live: dict[str, dict[str, int]] = {}


def _now() -> float:
    return time.time()


def _sessions_file() -> Path:
    return store.data_dir() / "sessions.json"


def _audit_file() -> Path:
    return store.data_dir() / "audit.jsonl"


def _actions_file() -> Path:
    return store.data_dir() / "actions.jsonl"


def _h(token: str) -> str:
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def net_of(ip: str) -> str:
    """The network a pass is tied to: the /24 of IPv4, the /64 of IPv6, else the value itself."""
    try:
        address = ipaddress.ip_address(str(ip or ""))
    except ValueError:
        return str(ip or "")
    if address.version == 6 and address.ipv4_mapped:
        address = address.ipv4_mapped
    return str(ipaddress.ip_network((address, 24 if address.version == 4 else 64), strict=False))


def ua_short(ua: str | None) -> str:
    """\"Windows · Edge\", \"iPhone · Safari\": enough to tell devices apart."""
    value = str(ua or "")
    system = next(
        (
            name
            for needle, name in (
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Android", "Android"),
                ("Windows", "Windows"),
                ("CrOS", "Chromebook"),
                ("Macintosh", "Mac"),
                ("Linux", "Linux"),
            )
            if needle in value
        ),
        "",
    )
    browser = next(
        (
            name
            for needle, name in (
                ("Edg", "Edge"),
                ("OPR/", "Opera"),
                ("Firefox/", "Firefox"),
                ("HeadlessChrome", "Headless Chrome"),
                ("Chrome/", "Chrome"),
                ("CriOS", "Chrome"),
                ("Safari/", "Safari"),
                ("curl/", "curl"),
                ("python", "python"),
            )
            if needle in value
        ),
        "",
    )
    return " · ".join(part for part in (system, browser) if part) or value[:30]


def _load() -> dict[str, dict[str, Any]]:
    data = store.read_json("sessions.json", {})
    if not isinstance(data, dict):
        return {}
    cut = _now() - IDLE_DAYS * 86400
    return {key: value for key, value in data.items() if isinstance(value, dict) and value.get("last", 0) >= cut}


def _save(records: dict[str, dict[str, Any]]) -> None:
    store.write_json("sessions.json", records)


def _append(path: Path, line: str, cap_bytes: int, cap_lines: int | None = None) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            size = handle.tell()
        if size > cap_bytes:
            lines = path.read_text(encoding="utf-8").splitlines()[-cap_lines:] if cap_lines else []
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            os.replace(tmp, path)
    except OSError:
        pass


def audit(kind: str, ip: str, **kw: Any) -> None:
    line = json.dumps({"ts": round(_now(), 1), "kind": kind, "ip": ip, **kw}, ensure_ascii=False)
    with _lock:
        _append(_audit_file(), line, KEEP_LOG * 400, KEEP_LOG)


def summary(path: str, body: bytes | str | None) -> dict[str, Any]:
    """The small, safe part of a request: {\"op\": \"task.save\", \"task\": \"t12\"} ..."""
    if path == "/api/vnc/login":
        return {"do": "mac-login"}
    if path == "/api/vnc/forget":
        return {"do": "mac-forget"}
    try:
        request = json.loads(body) if body else {}
    except ValueError:
        return {"body": "not json"}
    if not isinstance(request, dict):
        return {}
    out: dict[str, Any] = {}
    for key in SAFE:
        value = request.get(key)
        if isinstance(value, bool) or (isinstance(value, (int, float)) and abs(value) < 1e12):
            out[key] = value
        elif isinstance(value, str) and _WORD.fullmatch(value):
            out[key] = value
    if isinstance(request.get("ids"), list):
        out["ids"] = len(request["ids"])
    for key in ("task", "project", "card", "payment"):
        value = request.get(key)
        if isinstance(value, dict) and isinstance(value.get("id"), str) and _WORD.fullmatch(value["id"]):
            out[key] = value["id"]
    if "otp" in request:
        out["otp"] = bool(request.get("otp"))
    return out


def _prune_actions(now: float) -> None:
    """Drop lines older than 90 days; if still over the cap, keep the newest half."""
    path = _actions_file()
    try:
        lines = path.read_bytes().splitlines()
    except OSError:
        return
    cut, kept = now - ACTS_DAYS * 86400, []
    for line in lines:
        match = re.match(rb'\{"ts": ?([0-9.]+)', line)
        if match and float(match.group(1)) >= cut:
            kept.append(line)
    while kept and sum(len(item) + 1 for item in kept) > ACTS_MAX // 2:
        kept = kept[len(kept) // 4:]
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(b"".join(item + b"\n" for item in kept))
    os.replace(tmp, path)


def act(kind: str, ip: str, device: str | None = None, **kw: Any) -> None:
    """One line in the trail: kind \"action\" (a change) or \"visit\" (a page opened)."""
    global _pruned
    now = _now()
    line = json.dumps({"ts": round(kw.pop("ts", now), 1), "kind": kind, "ip": ip, "device": device, **kw}, ensure_ascii=False)
    with _alock:
        try:
            _append(_actions_file(), line, ACTS_MAX)
            if now - _pruned > 86400:
                _pruned = now
                _prune_actions(now)
        except OSError:
            pass


def visits(ip: str, device: str | None, ua: str | None, routes: Any) -> int:
    """A page's batch of route changes: [[ts, \"#mac/screen\"], ...]. Returns how many were kept."""
    now, kept = _now(), 0
    if not isinstance(routes, list):
        return 0
    for route in routes[:60]:
        if not (isinstance(route, list) and len(route) == 2 and isinstance(route[0], (int, float)) and isinstance(route[1], str)):
            continue
        if not (now - 86400 < route[0] <= now + 60 and _ROUTE.fullmatch(route[1])):
            continue
        act("visit", ip, device, ts=route[0], route=route[1], ua=ua_short(ua))
        kept += 1
    return kept


PAGE_GROUP = {
    "swarm": "swarm", "hardware": "hardware", "containers": "containers", "logs": "logs",
    "map": "map", "machines": "map", "work": "work", "hours": "hours", "money": "money",
    "devices": "devices", "inbox": "inbox", "servers": "servers", "review": "review",
    "blueprints": "blueprints", "audit": "audit", "changes": "changes", "chat": "chat",
    "today": "today", "overview": "today",
}
_top: tuple[float, list[dict[str, Any]] | None] = (0.0, None)


def top_pages(days: int = 7, now: float | None = None) -> list[dict[str, Any]]:
    """[{\"page\": \"work\", \"min\": 12}, ...] most time first. Time on a page = the gap to the
    same device's next visit, at most 30 min. Headless test browsers do not count. Cached 10 min."""
    global _top
    now = now or _now()
    if _top[1] is not None and now - _top[0] < 600:
        return _top[1]
    by: dict[str, list[tuple[float, str]]] = {}
    try:
        with _actions_file().open(encoding="utf-8") as handle:
            for line in handle:
                if '"visit"' not in line or "Headless" in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("kind") == "visit" and now - days * 86400 <= row.get("ts", 0) <= now:
                    by.setdefault(str(row.get("device") or row.get("ip")), []).append((row["ts"], str(row.get("route") or "")))
    except OSError:
        pass
    seconds: dict[str, float] = {}
    for items in by.values():
        items.sort()
        for index, (stamp, route) in enumerate(items):
            group = PAGE_GROUP.get(route.lstrip("#").strip("/"))
            if group:
                nxt = items[index + 1][0] if index + 1 < len(items) else stamp + 60
                seconds[group] = seconds.get(group, 0) + min(nxt - stamp, 1800)
    out = [{"page": group, "min": round(value / 60)} for group, value in sorted(seconds.items(), key=lambda item: -item[1])]
    _top = (now, out)
    return out


def export() -> dict[str, Any]:
    """The whole trail and the audit log as one JSON document."""
    def rows(path: Path) -> list[Any]:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            if not line.startswith("{") or not line.endswith("}"):
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    return {"exported": round(_now(), 1), "actions": rows(_actions_file()), "audit": rows(_audit_file())}


def log(n: int = 300) -> list[dict[str, Any]]:
    try:
        lines = _audit_file().read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def register(token: str, ip: str, ua: str | None, how: str = "paired") -> dict[str, Any] | None:
    """Record a successful pairing: the token's hash, address, browser and first/last seen."""
    if not token:
        return None
    digest = _h(token)
    now = _now()
    with _lock:
        records = _load()
        record = records.get(digest) or {"created": now}
        record.update({"ip": ip, "net": net_of(ip), "ua": str(ua or "")[:300], "last": now, "last_ip": ip})
        records[digest] = record
        _save(records)
    audit("sign-in", ip, ua=str(ua or "")[:200], how=how, device=digest[:12])
    return record


def touch(token: str, ip: str, ua: str | None = None) -> str:
    """Refresh a device's last-seen stamp (at most once a minute). Returns its short id."""
    if not token:
        return ""
    digest = _h(token)
    now = _now()
    moved = None
    with _lock:
        records = _load()
        record = records.get(digest)
        if not record:
            # Only a pairing creates a device record; a revoked pass must not
            # reappear just because the request came from this host.
            return ""
        if now - record.get("last", 0) > TOUCH or record.get("last_ip") != ip:
            if record.get("last_ip") not in (None, ip):
                moved = record.get("last_ip")
            record["last"] = now
            record["last_ip"] = ip
            if not record.get("ip"):
                record["ip"] = ip
            _save(records)
    if moved and not str(moved).startswith("172."):
        audit("new-address", ip, device=digest[:12], was=moved)
    return digest[:12]


def live(digest: str, what: str, delta: int) -> None:
    with _lock:
        entry = _live.setdefault(digest, {"views": 0, "vnc": 0})
        entry[what] = max(0, entry[what] + delta)


def listing(me: str | None = None) -> list[dict[str, Any]]:
    with _lock:
        records = _load()
        out = []
        for digest, record in records.items():
            out.append({
                "id": digest[:12],
                "ip": record.get("ip") or "",
                "last_ip": record.get("last_ip"),
                "ua": record.get("ua") or "",
                "created": record.get("created"),
                "last": record.get("last"),
                "you": digest == me or digest[:12] == me,
                **_live.get(digest, {"views": 0, "vnc": 0}),
            })
    return sorted(out, key=lambda item: -(item.get("last") or 0))


def revoke(short: str, ip: str, me: str | None = None) -> int:
    """Log out one device by the first 12 characters of its hash. Returns how many."""
    if not short:
        return 0
    removed = 0
    with _lock:
        records = _load()
        for digest in [digest for digest in records if digest[:12] == short]:
            records.pop(digest, None)
            removed += 1
        if removed:
            _save(records)
    if removed:
        tokens = remote_pairing.revoke_hash_prefix(short)
        removed = max(removed, tokens)
        audit("log-out", ip, device=short, by=(me or "")[:12] or None)
    return removed


def revoke_all(ip: str, me: str | None = None) -> dict[str, Any]:
    """Everyone out, this device too. The caller decides whether to keep the current pass."""
    with _lock:
        records = _load()
        count = len(records)
        records.clear()
        _save(records)
    result = remote_pairing.revoke_all()
    audit("log-out-all", ip, by=(me or "")[:12] or None)
    return {"revoked_devices": count, **result}


def same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


def when(ts: Any) -> str:
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return ""
