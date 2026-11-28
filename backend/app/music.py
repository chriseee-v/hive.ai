"""Music: the board's side of the synced music (snapserver + the URL player in deploy/music).

The deck never talks to snapserver. It calls /api/music here, and this module forwards to the
player's control API (http://127.0.0.1:1791 by default) with the bearer token kept in
deploy/music/data/token, the same folder the container mounts. The player owns the queue and
talks to snapserver's JSON-RPC. When the container is not running (or the token is missing)
state() answers available: false, and the tab says so instead of pretending.

Environment:
  COMMAND_CENTRE_MUSIC_API       player control API (default http://127.0.0.1:1791)
  COMMAND_CENTRE_MUSIC_TOKEN_FILE  token file (default <repo>/deploy/music/data/token)
  COMMAND_CENTRE_MUSIC_SNAPWEB   browser-player URL (default derived from the request host, port 1780)
  COMMAND_CENTRE_MUSIC_SERVER    snapcast stream address for clients (default derived from the request host)
"""
from __future__ import annotations

import ipaddress
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

API = os.environ.get("COMMAND_CENTRE_MUSIC_API", "http://127.0.0.1:1791").rstrip("/")
TOKEN_FILE = (
    os.environ.get("COMMAND_CENTRE_MUSIC_TOKEN_FILE")
    or str(Path(__file__).resolve().parents[2] / "deploy" / "music" / "data" / "token")
)
SNAPWEB = os.environ.get("COMMAND_CENTRE_MUSIC_SNAPWEB", "").rstrip("/")
SERVER_ADDR = os.environ.get("COMMAND_CENTRE_MUSIC_SERVER", "").strip()
SNAPWEB_PORT = int(os.environ.get("COMMAND_CENTRE_MUSIC_SNAPWEB_PORT", "1780"))

OPS = {
    "add", "play", "pause", "next", "prev", "jump", "stop", "seek",
    "remove", "clear", "move", "master", "level", "on", "trim", "name",
}
# snapclient --hostID on a device -> the friendly name the tab shows.
NAMES = {"macmini": "Mac mini", "macbook": "MacBook", "this-pc": "This PC"}

_state_cache = {"t": 0.0, "v": None}
_lock = threading.Lock()


def token() -> str:
    try:
        return Path(TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def valid_url(url: Any) -> bool:
    """A link pasted into the box: http(s), sane length, no credentials, not a local address."""
    if not isinstance(url, str):
        return False
    url = url.strip()
    if not 8 <= len(url) <= 2048 or any(c.isspace() for c in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".ts.net")):
        return False
    if "." not in host and ":" not in host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return ip.is_global and ip not in ipaddress.ip_network("100.64.0.0/10")


def valid_query(value: Any) -> bool:
    """A typed search term: printable, bounded, no control characters."""
    if not isinstance(value, str):
        return False
    text = value.strip()
    return 1 <= len(text) <= 200 and all(ord(c) >= 32 and c not in "\r\n\t" for c in text)


def _call(method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 6.0) -> tuple[int, dict[str, Any]]:
    bearer = token()
    if not bearer:
        raise OSError("music is not set up on this board")
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {"error": f"player answered {exc.code}"}
    except urllib.error.URLError as exc:
        raise OSError(f"the music server isn't answering: {exc.reason}") from exc


def _base_url(host: str | None, port: int) -> str:
    if not host:
        return ""
    # A Host header is "name:port"; keep the name only.
    name = host.rsplit(":", 1)[0] if ":" in host else host
    return f"http://{name}:{port}"


def speakers(out: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per snapcast client, with the player's stored on/level/trim."""
    rows: list[dict[str, Any]] = []
    for client in out.get("clients") or []:
        if not isinstance(client, dict):
            continue
        client_id = str(client.get("id") or "")
        if not client_id:
            continue
        rows.append(
            {
                "id": client_id,
                "name": NAMES.get(client_id) or str(client.get("name") or client.get("host") or client_id),
                "connected": bool(client.get("connected")),
                "on": bool(out.get("on", {}).get(client_id, not client_id.startswith("board-"))),
                "level": int(out.get("levels", {}).get(client_id, 50)),
                "trim": int(out.get("trim", {}).get(client_id, 0)),
                "host": client.get("host"),
                "os": client.get("os"),
                "ip": client.get("ip"),
                "version": client.get("version"),
                "last_seen": client.get("last_seen"),
            }
        )
    return rows


def state(host: str | None = None) -> dict[str, Any]:
    base = {
        "available": False,
        "snapweb": SNAPWEB or _base_url(host, SNAPWEB_PORT),
        "server_addr": SERVER_ADDR or (host.rsplit(":", 1)[0] if host else ""),
        "snapweb_port": SNAPWEB_PORT,
    }
    with _lock:
        cached = _state_cache["v"]
        fresh = cached is not None and time.time() - _state_cache["t"] < 0.05
    if fresh:
        code, out = 200, cached  # type: ignore[assignment]
    else:
        try:
            code, out = _call("GET", "/state", timeout=3.0)
        except (OSError, ValueError) as exc:
            return {**base, "error": str(exc)[:200]}
    if code != 200:
        return {**base, "error": (out.get("error") if isinstance(out, dict) else None) or f"player answered {code}"}
    with _lock:
        _state_cache.update(t=time.time(), v=out)
    return {
        **base,
        "available": True,
        "status": out.get("status"),
        "current": out.get("current"),
        "queue": out.get("queue") or [],
        "master": int(out.get("master", 40)),
        "has_prev": bool(out.get("has_prev")),
        "error": out.get("error") or "",
        "server": out.get("server") or {},
        "speakers": speakers(out),
    }


def search(query: Any) -> tuple[int, dict[str, Any]]:
    """Search YouTube for a song name; returns candidates the deck can play or queue."""
    if not valid_query(query):
        return 400, {"error": "Type a song name to search."}
    try:
        code, out = _call("POST", "/cmd", {"op": "search", "q": str(query).strip()}, timeout=65.0)
    except (OSError, ValueError) as exc:
        return 503, {"error": f"The music server isn't answering: {exc}"[:200]}
    if code != 200:
        return code, out
    return 200, {"results": out.get("results") or [], "query": str(query).strip()}


def apply(req: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if not isinstance(req, dict) or req.get("op") not in OPS:
        return 400, {"error": "unknown action"}
    op = req["op"]
    if op == "add":
        value = req.get("url")
        if not valid_url(value) and not valid_query(value):
            return 400, {"error": "Paste a YouTube link, a direct audio link, or type a song name to search."}
        body = {"op": "add", "url": str(value).strip(), "now": bool(req.get("now"))}
        timeout = 75.0
    elif op in ("master", "level"):
        value = req.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
            return 400, {"error": "volume is 0 to 100"}
        body = {"op": op, "value": int(value)}
        if op == "level":
            if not req.get("id"):
                return 400, {"error": "which device?"}
            body["id"] = str(req["id"])[:128]
        timeout = 6.0
    elif op == "trim":
        value = req.get("value")
        if not req.get("id") or isinstance(value, bool) or not isinstance(value, (int, float)) or not -300 <= value <= 300:
            return 400, {"error": "trim is -300 to 300 ms"}
        body = {"op": "trim", "id": str(req["id"])[:128], "value": int(value)}
        timeout = 6.0
    elif op == "on":
        if not req.get("id") or not isinstance(req.get("value"), bool):
            return 400, {"error": "which device, on or off?"}
        body = {"op": "on", "id": str(req["id"])[:128], "value": req["value"]}
        timeout = 6.0
    elif op == "seek":
        try:
            body = {"op": "seek", "pos": max(0.0, float(req.get("pos")))}
        except (TypeError, ValueError):
            return 400, {"error": "bad position"}
        timeout = 6.0
    elif op in ("remove", "move", "jump"):
        if not isinstance(req.get("id"), str):
            return 400, {"error": "which song?"}
        body = {"op": op, "id": req["id"][:32]}
        if op == "move":
            body["to"] = int(req.get("to") or 0)
        timeout = 6.0
    elif op == "name":
        if not isinstance(req.get("id"), str) or not str(req.get("value") or "").strip():
            return 400, {"error": "a name, please"}
        body = {"op": "name", "id": req["id"][:128], "value": str(req["value"]).strip()[:40]}
        timeout = 6.0
    else:
        body = {"op": op}
        timeout = 6.0
    with _lock:
        _state_cache["v"] = None
    try:
        return _call("POST", "/cmd", body, timeout=timeout)
    except (OSError, ValueError) as exc:
        return 503, {"error": f"The music server isn't answering: {exc}"[:200]}
