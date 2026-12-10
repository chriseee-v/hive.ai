"""Security regression tests for identity handling (report findings F-01..F-04).

Covers:
- client-supplied owner headers are ignored from untrusted hosts
- an explicit gateway secret makes header identity trustworthy
- a tenant cannot read another tenant's task
- WebSockets reject unauthenticated clients
- mail accounts/credentials are tenant-scoped
"""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth, mail_provider, main
from app.models import Task

UNTRUSTED = ("203.0.113.9", 50002)
LOCKED = ("127.0.0.1", 50003)


@pytest.fixture
def untrusted_client():
    with TestClient(main.app, client=UNTRUSTED) as client:
        yield client


@pytest.fixture
def gateway_client(monkeypatch):
    monkeypatch.setattr(auth, "GATEWAY_TOKEN", "test-gateway-secret")
    headers = {
        "x-hivedeck-gateway-token": "test-gateway-secret",
        "x-hivedeck-user-email": "owner@example.com",
        "x-hivedeck-user-role": "owner",
    }
    with TestClient(main.app, client=LOCKED, headers=headers) as client:
        yield client


def test_spoofed_owner_headers_from_untrusted_host_are_rejected(untrusted_client):
    response = untrusted_client.get(
        "/api/agents",
        headers={"x-hivedeck-user-email": "thechris241103@gmail.com",
                 "x-hivedeck-user-role": "owner"},
    )
    assert response.status_code == 401


def test_unauthenticated_sensitive_endpoint_is_rejected(untrusted_client):
    for path in ("/api/agents", "/api/repos/token", "/api/mail/accounts", "/api/logs"):
        assert untrusted_client.get(path).status_code == 401, path


def test_gateway_secret_makes_header_identity_trustworthy(gateway_client):
    assert gateway_client.get("/api/agents").status_code == 200
    me = gateway_client.get("/api/me").json()
    assert me["email"] == "owner@example.com"
    assert me["is_owner"] is True


def test_tenant_cannot_read_another_tenants_task(monkeypatch):
    monkeypatch.setattr(auth, "GATEWAY_TOKEN", "test-gateway-secret")
    headers = {
        "x-hivedeck-gateway-token": "test-gateway-secret",
        "x-hivedeck-user-email": "tenant-a@example.com",
        "x-hivedeck-user-role": "user",
    }
    monkeypatch.setitem(
        main.tasks, "task-other",
        Task(id="task-other", prompt="private", agent_id="demo", tenant_id="tenant-b", owner_email="b@example.com"),
    )
    with TestClient(main.app, client=LOCKED, headers=headers) as client:
        assert client.get("/api/tasks/task-other").status_code in (403, 404)


def test_websocket_rejects_unauthenticated_client(untrusted_client):
    with pytest.raises(WebSocketDisconnect):
        with untrusted_client.websocket_connect("/ws/tasks/anything"):
            pass


def test_mail_accounts_and_tokens_are_tenant_scoped(monkeypatch):
    fixture = {
        "a1": {"id": "a1", "address": "a@example.com", "access_token": "tok-a", "owner_id": "tenant-a"},
        "b1": {"id": "b1", "address": "b@example.com", "access_token": "tok-b", "owner_id": "tenant-b"},
        "__pending": {},
    }
    monkeypatch.setattr(mail_provider, "_read", lambda: fixture)

    assert [a["id"] for a in mail_provider.accounts("tenant-a")] == ["a1"]
    assert {a["id"] for a in mail_provider.accounts(None)} == {"a1", "b1"}  # owner view
    assert mail_provider._token("a1", "tenant-a") == "tok-a"
    with pytest.raises(KeyError):
        mail_provider._token("b1", "tenant-a")
