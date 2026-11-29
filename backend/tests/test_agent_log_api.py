from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import main
from app.models import Task
from app.task_logs import TaskLogStore

@pytest.fixture
def client(monkeypatch):
    async def identity(token):
        if token not in {"owner-a", "owner-b"}:
            raise HTTPException(401, "Sign in required")
        return token
    monkeypatch.setattr(main, "verify_identity", AsyncMock(side_effect=identity))
    monkeypatch.setattr(main, "tasks", {"task-a": Task(id="task-a", prompt="Read CPU", agent_id="ollama", status="running", user_id="owner-a"), "task-b": Task(id="task-b", prompt="Other account", agent_id="ollama", user_id="owner-b")})
    monkeypatch.setattr(main, "task_log_store", TaskLogStore())
    main.task_log_store.record({"type": "task.output", "task_id": "task-a", "payload": {"text": "Reading CPU"}})
    main.task_log_store.record({"type": "task.output", "task_id": "task-a", "payload": {"text": "CPU usage 24%"}})
    with TestClient(main.app) as value:
        yield value

def test_agent_task_list_only_returns_callers_tasks(client):
    response = client.get("/api/tasks?agent_id=ollama", headers={"Authorization": "Bearer owner-a"})
    assert response.status_code == 200
    assert [task["id"] for task in response.json()] == ["task-a"]
    assert client.get("/api/tasks").status_code == 401

def test_private_logs_require_task_ownership(client):
    assert client.get("/api/tasks/task-a/events", headers={"Authorization": "Bearer owner-b"}).status_code == 404
    response = client.get("/api/tasks/task-a/events?after=1", headers={"Authorization": "Bearer owner-a"})
    assert response.status_code == 200
    assert [row["payload"]["text"] for row in response.json()["events"]] == ["CPU usage 24%"]

def test_websocket_replays_only_unseen_events_using_one_use_ticket(client):
    receipt = client.post("/api/tasks/task-a/stream-ticket", headers={"Authorization": "Bearer owner-a"})
    assert receipt.status_code == 200
    ticket = receipt.json()["ticket"]
    with client.websocket_connect(f"/ws/tasks/task-a?ticket={ticket}&after=1") as socket:
        assert socket.receive_json()["type"] == "task.snapshot"
        replay = socket.receive_json()
        assert replay["sequence"] == 2 and replay["payload"]["text"] == "CPU usage 24%"
    assert ticket not in main.stream_tickets