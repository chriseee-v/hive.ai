#!/usr/bin/env python3
"""Public deck auth gate - HTTP Basic auth in front of deck + hub API.

Tailscale Funnel terminates TLS publicly and forwards to this process on
127.0.0.1:3443. This proxy requires a password, then forwards:
  /      -> 127.0.0.1:3002  (deck frontend)
  /api   -> 127.0.0.1:8787/api (hub gateway)
  /ws    -> 127.0.0.1:8787/ws (agent/hub websockets)
"""
from __future__ import annotations

import base64
import hmac
import os
import secrets
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin

PORT = int(os.getenv("PUBLIC_DECK_PORT", "3443"))
DECK = os.getenv("PUBLIC_DECK_BACKEND", "http://127.0.0.1:3002").rstrip("/")
HUB = os.getenv("PUBLIC_HUB_BACKEND", "http://127.0.0.1:8787").rstrip("/")
USER = os.getenv("PUBLIC_DECK_USER", "hivedeck")
PASSWORD_FILE = os.getenv("PUBLIC_DECK_PASSWORD_FILE", "/home/ubuntu/hivedeck-public-password")


def password() -> str:
    try:
        return open(PASSWORD_FILE, encoding="utf-8").read().strip()
    except OSError:
        return ""


def authorized(handler: BaseHTTPRequestHandler) -> bool:
    header = handler.headers.get("Authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        raw = base64.b64decode(header[6:].strip()).decode("utf-8")
        user, pwd = raw.split(":", 1)
    except Exception:
        return False
    return hmac.compare_digest(user, USER) and hmac.compare_digest(pwd, password())


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _target(self):
        path = self.path
        if path.startswith("/api/"):
            return HUB + path
        if path == "/api":
            return HUB + "/api"
        if path.startswith("/ws"):
            return HUB + path
        return DECK + path

    def _forward(self):
        if not authorized(self):
            body = b"Hivedeck - authentication required"
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Hivedeck"')
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else None
        headers = {}
        for key in ("Content-Type", "Accept", "Authorization", "Cookie"):
            value = self.headers.get(key)
            if value:
                headers[key] = value
        url = self._target()
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=self.command)
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = resp.read()
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    if key.lower() in {"transfer-encoding", "connection", "content-length"}:
                        continue
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type", "text/plain"))
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except Exception as exc:
            payload = str(exc).encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_PATCH = _forward
    do_DELETE = _forward
    do_HEAD = _forward


if __name__ == "__main__":
    if not password():
        secret = secrets.token_urlsafe(18)
        with open(PASSWORD_FILE, "w", encoding="utf-8") as fh:
            fh.write(secret + "\n")
        os.chmod(PASSWORD_FILE, 0o600)
        print("generated password at", PASSWORD_FILE)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Proxy)
    print(f"public deck auth gate on 127.0.0.1:{PORT}")
    server.serve_forever()
