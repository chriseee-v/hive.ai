#!/usr/bin/env python3
"""blueprint-mcp: a tiny stdio MCP server for the Command Centre Blueprints tab.

Tools:
  blueprint_template(name)                 a valid starter (architecture | flow | rollout) to fill in
  blueprint_post(blueprint, review_id?)    store a blueprint as the current document of its key
  blueprint_status(key, node, status)      light one node's status dot (planned | building | tested | live)
  blueprint_list()                         every blueprint with its latest node count and validity
  blueprint_get(key)                       one blueprint as JSON with its validation problems
  blueprint_rules()                        the one-page writing rules

Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (MCP stdio). Stdlib
only. Talks to the local backend, whose Blueprints routes are open on this
host. Set COMMAND_CENTRE_API when the backend is not on 127.0.0.1:8001 and
COMMAND_CENTRE_REVIEW_TOKEN to send a Bearer token.

Add it to a chat with:
  claude mcp add blueprint -- py -3 "<repo>/tools/blueprint-mcp.py"
"""
import json
import os
import sys
import urllib.error
import urllib.request

PROTO = "2025-06-18"
BASE = (os.environ.get("COMMAND_CENTRE_API") or "http://127.0.0.1:8001").rstrip("/")
TOKEN = (os.environ.get("COMMAND_CENTRE_REVIEW_TOKEN") or "").strip()

RULES = (
    "Start from blueprint_template. Nest by where things run: zone (a place), box (a thing that runs), "
    "part (a piece inside a box). 3-7 per level. Order is reading order. Colour by meaning from the 8 "
    "tones and list every tone you use in the legend. Every box says what it does in plain words. "
    "Flows are short verbs. Phases tell the build story. One trace for the main journey. "
    "blueprint get after posting to read the validation problems, fix them and post again."
)

TOOLS = [
    {
        "name": "blueprint_template",
        "description": "Get a valid Blueprint v2 starter to fill in. START HERE and never write coordinates. "
        "Templates: 'architecture' (zones, boxes, flows, phases, a connections table and cost cards), "
        "'flow' (a 5-step trace of one journey), 'rollout' (boxes across four phases with decision cards).",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "enum": ["architecture", "flow", "rollout"]}},
            "required": ["name"],
        },
    },
    {
        "name": "blueprint_post",
        "description": "Store an explorable Blueprint v2 in the Command Centre Blueprints tab. The server "
        "lints it and returns every problem at once. Must be format 2. Give every box a 'does'. "
        "Pass review_id to record the Review item it belongs to.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "blueprint": {"type": "object"},
                "review_id": {"type": "string", "description": "optional Review item id to record"},
            },
            "required": ["blueprint"],
        },
    },
    {
        "name": "blueprint_status",
        "description": "Light one node's status dot on a blueprint (the building chat's claim).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "node": {"type": "string"},
                "status": {"type": "string", "enum": ["planned", "building", "tested", "live"]},
            },
            "required": ["key", "node", "status"],
        },
    },
    {
        "name": "blueprint_list",
        "description": "List every blueprint with its node count and whether it currently lints clean.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "blueprint_get",
        "description": "Get one blueprint as JSON with its validation problems.",
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string"}},
            "required": ["key"],
        },
    },
    {
        "name": "blueprint_rules",
        "description": "The one-page rules for writing a good Blueprint. Read before building one.",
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
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read() or b"{}")
        except Exception:
            return {"error": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return {"error": f"could not reach the Command Centre: {exc.reason}"}


def get_blueprint(key):
    out = call("GET", f"/api/blueprints/{key}")
    if isinstance(out, dict) and out.get("detail"):
        return {"error": out["detail"]}
    return out


def dispatch(name, args):
    if name == "blueprint_template":
        template = args.get("name")
        if template not in ("architecture", "flow", "rollout"):
            return {"error": "name: architecture | flow | rollout"}
        return call("GET", f"/api/blueprint-templates/{template}")
    if name == "blueprint_post":
        blueprint = args.get("blueprint") or {}
        if args.get("review_id"):
            blueprint = {**blueprint, "review_id": args["review_id"]}
        out = call("POST", "/api/blueprints", blueprint)
        if isinstance(out, dict) and out.get("detail"):
            return {"error": out["detail"]}
        return out
    if name == "blueprint_status":
        out = call(
            "POST",
            "/api/blueprints/status",
            {"key": args.get("key"), "node": args.get("node"), "status": args.get("status")},
        )
        if isinstance(out, dict) and out.get("detail"):
            return {"error": out["detail"]}
        return out
    if name == "blueprint_list":
        return call("GET", "/api/blueprints")
    if name == "blueprint_get":
        return get_blueprint(args.get("key", ""))
    if name == "blueprint_rules":
        return {"rules": RULES}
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
                    "serverInfo": {"name": "blueprint", "version": "2.0.0"},
                    "instructions": RULES,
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
