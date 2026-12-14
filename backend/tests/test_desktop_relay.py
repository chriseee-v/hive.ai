"""Desktop companion relay: registration + browser-action proxying.

Agents on EC2 should drive the user's Electron app browser pane via
/api/desktop-browser/* when a companion is registered, and get a clear
409 (→ EC2 Playwright fallback in the prompt) when none is.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import app

LOCKED = ("127.0.0.1", 50001)
HEADERS = {
    "x-hivedeck-gateway-token": "test-gateway-secret",
    "x-hivedeck-user-email": "owner@example.com",
    "x-hivedeck-user-role": "owner",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMAND_CENTRE_ADMIN_DIR", str(tmp_path / "admin"))
    monkeypatch.setattr(auth, "GATEWAY_TOKEN", "test-gateway-secret")
    with TestClient(app, client=LOCKED, headers=HEADERS) as c:
        yield c


class _FakeCompanion(BaseHTTPRequestHandler):
    records = []

    def log_message(self, *args):  # silence test server logging
        pass

    def _reply(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        type(self).records.append((self.command, self.path, self.headers.get("x-hivedeck-desktop-token")))
        if self.path == "/health":
            self._reply({"ok": True, "browser": {"url": "https://example.com/", "title": "Example"}})
        elif self.path == "/browser/state":
            self._reply({"active": True, "url": "https://example.com/"})
        else:
            self._reply({"error": "unknown"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            body = {}
        type(self).records.append((self.command, self.path, self.headers.get("x-hivedeck-desktop-token"), body))
        if self.path in ("/browser/open", "/browser/navigate"):
            self._reply({"ok": True, "url": body.get("url", "")})
        else:
            self._reply({"ok": True})


@pytest.fixture
def fake_companion():
    _FakeCompanion.records = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeCompanion)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", _FakeCompanion.records
    server.shutdown()
    server.server_close()


def test_desktop_browser_409_when_not_registered(client):
    status = client.get("/api/desktop-browser/status")
    assert status.status_code == 200
    assert status.json() == {"connected": False, "registered": False}
    resp = client.post("/api/desktop-browser/open", json={"url": "https://www.youtube.com"})
    assert resp.status_code == 409
    assert "desktop companion" in resp.json()["detail"].lower()


def test_register_rejects_nonlocal_base_url(client):
    resp = client.post("/api/desktop/register", json={"baseUrl": "https://evil.example.com", "token": "x"})
    assert resp.status_code == 422


def test_register_and_proxy_open(client, fake_companion):
    base_url, records = fake_companion
    resp = client.post("/api/desktop/register", json={"baseUrl": base_url, "token": "tok123"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["baseUrl"] == base_url

    status = client.get("/api/desktop-browser/status")
    assert status.json()["connected"] is True

    opened = client.post("/api/desktop-browser/open", json={"url": "https://www.youtube.com"})
    assert opened.status_code == 200, opened.text
    assert opened.json() == {"ok": True, "url": "https://www.youtube.com"}
    # Token forwarded to the companion on every call.
    assert records, "companion received no calls"
    assert all(r[2] == "tok123" for r in records)
