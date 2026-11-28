#!/usr/bin/env python3
"""Hivedeck MCP server — deterministic tools for the T3/OpenCode agent.

Stdlib only. Talks to the local backend at 127.0.0.1:8001. The agent should call
these tools instead of reading code or guessing shell commands.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = (os.environ.get("COMMAND_CENTRE_API") or "http://127.0.0.1:8001").rstrip("/")
PROTO = "2025-06-18"

INSTRUCTIONS = (
    "Use these tools for every Hivedeck question or action. 'what is playing' -> now_playing; "
    "'what processes' -> processes; 'what services' -> hivedeck_status. Do not read the codebase "
    "or use SMTC/PowerShell to answer questions about this machine."
)


def _schema(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or []}


TOOLS = [
    {"name": "hivedeck_status", "description": "List Hivedeck services and their APIs; health of the backend.", "inputSchema": _schema()},
    {"name": "now_playing", "description": "What the Hivedeck Music player is playing now (title, status, position, speakers).", "inputSchema": _schema()},
    {"name": "music_search", "description": "Search for a song name; returns candidates to play or queue.", "inputSchema": _schema({"query": {"type": "string"}}, ["query"])},
    {"name": "music_control", "description": "Control music: op = play|pause|next|prev|stop|add|move|remove|jump|clear|master|level|on|seek.", "inputSchema": _schema({"op": {"type": "string"}, "url": {"type": "string"}, "id": {"type": "string"}, "value": {}, "pos": {"type": "number"}, "to": {"type": "integer"}}, ["op"])},
    {"name": "music_devices", "description": "List PCM outputs and the selected one for the Windows snapclient.", "inputSchema": _schema()},
    {"name": "music_set_device", "description": "Switch the PC's audio output (Echo Pop, Realtek, ...).", "inputSchema": _schema({"device": {"type": "string"}}, ["device"])},
    {"name": "work_tasks", "description": "List work tasks (optional project/status filter).", "inputSchema": _schema({"project": {"type": "string"}, "status": {"type": "string"}})},
    {"name": "work_action", "description": "Apply an action to the work task store. body is the exact action object.", "inputSchema": _schema({"body": {"type": "object"}}, ["body"])},
    {"name": "audit_sessions", "description": "Paired devices / sign-in sessions.", "inputSchema": _schema()},
    {"name": "changes_recent", "description": "Recent live system changes.", "inputSchema": _schema()},
    {"name": "processes", "description": "Processes running on the machine where Hivedeck runs; optional name filter.", "inputSchema": _schema({"filter": {"type": "string"}})},
    {"name": "windows_list", "description": "Top-level Windows windows with handles, titles and bounds.", "inputSchema": _schema()},
    {"name": "window_action", "description": "focus|minimize|restore|close a window, or move it to a slot.", "inputSchema": _schema({"handle": {"type": "integer"}, "action": {"type": "string"}, "slot": {"type": "string"}}, ["handle", "action"])},
    {"name": "blueprint_list", "description": "List saved blueprints.", "inputSchema": _schema()},
    {"name": "blueprint_template", "description": "Get a starter blueprint (architecture|flow|rollout).", "inputSchema": _schema({"name": {"type": "string"}}, ["name"])},
    {"name": "blueprint_post", "description": "Save a validated Blueprint v2 document.", "inputSchema": _schema({"document": {"type": "object"}}, ["document"])},
    {"name": "blueprint_status", "description": "Set one node's status dot (planned|building|tested|live).", "inputSchema": _schema({"key": {"type": "string"}, "node": {"type": "string"}, "status": {"type": "string"}}, ["key", "node", "status"])},
    {"name": "ps5_status", "description": "PS5 power state, reachability, pairing and whether game launch is supported.", "inputSchema": _schema()},
    {"name": "ps5_action", "description": "PS5 action: op = wake|standby|refresh|launch|play_selected|play_library_game|close_game|go_home; title/image for launch/play_library_game.", "inputSchema": _schema({"op": {"type": "string"}, "title": {"type": "string"}, "image": {"type": "string"}, "passcode": {"type": "string"}}, ["op"])},
    {"name": "ps5_library", "description": "List games installed on the paired PS5 (includes image URLs used by play_library_game).", "inputSchema": _schema({"refresh": {"type": "boolean"}})},
    {"name": "api_get", "description": "GET an allowlisted Hivedeck API path (starts with /api/ or /health).", "inputSchema": _schema({"path": {"type": "string"}}, ["path"])},
    {"name": "api_post", "description": "POST JSON to an allowlisted Hivedeck API path (starts with /api/).", "inputSchema": _schema({"path": {"type": "string"}, "body": {"type": "object"}}, ["path", "body"])},
]


def request(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return {"error": f"HTTP {exc.code}", "detail": json.loads(exc.read() or b"{}")}
        except ValueError:
            return {"error": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return {"error": f"backend unreachable: {exc.reason}"}


def dispatch(name, args):
    if name == "hivedeck_status":
        return {"health": request("GET", "/health"), "services": request("GET", "/api/system/services")}
    if name == "now_playing":
        return request("GET", "/api/music")
    if name == "music_search":
        return request("GET", "/api/music/search?q=" + urllib.parse.quote(str(args.get("query") or "")))
    if name == "music_control":
        body = {k: v for k, v in args.items() if v is not None and k != "op"}
        body["op"] = args.get("op")
        return request("POST", "/api/music", body)
    if name == "music_devices":
        return request("GET", "/api/music/devices")
    if name == "music_set_device":
        return request("POST", "/api/music/device", {"device": args.get("device")})
    if name == "work_tasks":
        parts = []
        for key in ("project", "status"):
            if args.get(key):
                parts.append(f"{key}={urllib.parse.quote(str(args[key]))}")
        return request("GET", "/api/work/tasks" + ("?" + "&".join(parts) if parts else ""))
    if name == "work_action":
        return request("POST", "/api/work/tasks/action", args.get("body") or {})
    if name == "audit_sessions":
        return request("GET", "/api/audit/sessions")
    if name == "changes_recent":
        return request("GET", "/api/changes")
    if name == "processes":
        q = urllib.parse.quote(str(args.get("filter") or ""))
        return request("GET", "/api/machines/local/processes?limit=100&q=" + q)
    if name == "windows_list":
        return request("GET", "/api/machines/local/windows")
    if name == "window_action":
        handle, action = args.get("handle"), args.get("action")
        if action == "layout":
            return request("POST", f"/api/machines/local/windows/{handle}/layout", {"slot": args.get("slot") or "left"})
        return request("POST", f"/api/machines/local/windows/{handle}/{action}")
    if name == "blueprint_list":
        return request("GET", "/api/blueprints")
    if name == "blueprint_template":
        return request("GET", "/api/blueprint-templates/" + urllib.parse.quote(str(args.get("name") or "")))
    if name == "blueprint_post":
        return request("POST", "/api/blueprints", args.get("document") or {})
    if name == "blueprint_status":
        return request("POST", "/api/blueprints/status", {k: args.get(k) for k in ("key", "node", "status")})
    if name == "ps5_status":
        return request("GET", "/api/ps5")
    if name == "ps5_action":
        body = {"op": args.get("op")}
        for key in ("title", "image", "passcode"):
            if args.get(key):
                body[key] = args[key]
        return request("POST", "/api/ps5/action", body)
    if name == "ps5_library":
        return request("GET", "/api/ps5/library" + ("?refresh=true" if args.get("refresh") else ""))
    if name in ("api_get", "api_post"):
        path = str(args.get("path") or "")
        if not path.startswith("/api/") and path != "/health":
            return {"error": "path must start with /api/ or be /health"}
        if name == "api_get":
            return request("GET", path)
        if not path.startswith("/api/"):
            return {"error": "api_post requires an /api/ path"}
        return request("POST", path, args.get("body") or {})
    return {"error": f"unknown tool: {name}"}


def reply(mid, result=None, error=None):
    message = {"jsonrpc": "2.0", "id": mid}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            reply(mid, {
                "protocolVersion": params.get("protocolVersion") or PROTO,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "hivedeck", "version": "1.0.0"},
                "instructions": INSTRUCTIONS,
            })
        elif method in ("notifications/initialized", "notifications/cancelled"):
            continue
        elif method == "ping":
            reply(mid, {})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            out = dispatch(params.get("name", ""), params.get("arguments") or {})
            is_err = isinstance(out, dict) and "error" in out
            reply(mid, {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                "isError": is_err,
            })
        elif mid is not None:
            reply(mid, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
