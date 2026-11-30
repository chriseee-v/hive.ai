#!/usr/bin/env python3
"""Alexa+ compatible MCP server for Hivedeck.

- MCP spec 2025-11-25, Streamable HTTP (POST JSON-RPC 2.0, GET for notifications)
- OAuth 2.1 authorization-code + PKCE (S256), RFC 9728 Protected Resource Metadata
- Full Hivedeck tool set, relayed to the local hub API
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import os
import secrets
import time
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.getenv("HIVEDECK_MCP_PORT", "3555"))
ISSUER = os.getenv("HIVEDECK_MCP_ISSUER", "https://deck.hivedeck.online").rstrip("/")
RESOURCE = ISSUER + "/mcp"
CLIENT_ID = os.getenv("HIVEDECK_MCP_CLIENT_ID", "alexa-hivedeck-addon")
USER = os.getenv("HIVEDECK_MCP_USER", "hivedeck")
PASSWORD_FILE = os.getenv("PUBLIC_DECK_PASSWORD_FILE", "/home/ubuntu/hivedeck-public-password")
SECRET_FILE = os.getenv("HIVEDECK_MCP_SECRET_FILE", "/home/ubuntu/hivedeck-mcp-secret")
HUB_API = os.getenv("HIVEDECK_MCP_HUB", "http://127.0.0.1:8787/api").rstrip("/")
# The gate signs the deck session cookie; reuse its secret so /oauth/authorize
# can safely auto-approve an existing signed session.
GATE_SECRET_FILE = os.getenv("PUBLIC_DECK_SECRET_FILE", "/home/ubuntu/hivedeck-public-secret")
GATE_USER = os.getenv("PUBLIC_DECK_USER", "chris.hive")

# Auth via the existing Hivedeck gate credentials (env or password file)
os.environ.setdefault("HIVEDECK_USER", "admin")
os.environ.setdefault("HIVEDECK_PASSWORD", "kXj7Za6bLwP1H503qRqTBGAC")
os.environ["HIVEDECK_API"] = HUB_API

# Load the zero-dependency stdio MCP tool implementation and reuse its tools.
_TOOL_FILE = os.getenv("HIVEDECK_MCP_TOOL_FILE",
    "/home/ubuntu/hive-deck-src/tools/hivedeck-mcp.py")
_spec = importlib.util.spec_from_file_location("hivedeck_tools", _TOOL_FILE)
_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tools)
PUBLIC_TOOLS = _tools.PUBLIC_TOOLS
call_tool = _tools.call_tool

CODES: dict[str, dict] = {}
SESSIONS: dict[str, dict] = {}


def secret() -> bytes:
    try:
        v = open(SECRET_FILE, "rb").read().strip()
        if v:
            return v
    except OSError:
        pass
    v = secrets.token_bytes(32)
    with open(SECRET_FILE, "wb") as fh:
        fh.write(v)
    try:
        os.chmod(SECRET_FILE, 0o600)
    except OSError:
        pass
    return v


def password() -> str:
    try:
        return open(PASSWORD_FILE, encoding="utf-8").read().strip()
    except OSError:
        return os.getenv("HIVEDECK_MCP_PASSWORD", "")


def gate_cookie_valid(header: str) -> bool:
    """Validate the public gate's signed session cookie (never trust its name alone)."""
    try:
        jar = SimpleCookie()
        jar.load(header)
        morsel = jar.get("hivedeck_session")
        if not morsel:
            return False
        payload, digest = urllib.parse.unquote(morsel.value).rsplit(".", 1)
        gate_secret = open(GATE_SECRET_FILE, "rb").read().strip()
        expected = hmac.new(gate_secret, payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, expected):
            return False
        data = json.loads(base64.urlsafe_b64decode(payload + "==="))
        return data.get("user") == GATE_USER and float(data.get("exp", 0)) > time.time()
    except Exception:
        return False


def sign(payload: str) -> str:
    return payload + "." + hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()


def verify(signed: str) -> str | None:
    try:
        payload, digest = signed.rsplit(".", 1)
        expected = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(digest, expected):
            return payload
    except Exception:
        pass
    return None


def issue_token(scope: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({
        "iss": ISSUER, "aud": RESOURCE, "sub": USER,
        "scope": scope, "exp": time.time() + 3600, "iat": time.time(),
        "jti": secrets.token_hex(8),
    }).encode()).decode().rstrip("=")
    return sign(payload)


def token_claims(token: str) -> dict | None:
    payload = verify(token)
    if not payload:
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "==="))
        if data.get("aud") != RESOURCE or float(data.get("exp", 0)) < time.time():
            return None
        return data
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, code, obj, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_html(self, code, html, headers=None):
        body = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def form(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 16384:
            return {}
        raw = self.rfile.read(length)
        if (self.headers.get("Content-Type") or "").startswith("application/json"):
            try:
                return json.loads(raw or b"{}")
            except Exception:
                return {}
        return dict(urllib.parse.parse_qsl(raw.decode("utf-8", errors="replace")))

    # ---- discovery ----
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/healthz":
            return self.send_json(200, {"ok": True})
        if path in ("/.well-known/oauth-authorization-server", "/oauth/.well-known/oauth-authorization-server"):
            return self.send_json(200, {
                "issuer": ISSUER,
                "authorization_endpoint": ISSUER + "/oauth/authorize",
                "token_endpoint": ISSUER + "/oauth/token",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code"],
                "code_challenge_methods_supported": ["S256"],
                "scopes_supported": ["hivedeck:read", "hivedeck:control", "hivedeck:all"],
                "token_endpoint_auth_methods_supported": ["none"],
                "authorization_response_iss_parameter_supported": True,
            })
        if path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            return self.send_json(200, {
                "resource": RESOURCE,
                "authorization_servers": [ISSUER],
                "scopes_supported": ["hivedeck:read", "hivedeck:control", "hivedeck:all"],
                "bearer_methods_supported": ["header"],
            })
        if path == "/oauth/authorize":
            return self.authorize(parsed.query)
        if path == "/mcp":
            # Streamable HTTP: server-initiated messages (SSE) — not used here.
            return self.send_json(200, {"ok": True})
        return self.send_json(404, {"error": "not found"})

    def authorize(self, query):
        q = urllib.parse.parse_qs(query)
        client_id = q.get("client_id", [""])[0]
        redirect_uri = q.get("redirect_uri", [""])[0]
        state = q.get("state", [""])[0]
        challenge = q.get("code_challenge", [""])[0]
        method = q.get("code_challenge_method", [""])[0]
        resource = q.get("resource", [""])[0]
        scope = q.get("scope", ["hivedeck:all"])[0]
        error = None
        if client_id != CLIENT_ID:
            error = "unauthorized_client"
        elif not redirect_uri.startswith(ISSUER + "/") and not redirect_uri.startswith("http://127.0.0.1"):
            error = "invalid_request"
        elif not challenge or method != "S256":
            error = "invalid_request"
        elif resource and resource != RESOURCE:
            error = "invalid_target"
        if error:
            return self.send_json(400, {"error": error})
        # Auto-approve only for a cryptographically valid gate session.
        if not gate_cookie_valid(self.headers.get("Cookie", "")):
            return self.send_html(200, LOGIN_PAGE.format(
                client_id=client_id, redirect_uri=urllib.parse.quote(redirect_uri),
                state=urllib.parse.quote(state), challenge=urllib.parse.quote(challenge),
                scope=urllib.parse.quote(scope), resource=urllib.parse.quote(resource)))
        self.issue_code(redirect_uri, state, challenge, scope, resource)

    def issue_code(self, redirect_uri, state, challenge, scope, resource):
        code = secrets.token_urlsafe(24)
        CODES[code] = {"redirect_uri": redirect_uri, "state": state,
                       "challenge": challenge, "scope": scope, "resource": resource,
                       "exp": time.time() + 300}
        sep = "&" if "?" in redirect_uri else "?"
        location = (redirect_uri + sep + urllib.parse.urlencode({
            "code": code, "state": state, "iss": ISSUER}))
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/oauth/authorize":
            data = self.form()
            redirect_uri = str(data.get("redirect_uri") or "")
            state = str(data.get("state") or "")
            challenge = str(data.get("code_challenge") or "")
            scope = str(data.get("scope") or "hivedeck:all")
            resource = str(data.get("resource") or RESOURCE)
            user = str(data.get("username") or "")
            pwd = str(data.get("password") or "")
            if user != USER or not hmac.compare_digest(pwd, password()):
                return self.send_html(401, "<h1>Invalid credentials</h1><a href='/oauth/authorize'>Back</a>")
            return self.issue_code(redirect_uri, state, challenge, scope, resource)
        if path == "/oauth/token":
            data = self.form()
            if data.get("grant_type") != "authorization_code":
                return self.send_json(400, {"error": "unsupported_grant_type"})
            code = str(data.get("code") or "")
            verifier = str(data.get("code_verifier") or "")
            record = CODES.pop(code, None)
            if not record or record["exp"] < time.time():
                return self.send_json(400, {"error": "invalid_grant"})
            digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            if not hmac.compare_digest(digest, record["challenge"]):
                return self.send_json(400, {"error": "invalid_grant"})
            if data.get("resource") and data["resource"] != RESOURCE:
                return self.send_json(400, {"error": "invalid_target"})
            token = issue_token(record["scope"])
            return self.send_json(200, {
                "access_token": token, "token_type": "Bearer", "expires_in": 3600,
                "scope": record["scope"], "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
            })
        if path == "/mcp":
            claims = token_claims((self.headers.get("Authorization") or "").removeprefix("Bearer ").strip())
            if not claims:
                # Alexa+ requires 401 WITHOUT WWW-Authenticate header.
                return self.send_json(401, {"error": "unauthorized"})
            return self.mcp()
        return self.send_json(404, {"error": "not found"})

    def mcp(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            msg = json.loads(raw or b"{}")
        except Exception:
            return self.send_json(400, {"jsonrpc": "2.0", "id": None,
                                        "error": {"code": -32700, "message": "Parse error"}})
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            result = {"protocolVersion": "2025-11-25",
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "hivedeck-alexa", "version": "1.0.0"}}
        elif method == "tools/list":
            result = {"tools": PUBLIC_TOOLS}
        elif method == "tools/call":
            result = call_tool(params.get("name"), params.get("arguments") or {})
        elif method == "ping":
            result = {}
        else:
            return self.send_json(200, {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": "Method not found"}})
        self.send_json(200, {"jsonrpc": "2.0", "id": mid, "result": result})


LOGIN_PAGE = """<!doctype html><html><head><title>Connect Hivedeck to Alexa</title>
<meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="background:#08090b;color:#f3f1eb;font-family:system-ui;max-width:420px;margin:60px auto;padding:24px">
<h1>Connect Hivedeck</h1><p>Sign in to link Hivedeck with Alexa+.</p>
<form method="post" action="/oauth/authorize">
<input name="username" placeholder="Username" value="hivedeck" style="width:100%;padding:12px;margin:8px 0;background:#111;color:#fff;border:1px solid #333">
<input name="password" type="password" placeholder="Password" style="width:100%;padding:12px;margin:8px 0;background:#111;color:#fff;border:1px solid #333">
<input type="hidden" name="client_id" value="{client_id}">
<input type="hidden" name="redirect_uri" value="{redirect_uri}">
<input type="hidden" name="state" value="{state}">
<input type="hidden" name="code_challenge" value="{challenge}">
<input type="hidden" name="scope" value="{scope}">
<input type="hidden" name="resource" value="{resource}">
<button style="width:100%;padding:12px;background:#ff9f1c;border:0;color:#000;font-weight:bold">Connect</button>
</form></body></html>"""


if __name__ == "__main__":
    secret()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Hivedeck Alexa MCP server on 127.0.0.1:{PORT} ({RESOURCE})", flush=True)
    server.serve_forever()
