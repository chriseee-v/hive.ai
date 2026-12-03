#!/usr/bin/env python3
"""Hivedeck Wake-on-LAN sender (tiny, stdlib only).

Run this on a device that is ALWAYS ON and on the SAME physical LAN as the PC you want to wake.
It exposes a tiny local HTTP API so Hivedeck / your phone can ask it to send a magic packet.

    python3 wol-sender.py --port 8899 --token CHANGE_ME

Then point the Hivedeck backend at it by setting:
    COMMAND_CENTRE_WOL_SENDER_URL=http://<sender-ip>:8899
    COMMAND_CENTRE_WOL_SENDER_TOKEN=<token>

Endpoints:
    GET  /health   -> {"ok": true}
    POST /wake     body {"mac": "...", "broadcast": "255.255.255.255", "port": 9}
                   header Authorization: Bearer <token>
"""
from __future__ import annotations

import argparse
import hmac
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = ""


def normalize(mac: str) -> tuple[str, bytes]:
    parts = [p for p in str(mac or "").strip().replace("-", ":").replace(".", ":").split(":") if p]
    if len(parts) != 6 or any(len(p) != 2 for p in parts):
        raise ValueError("invalid MAC")
    octets = bytes(int(p, 16) for p in parts)
    return ":".join(p.upper() for p in parts), octets


def send(mac: str, broadcast: str = "255.255.255.255", port: int = 9) -> dict:
    mac_norm, octets = normalize(mac)
    packet = b"\xff" * 6 + octets * 16
    dest = broadcast or "255.255.255.255"
    sent = []
    for addr in dict.fromkeys([dest, "255.255.255.255"]):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(packet, (addr, int(port)))
        s.close()
        sent.append(f"{addr}:{port}")
    return {"ok": True, "mac": mac_norm, "sent_to": sent}


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not TOKEN:
            return True
        h = self.headers.get("Authorization", "")
        return h.lower().startswith("bearer ") and hmac.compare_digest(h[7:].strip(), TOKEN)

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json(200, {"ok": True, "service": "hivedeck-wol-sender"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/wake"):
            self._json(404, {"error": "not found"})
            return
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            result = send(str(body.get("mac") or ""), str(body.get("broadcast") or ""), int(body.get("port") or 9))
            self._json(200, result)
        except Exception as exc:
            self._json(400, {"error": str(exc)})

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--token", default="")
    a = ap.parse_args()
    TOKEN = a.token
    print(f"Hivedeck WoL sender on 0.0.0.0:{a.port} (token={'set' if TOKEN else 'none'})")
    ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()
