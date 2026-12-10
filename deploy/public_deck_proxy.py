#!/usr/bin/env python3
"""Public deck gate: email/password login page + session cookies.

Tailscale Funnel terminates public TLS and forwards to this process. It serves
a real login screen, validates credentials, sets a signed HttpOnly session
cookie, and forwards authenticated requests to the deck/hub API.

Routes handled here:
  GET  /login            login form
  POST /login            validate + set cookie
  GET  /logout           clear cookie
  GET  /healthz          unauthenticated health check

Everything else requires a valid session cookie and is forwarded to:
  /      -> 127.0.0.1:3002  (deck frontend)
  /api   -> 127.0.0.1:8787/api (hub gateway)
  /ws    -> raw TCP tunnel to 127.0.0.1:8787 (WebSocket upgrades)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.getenv("PUBLIC_DECK_PORT", "3443"))
DECK = os.getenv("PUBLIC_DECK_BACKEND", "http://127.0.0.1:3002").rstrip("/")
HUB = os.getenv("PUBLIC_HUB_BACKEND", "http://127.0.0.1:8787").rstrip("/")
HUB_HOST = "127.0.0.1"
HUB_PORT = 8787
N8N = os.getenv("PUBLIC_N8N_BACKEND", "http://127.0.0.1:5678").rstrip("/")
MCP_BACKEND = os.getenv("HIVEDECK_MCP_BACKEND", "http://127.0.0.1:3555").rstrip("/")
UPSTREAM = os.getenv("PUBLIC_UPSTREAM", "deck").strip().lower()
TUNNEL_HOST = "127.0.0.1" if UPSTREAM == "deck" else "127.0.0.1"
TUNNEL_PORT = 8787 if UPSTREAM == "deck" else 5678
USERNAME = os.getenv("PUBLIC_DECK_USER", "chris.hive").strip()
PASSWORD_FILE = os.getenv("PUBLIC_DECK_PASSWORD_FILE", "/home/ubuntu/hivedeck-public-password")
SECRET_FILE = os.getenv("PUBLIC_DECK_SECRET_FILE", "/home/ubuntu/hivedeck-public-secret")
COOKIE = "hivedeck_session"
SESSION_DAYS = 30
# Pages required to sign in / register must be reachable before a gate cookie exists.
PUBLIC_PATHS = (
    "/auth", "/demo", "/invite", "/assets/", "/favicon.ico",
    "/manifest.webmanifest", "/sw.js", "/api/account/", "/api/share/info", "/api/invite/",
    "/mcp", "/oauth/", "/.well-known/",
)
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://rduholsvsyvmwlnsqkrj.supabase.co").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_cAxhG-KPAnmTpcfU0VzCkA_9sQv1TH9").strip()
OWNER_EMAIL = os.getenv("PUBLIC_DECK_OWNER_EMAIL", "thechris241103@gmail.com").strip().lower()
INVITES_FILE = os.getenv("PUBLIC_DECK_INVITES_FILE", SECRET_FILE + ".invites.json")
INVITE_TTL = 7 * 24 * 60 * 60
_invites_lock = threading.Lock()
# The n8n gate lives on a sibling subdomain. Its cookie is scoped to
# hivedeck.online, but an existing browser session may still be host-only, so a
# short-lived signed ticket explicitly bridges the session between the two gates.
N8N_GATE_ORIGIN = os.getenv("PUBLIC_N8N_GATE_ORIGIN", "https://n8n.hivedeck.online").rstrip("/")
DECK_GATE_ORIGIN = os.getenv("PUBLIC_DECK_GATE_ORIGIN", "https://deck.hivedeck.online").rstrip("/")
N8N_OWNER_EMAIL = os.getenv("N8N_OWNER_EMAIL", "thechris241103@gmail.com")
N8N_OWNER_PASSWORD_FILE = os.getenv("N8N_OWNER_PASSWORD_FILE", "/home/ubuntu/hivedeck-n8n-owner-password")
BRIDGE_TTL = 120

LOGIN_PAGE = """<!doctype html>
<html lang="en" class="dark"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in · Hivedeck</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{color-scheme:dark;--bg:#08090b;--card:#0e1014;--border:#252831;--fg:#f3f1eb;--muted:#8a8f98;--accent:#ff9f1c;--accent2:#ff5d8f}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font-family:'Space Grotesk',system-ui,sans-serif;padding:20px;overflow:hidden}
.bg{position:fixed;inset:0;pointer-events:none;overflow:hidden}
.bg:after{content:'';position:absolute;inset:0;background-image:radial-gradient(circle,#252830 1px,transparent 1px);background-size:22px 22px;opacity:.32;animation:drift 22s linear infinite}
.orb{position:absolute;border-radius:50%;filter:blur(90px);opacity:.22;animation:float 12s ease-in-out infinite}
.o1{width:340px;height:340px;background:var(--accent);top:-80px;left:-60px}
.o2{width:300px;height:300px;background:var(--accent2);bottom:-100px;right:-60px;animation-delay:-6s}
@keyframes float{0%,100%{transform:translate3d(0,0,0) scale(1)}50%{transform:translate3d(30px,-24px,0) scale(1.12)}}
@keyframes drift{to{background-position:44px 44px}}
.card{position:relative;width:100%;max-width:420px;border:1px solid var(--border);background:linear-gradient(160deg,rgba(20,22,28,.96),rgba(10,11,14,.98));padding:34px;box-shadow:0 30px 80px rgba(0,0,0,.55);animation:rise .55s cubic-bezier(.2,.8,.2,1) both}
.card:before{content:'';position:absolute;left:-1px;top:-1px;width:60px;height:2px;background:var(--accent);animation:glow 2.6s ease-in-out infinite}
@keyframes rise{from{opacity:0;transform:translateY(22px) scale(.98)}to{opacity:1;transform:none}}
@keyframes glow{0%,100%{opacity:.4;width:40px}50%{opacity:1;width:90px}}
.kicker{font:11px 'JetBrains Mono',monospace;letter-spacing:.22em;text-transform:uppercase;color:var(--muted);display:flex;align-items:center;gap:8px}
.dot{width:6px;height:6px;border-radius:50%;background:var(--accent);box-shadow:0 0 12px var(--accent);animation:pulse 1.8s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
h1{font-size:32px;margin:14px 0 4px;font-weight:600;letter-spacing:-.02em}
p.sub{margin:0 0 26px;color:var(--muted);font-size:13px}
label{display:block;font:10px 'JetBrains Mono',monospace;letter-spacing:.16em;text-transform:uppercase;color:var(--muted);margin:16px 0 7px;transition:color .2s}
.field{position:relative}
input{width:100%;height:48px;background:#08090b;border:1px solid var(--border);color:var(--fg);padding:0 14px;font:14px 'JetBrains Mono',monospace;outline:none;transition:border-color .25s,box-shadow .25s,transform .25s}
input:focus{border-color:var(--accent);box-shadow:0 0 0 3px rgba(255,159,28,.12);transform:translateY(-1px)}
.field:focus-within label{color:var(--accent)}
button{position:relative;width:100%;height:48px;margin-top:24px;border:0;background:linear-gradient(90deg,var(--accent),#ffbe5c);color:#08090b;font:600 13px 'Space Grotesk',sans-serif;letter-spacing:.1em;text-transform:uppercase;cursor:pointer;overflow:hidden;transition:transform .2s,filter .2s}
button:hover{transform:translateY(-2px);filter:brightness(1.08)}
button:after{content:'';position:absolute;top:0;left:-40%;width:35%;height:100%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.45),transparent);transform:skewX(-22deg);animation:sheen 3.4s ease-in-out infinite}
@keyframes sheen{0%,55%{left:-45%}80%,100%{left:120%}}
.err{margin-top:14px;border:1px solid #7f2b2b;background:#2a1113;color:#ffb4b4;padding:10px;font:12px 'JetBrains Mono',monospace;animation:shake .35s ease}
@keyframes shake{0%,100%{transform:translateX(0)}25%{transform:translateX(-5px)}75%{transform:translateX(5px)}}
.google{display:block;width:100%;height:48px;margin-top:18px;border:1px solid var(--border);background:var(--card);color:var(--fg);text-align:center;line-height:46px;font:600 13px 'Space Grotesk',sans-serif;text-decoration:none;transition:border-color .2s,transform .2s}
.google:hover{border-color:var(--accent);transform:translateY(-2px)}
.divider{display:flex;align-items:center;gap:10px;margin:18px 0 6px;font:10px 'JetBrains Mono',monospace;color:var(--muted)}
.divider:before,.divider:after{content:'';flex:1;height:1px;background:var(--border)}
.foot{margin-top:22px;font:10px 'JetBrains Mono',monospace;color:var(--muted);text-align:center;letter-spacing:.12em}
.loading{opacity:.7;pointer-events:none}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body>
<div class="bg"><span class="orb o1"></span><span class="orb o2"></span></div>
<form class="card" method="post" action="/login" id="form">
  <div class="kicker"><span class="dot"></span>HIVEDECK · CONTROL CENTRE</div>
  <h1>Welcome back</h1>
  <p class="sub">Sign in to open your command centre.</p>
  <!-- Social sign-in now happens inside the deck via Clerk (one identity provider). -->
  <div class="divider"><span>or with password</span></div>
  <div class="field"><label for="email">Email or username</label>
    <input id="email" name="email" type="text" autocomplete="username" value="{email}" required autofocus></div>
  <div class="field"><label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required></div>
  {error}
  <input type="hidden" name="next" value="{next}">
  <button type="submit" id="btn">Sign in</button>
  <div class="foot">PRIVATE · TAILNET + PUBLIC GATE</div>
</form>
<script>document.getElementById('form').addEventListener('submit',function(){var b=document.getElementById('btn');b.classList.add('loading');b.textContent='Signing in…';});</script>
</body></html>"""


PRIVACY_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Privacy Policy · Hivedeck</title>
<style>body{background:#08090b;color:#f3f1eb;font:15px/1.7 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:40px 24px}
h1{font-size:28px}h2{font-size:18px;margin-top:32px;color:#ff9f1c}a{color:#ff9f1c}
code{font-family:monospace;background:#15171c;padding:2px 6px}footer{margin-top:40px;color:#8a8f98;font-size:12px}</style>
</head><body><h1>Hivedeck Privacy Policy</h1>
<p>Last updated: 30 November 2026. This policy describes how Hivedeck handles data when you use the deck or the Hivedeck MCP tools.</p>
<h2>What we collect</h2>
<ul><li>Your Google email address and basic profile, when you sign in through Google.</li>
<li>Device names, online status, and capability lists reported by machines connected to your Hivedeck hub.</li>
<li>Commands you issue through the deck or MCP tools (for example: play music, toggle lights, start a PS5 session, run a shell command).</li>
<li>Short-lived OAuth authorization codes and access/refresh tokens used to link MCP clients to your Hivedeck account.</li>
<li>Operational logs (timestamps, tool names, results) stored in our Supabase project.</li></ul>
<h2>How we use it</h2>
<p>Data is used only to provide and secure the Hivedeck service: authenticating you, routing commands to the correct machine, showing status in the deck, and maintaining an audit trail. We do not sell your data and we do not use it for advertising.</p>
<h2>Who receives it</h2>
<p>Commands are relayed only to machines you have paired with your own Hivedeck hub. Authentication is provided by Supabase (Google sign-in). MCP clients receive only the tool results needed to fulfil the request. We do not share your data with other third parties.</p>
<h2>Retention and control</h2>
<p>Access tokens expire after one hour; refresh tokens remain valid until you unlink the client or sign out. You can revoke access at any time by signing out of Hivedeck in the deck's account menu, unlinking the MCP client, or contacting us.</p>
<h2>Security</h2>
<p>All public traffic is served over HTTPS. The deck uses signed session cookies; MCP access uses OAuth 2.1 with PKCE (S256). Hardware actions are handled by your own Windows agent over a private Tailscale connection.</p>
<h2>Contact</h2>
<p>Questions about this policy: <a href="mailto:thechris241103@gmail.com">thechris241103@gmail.com</a>.</p>
<footer>Hivedeck · Private control centre</footer></body></html>"""

TERMS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Terms of Use · Hivedeck</title>
<style>body{background:#08090b;color:#f3f1eb;font:15px/1.7 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:40px 24px}
h1{font-size:28px}h2{font-size:18px;margin-top:32px;color:#ff9f1c}footer{margin-top:40px;color:#8a8f98;font-size:12px}</style>
</head><body><h1>Hivedeck Terms of Use</h1>
<p>Last updated: 30 November 2026. By signing in to Hivedeck you agree to these terms.</p>
<h2>The service</h2>
<p>Hivedeck lets you monitor and control your own paired devices — including music, lighting, PlayStation 5, windows and processes, shell commands, and automation workflows — through a web deck, MCP tools, and voice commands.</p>
<h2>Your responsibilities</h2>
<p>You are responsible for the commands you issue and for securing your account and paired machines. Shell, PS5, and other hardware actions execute on your own equipment; review their effects before approving them. Do not use the service to violate any law or to access systems you do not own or are not authorised to control.</p>
<h2>Availability</h2>
<p>The service is provided for your personal use and may change or be interrupted for maintenance. We aim to keep the public endpoints available but do not guarantee uninterrupted operation.</p>
<h2>Liability</h2>
<p>Hivedeck is provided "as is". To the maximum extent permitted by law, we are not liable for damage arising from commands executed on your hardware or from unavailability of the service.</p>
<h2>Changes</h2>
<p>We may update these terms. The current version is always available at this URL.</p>
<h2>Contact</h2>
<p>thechris241103@gmail.com</p>
<footer>Hivedeck · Private control centre</footer></body></html>"""


def password() -> str:
    try:
        return open(PASSWORD_FILE, encoding="utf-8").read().strip()
    except OSError:
        return ""


def secret() -> bytes:
    try:
        value = open(SECRET_FILE, "rb").read().strip()
        if value:
            return value
    except OSError:
        pass
    value = secrets.token_bytes(32)
    with open(SECRET_FILE, "wb") as fh:
        fh.write(value)
    try:
        os.chmod(SECRET_FILE, 0o600)
    except OSError:
        pass
    return value


def sign(payload: str) -> str:
    digest = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + digest


def cookie_identity(header: str) -> str | None:
    try:
        jar = SimpleCookie()
        jar.load(header)
        morsel = jar.get(COOKIE)
        if not morsel:
            return False
        raw = urllib.parse.unquote(morsel.value)
        payload, digest = raw.rsplit(".", 1)
        expected = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "==="))
        if data.get("user") != USERNAME or float(data.get("exp", 0)) <= time.time():
            return None
        # Older sessions were issued only to the original owner account.
        return str(data.get("email") or OWNER_EMAIL).strip().lower()
    except Exception:
        return None


def valid_cookie(header: str) -> bool:
    return cookie_identity(header) is not None


def cookie_domain(host: str) -> str:
    """Share the gate session across deck/n8n subdomains of hivedeck.online."""
    host = (host or "").split(":")[0].lower()
    return "; Domain=hivedeck.online" if host == "hivedeck.online" or host.endswith(".hivedeck.online") else ""


def make_cookie(host: str = "", email: str = OWNER_EMAIL) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({
        "user": USERNAME,
        "email": email,
        "exp": time.time() + SESSION_DAYS * 86400,
    }).encode()).decode().rstrip("=")
    return (f"{COOKIE}={urllib.parse.quote(sign(payload))}; Path=/; HttpOnly; "
            f"SameSite=Lax; Secure{cookie_domain(host)}; Max-Age={SESSION_DAYS * 86400}")


def make_bridge_token() -> str:
    payload = base64.urlsafe_b64encode(json.dumps({
        "user": USERNAME,
        "exp": time.time() + BRIDGE_TTL,
    }).encode()).decode().rstrip("=")
    return sign(payload)


def valid_bridge_token(token: str) -> bool:
    try:
        raw = urllib.parse.unquote(token)
        payload, digest = raw.rsplit(".", 1)
        expected = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, expected):
            return False
        data = json.loads(base64.urlsafe_b64decode(payload + "==="))
        return data.get("user") == USERNAME and float(data.get("exp", 0)) > time.time()
    except Exception:
        return False


def n8n_auth_cookie(host: str = "") -> str:
    """Sign in as the n8n owner so its UI sees an authenticated session."""
    try:
        password = open(N8N_OWNER_PASSWORD_FILE).read().strip()
    except OSError:
        return ""
    body = json.dumps({
        "emailOrLdapLoginId": N8N_OWNER_EMAIL,
        "password": password,
    }).encode()
    req = urllib.request.Request(
        N8N + "/rest/login",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            raw = response.headers.get("Set-Cookie", "")
            value = re.search(r"n8n-auth=([^;]+)", raw)
            if not value:
                return ""
            age = re.search(r"Max-Age=(\d+)", raw)
            max_age = int(age.group(1)) if age else 604800
            return (f"n8n-auth={value.group(1)}; Path=/; HttpOnly; SameSite=Lax; "
                    f"Secure{cookie_domain(host)}; Max-Age={max_age}")
    except Exception:
        return ""


def safe_next(value: str) -> str:
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    return value


def supabase_user(token: str) -> dict | None:
    """Return the verified Supabase user, or None for an invalid token."""
    if not token or not SUPABASE_URL or not SUPABASE_KEY:
        return None
    req = urllib.request.Request(
        SUPABASE_URL + "/auth/v1/user",
        headers={"apikey": SUPABASE_KEY, "Authorization": "Bearer " + token, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            data = json.loads(response.read() or b"{}")
        if not (data.get("id") and not data.get("is_anonymous")):
            return None
        data["email"] = str(data.get("email") or "").strip().lower()
        return data
    except Exception:
        return None


def _read_invites() -> dict:
    try:
        with open(INVITES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {"allowed": [], "pending": {}}
        data.setdefault("allowed", [])
        data.setdefault("pending", {})
        return data
    except (OSError, ValueError):
        return {"allowed": [], "pending": {}}


def _write_invites(data: dict) -> None:
    path = os.path.abspath(INVITES_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, path)


def allowed_email(email: str) -> bool:
    with _invites_lock:
        data = _read_invites()
    env_allowed = {item.strip().lower() for item in os.getenv("PUBLIC_DECK_ALLOWED_EMAILS", "").split(",") if item.strip()}
    return email == OWNER_EMAIL or email in env_allowed or email in {str(item).lower() for item in data["allowed"]}


def create_access_invite(email: str) -> str:
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _invites_lock:
        data = _read_invites()
        data["pending"][digest] = {"email": email, "exp": int(time.time()) + INVITE_TTL}
        _write_invites(data)
    return token


def redeem_access_invite(token: str, user: dict) -> bool:
    if not token or not user.get("email"):
        return False
    app_metadata = user.get("app_metadata") or {}
    providers = set(app_metadata.get("providers") or [])
    if app_metadata.get("provider"):
        providers.add(app_metadata["provider"])
    providers.update(identity.get("provider") for identity in user.get("identities", []) if identity.get("provider"))
    if "google" not in providers:
        return False
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _invites_lock:
        data = _read_invites()
        invite = data["pending"].get(digest)
        if not invite or int(invite.get("exp", 0)) < time.time() or invite.get("email") != user["email"]:
            return False
        del data["pending"][digest]
        data["allowed"] = sorted(set([*data["allowed"], user["email"]]))
        _write_invites(data)
    return True


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep upstream 3xx responses intact (OAuth authorization redirects)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def tunnel(client: socket.socket, request_head: bytes, host: str = TUNNEL_HOST, port: int = TUNNEL_PORT) -> None:
    try:
        upstream = socket.create_connection((host, port), timeout=10)
    except OSError:
        client.close()
        return
    upstream.sendall(request_head)

    def pump(src: socket.socket, dst: socket.socket):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    t = threading.Thread(target=pump, args=(upstream, client), daemon=True)
    t.start()
    pump(client, upstream)
    try:
        upstream.close()
    except OSError:
        pass


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _form(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 8192:
            return {}
        try:
            return dict(urllib.parse.parse_qsl(self.rfile.read(length).decode("utf-8", errors="replace")))
        except Exception:
            return {}

    def _login(self, error="", email="", next_path="/"):
        body = (LOGIN_PAGE
                .replace("{email}", html.escape(email))
                .replace("{next}", html.escape(safe_next(next_path)))
                .replace("{error}", f'<div class="err">{html.escape(error)}</div>' if error else ""))
        self._send(200, body, "text/html; charset=utf-8", {"Cache-Control": "no-store"})

    def _forward(self):
        gate_email = cookie_identity(self.headers.get("Cookie", "")) or ""
        gate_role = "owner" if gate_email == OWNER_EMAIL else ("user" if gate_email else "")
        # raw WebSocket upgrade after cookie check. n8n's push socket lives at
        # /rest/push, so tunnel upgrades on any path when proxying n8n.
        is_ws_upgrade = (self.headers.get("Upgrade") or "").lower() == "websocket"
        if is_ws_upgrade and (self.path.startswith("/ws") or UPSTREAM == "n8n"):
            head = f"{self.command} {self.path} HTTP/1.1\r\n".encode()
            for key, value in self.headers.items():
                if key.lower() in {"authorization", "host", "x-hivedeck-user-email", "x-hivedeck-user-role"}:
                    continue
                head += f"{key}: {value}\r\n".encode()
            if gate_email:
                head += f"X-Hivedeck-User-Email: {gate_email}\r\n".encode()
                head += f"X-Hivedeck-User-Role: {gate_role}\r\n".encode()
            head += b"\r\n"
            # Screen streams are served by the local backend, not the hub gateway.
            ws_path = urllib.parse.urlparse(self.path).path
            if ws_path.startswith("/ws/machines/") and ws_path.endswith("/screen"):
                tunnel(self.connection, head, host="127.0.0.1", port=8001)
            else:
                tunnel(self.connection, head)
            self.close_connection = True
            return

        length = int(self.headers.get("Content-Length") or 0)
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if length:
            data = self.rfile.read(length)
        elif "chunked" in te:
            # Streamed request bodies (SSE/MCP clients) arrive chunked.
            chunks = []
            while True:
                line = self.rfile.readline()
                if not line:
                    break
                size = int(line.split(b";", 1)[0].strip(), 16)
                if size == 0:
                    while True:
                        tail = self.rfile.readline()
                        if not tail or tail in (b"\r\n", b"\n"):
                            break
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
            data = b"".join(chunks)
        else:
            data = None
        headers = {}
        # OAuth/MCP requests authenticate with a Bearer token instead of a gate
        # cookie, so the Authorization header must reach the upstream server.
        header_names = ("Content-Type", "Accept", "Cookie")
        # Forward origin/forwarding headers so SSR (Clerk/Nitro) and n8n see the
        # real public origin instead of 127.0.0.1.
        header_names += ("Origin", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Forwarded-For", "Forwarded", "Referer")
        # /api requests carry the signed-in user's Clerk session token; the hub
        # gateway forwards it to the backend, which verifies it. Never forward
        # it to the n8n upstream.
        if UPSTREAM != "n8n" and self.path.startswith(("/mcp", "/oauth/", "/.well-known/", "/api/")):
            header_names += ("Authorization",)
        for key in header_names:
            value = self.headers.get(key)
            if value:
                headers[key] = value
        # If nginx didn't set forwarding headers, fill them so the SSR app knows
        # the public origin (otherwise Clerk builds redirect URLs for localhost).
        if self.headers.get("Host"):
            headers.setdefault("X-Forwarded-Host", self.headers.get("Host"))
        headers.setdefault("X-Forwarded-Proto", "https")
        if gate_email:
            headers["X-Hivedeck-User-Email"] = gate_email
            headers["X-Hivedeck-User-Role"] = gate_role
        if UPSTREAM == "n8n":
            url = N8N + self.path
        elif self.path.startswith(("/mcp", "/oauth/", "/.well-known/")):
            url = MCP_BACKEND + self.path
        else:
            url = DECK + self.path if not self.path.startswith("/api") else HUB + self.path
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=self.command)
            with _OPENER.open(req, timeout=120) as resp:
                streaming = "text/event-stream" in resp.headers.get("Content-Type", "").lower()
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    low = key.lower()
                    if low in {"transfer-encoding", "connection", "content-length"}:
                        continue
                    if UPSTREAM == "n8n" and low in {"x-frame-options", "content-security-policy"}:
                        continue
                    self.send_header(key, value)
                if streaming:
                    # n8n's /rest/push is an open SSE stream. Forward events as
                    # they arrive instead of waiting for EOF.
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    try:
                        while True:
                            chunk = resp.read1(4096) if hasattr(resp, "read1") else resp.read(1)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    except Exception:
                        pass
                    return
                payload = resp.read()
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            preserved = {}
            for key in ("Location", "Set-Cookie", "Cache-Control"):
                value = exc.headers.get(key)
                if value:
                    preserved[key] = value
            self._send(exc.code, payload, exc.headers.get("Content-Type", "text/plain"), preserved)
        except Exception as exc:
            self._send(502, str(exc))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/healthz":
            return self._send(200, '{"ok":true}', "application/json")
        if path == "/n8n/bridge" and UPSTREAM == "deck":
            # Deck session -> short-lived ticket -> n8n gate sets its own cookie.
            if not valid_cookie(self.headers.get("Cookie", "")):
                self.send_response(302)
                self.send_header("Location", "/auth?next=" + urllib.parse.quote("/n8n/bridge", safe=""))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            nxt = safe_next(query.get("next", ["/"])[0])
            target = (N8N_GATE_ORIGIN + "/auth/bridge?token=" + urllib.parse.quote(make_bridge_token(), safe="")
                      + "&next=" + urllib.parse.quote(nxt, safe=""))
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/auth/bridge" and UPSTREAM == "n8n":
            if not valid_bridge_token(query.get("token", [""])[0]):
                return self._send(401, "Invalid bridge ticket")
            host = self.headers.get("Host", "")
            self.send_response(303)
            self.send_header("Set-Cookie", make_cookie(host))
            n8n_cookie = n8n_auth_cookie(host)
            if n8n_cookie:
                self.send_header("Set-Cookie", n8n_cookie)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Location", safe_next(query.get("next", ["/"])[0]))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if (UPSTREAM == "n8n"
                and path not in ("/auth", "/login", "/healthz", "/auth/logout", "/logout")
                and query.get("bridge", [""])[0] != "1"
                and not valid_cookie(self.headers.get("Cookie", ""))):
            # Self-heal a direct visit to the n8n subdomain: borrow the deck's
            # session instead of serving the login HTML to asset requests.
            nxt = self.path + ("&" if "?" in self.path else "?") + "bridge=1"
            target = DECK_GATE_ORIGIN + "/n8n/bridge?next=" + urllib.parse.quote(nxt, safe="")
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        # Public compliance pages (no gate cookie needed).
        if path == "/privacy":
            return self._send(200, PRIVACY_PAGE, "text/html; charset=utf-8", {"Cache-Control": "public, max-age=3600"})
        if path == "/terms":
            return self._send(200, TERMS_PAGE, "text/html; charset=utf-8", {"Cache-Control": "public, max-age=3600"})
        if path == "/login":
            err = query.get("error", [""])[0]
            return self._login(error="Google sign-in failed." if err else "", next_path=query.get("next", ["/"])[0])
        if path in ("/auth/logout", "/logout"):
            host = self.headers.get("Host", "")
            domain = cookie_domain(host)
            clear = f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax; Secure"
            self.send_response(302)
            self.send_header("Set-Cookie", clear)
            if domain:
                self.send_header("Set-Cookie", clear + domain)
            self.send_header("Location", "/auth" if path == "/auth/logout" else "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if UPSTREAM != "n8n":
            # Deck auth is enforced by Clerk (frontend) and verified Bearer/JWT
            # tokens (backend). The legacy gate cookie would block Clerk-signed-in
            # users who never minted a proxy cookie.
            return self._forward()
        if path.startswith(PUBLIC_PATHS):
            return self._forward()
        if not valid_cookie(self.headers.get("Cookie", "")):
            if path.startswith("/api/"):
                return self._send(401, '{"error":"Sign in to Hivedeck"}', "application/json")
            # Send visitors to the React sign-in/sign-up page (animated AuthSectionOne).
            target = "/auth?next=" + urllib.parse.quote(self.path)
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._forward()

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/auth/invites":
            if cookie_identity(self.headers.get("Cookie", "")) != OWNER_EMAIL:
                return self._send(403, '{"error":"Only the owner can create access invites"}', "application/json")
            try:
                length = int(self.headers.get("Content-Length") or 0)
                form = json.loads(self.rfile.read(length) or b"{}") if 0 < length <= 8192 else {}
                email = str(form.get("email") or "").strip().lower()
            except Exception:
                email = ""
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                return self._send(400, '{"error":"Enter a valid email address"}', "application/json")
            token = create_access_invite(email)
            return self._send(201, json.dumps({"token": token, "expires_in": INVITE_TTL}), "application/json", {"Cache-Control": "no-store"})
        if path == "/auth/session":
            if (self.headers.get("Content-Type") or "").startswith("application/json"):
                try:
                    form = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                except Exception:
                    form = {}
            else:
                form = self._form()
            token = str(form.get("access_token") or "").strip()
            user = supabase_user(token)
            if not user:
                return self._send(401, '{"error":"Invalid Google session"}', "application/json")
            if not allowed_email(user["email"]) and not redeem_access_invite(str(form.get("invite_token") or ""), user):
                return self._send(403, '{"error":"This Google account is not allowed yet. Ask the owner for an invite link."}', "application/json")
            self.send_response(303)
            self.send_header("Set-Cookie", make_cookie(self.headers.get("Host", ""), user["email"]))
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/login":
            form = self._form()
            email = form.get("email", "").strip()
            pwd = form.get("password", "")
            nxt = safe_next(form.get("next", "/"))
            allowed = {USERNAME, USERNAME + "@hivedeck.ai", USERNAME + "@hivedeck.local"}
            if email not in allowed or not hmac.compare_digest(pwd, password()):
                return self._login("Incorrect email or password.", email, nxt)
            self.send_response(303)
            self.send_header("Set-Cookie", make_cookie(self.headers.get("Host", "")))
            self.send_header("Location", nxt)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        # MCP/OAuth/well-known endpoints handle their own authentication and
        # must be reachable without a gate cookie (MCP account linking).
        if UPSTREAM != "n8n":
            return self._forward()
        if path.startswith(PUBLIC_PATHS):
            return self._forward()
        if not valid_cookie(self.headers.get("Cookie", "")):
            if path.startswith("/api/"):
                return self._send(401, '{"error":"Sign in to Hivedeck"}', "application/json")
            return self._send(302, b"", headers={"Location": "/login?next=" + urllib.parse.quote(self.path)})
        self._forward()

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_HEAD = do_GET


if __name__ == "__main__":
    if not password():
        value = secrets.token_urlsafe(18)
        with open(PASSWORD_FILE, "w", encoding="utf-8") as fh:
            fh.write(value + "\n")
        os.chmod(PASSWORD_FILE, 0o600)
        print("generated password at", PASSWORD_FILE)
    secret()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Proxy)
    print(f"public deck gate on 127.0.0.1:{PORT} (login: {USERNAME})")
    server.serve_forever()
