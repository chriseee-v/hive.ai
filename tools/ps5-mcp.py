#!/usr/bin/env python3
"""ps5-mcp: a tiny stdio MCP server for the Command Centre PlayStation tab.

Tools:
  ps5_status()                      awake, in rest mode, or unreachable, plus pairing state
  ps5_wake()                        turn the console on and wait until it reports awake
  ps5_standby(passcode?)            put the console into rest mode
  ps5_capabilities()                what this host can do, including game launching

Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (MCP stdio). Stdlib
only. Talks to the local backend, whose PlayStation routes are LAN-only. Set
COMMAND_CENTRE_API when the backend is not on 127.0.0.1:8001 and
COMMAND_CENTRE_REMOTE_ACCESS_TOKEN to send a Bearer token.

Add it to a chat with:
  claude mcp add ps5 -- py -3 "<repo>/tools/ps5-mcp.py"

Note: launching a game is not a power command. Sony has no local title-launch
API, so ps5_capabilities reports whether a Remote Play launch bridge is
configured instead of pretending the console can be told to start a game.
"""
import json
import os
import sys
import urllib.error
import urllib.request

PROTO = "2025-06-18"
BASE = (os.environ.get("COMMAND_CENTRE_API") or "http://127.0.0.1:8001").rstrip("/")
TOKEN = (os.environ.get("COMMAND_CENTRE_REMOTE_ACCESS_TOKEN") or "").strip()

TOOLS = [
    {
        "name": "ps5_status",
        "description": "Read the PlayStation 5 power state: awake, in rest mode, or unreachable, "
        "with the console name and whether this PC is paired for Remote Play. Read-only, so call it "
        "before asking for a power change.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ps5_wake",
        "description": "Turn the PlayStation 5 on from rest mode over the local network and wait "
        "until it reports awake. Fails with a pairing hint when this PC is not linked to the console.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ps5_standby",
        "description": "Put the PlayStation 5 into rest mode. This ends any session someone is "
        "currently playing, so only call it when the user asked for rest, sleep or standby.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "passcode": {
                    "type": "string",
                    "description": "optional 4-digit console user passcode, only when the console asks for one",
                }
            },
        },
    },
    {
        "name": "ps5_capabilities",
        "description": "What this Command Centre can do with the console: power control, pairing "
        "state, and whether game launching is available through a configured Remote Play bridge.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read() or b"{}")
        except Exception:
            return {"error": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return {"error": f"could not reach the Command Centre: {exc.reason}"}


def action(body):
    out = call("POST", "/api/ps5/action", body)
    if isinstance(out, dict) and out.get("detail"):
        return {"error": out["detail"]}
    return out


def dispatch(name, args):
    if name == "ps5_status":
        return call("GET", "/api/ps5")
    if name == "ps5_wake":
        return action({"op": "wake"})
    if name == "ps5_standby":
        return action({"op": "standby", "passcode": args.get("passcode")})
    if name == "ps5_capabilities":
        state = call("GET", "/api/ps5")
        if isinstance(state, dict) and "checked_at" not in state:
            return {"error": state.get("detail") or state.get("error") or "the PlayStation route did not answer"}
        return {
            "power": bool(state.get("available")),
            "reachable": state.get("reachable"),
            "paired": state.get("account_paired"),
            "launch": state.get("launch"),
            "hint": state.get("hint"),
        }
    return {"error": f"unknown tool {name}"}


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
            request = json.loads(line)
        except ValueError:
            continue
        mid, method, params = request.get("id"), request.get("method"), request.get("params") or {}
        if method == "initialize":
            reply(
                mid,
                {
                    "protocolVersion": params.get("protocolVersion") or PROTO,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ps5", "version": "1.0.0"},
                    "instructions": "Power control for the PlayStation 5 on this LAN. Check ps5_status first; "
                    "rest mode ends anyone's session.",
                },
            )
        elif method in ("notifications/initialized", "notifications/cancelled"):
            continue
        elif method == "ping":
            reply(mid, {})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            out = dispatch(name, args)
            is_err = isinstance(out, dict) and "error" in out
            reply(
                mid,
                {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": is_err},
            )
        elif mid is not None:
            reply(mid, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
