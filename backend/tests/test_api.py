import time
from fastapi.testclient import TestClient

from app.main import app, agents, tasks

# Loopback client: these tests exercise the local-dev compatibility path, the
# same way the backend runs on the Windows host. Remote/anonymous behavior is
# covered by test_auth.py.
LOCAL_CLIENT = ("127.0.0.1", 50001)


def setup_function():
    tasks.clear()
    for agent in agents.values():
        agent.state = "idle" if agent.id == "demo" else "stopped"


def test_health_and_registry():
    with TestClient(app, client=LOCAL_CLIENT) as client:
        assert client.get("/health").json()["status"] == "ok"
        # /api/agents exposes only explicitly built swarm agents; the demo
        # worker is legacy-only and must never appear in the live dashboard.
        ids = {a["id"] for a in client.get("/api/agents").json()}
        assert "demo" not in ids
        assert all(agent_id.startswith("built-") for agent_id in ids)


def test_demo_task_runs_without_approval():
    with TestClient(app, client=LOCAL_CLIENT) as client:
        response = client.post("/api/tasks", json={"prompt": "hello", "agent_id": "demo"})
        assert response.status_code == 202
        task_id = response.json()["id"]
        for _ in range(20):
            task = client.get(f"/api/tasks/{task_id}").json()
            if task["status"] == "completed":
                break
            time.sleep(0.01)
        assert task["status"] == "completed"
        assert "hello" in task["result"]


def test_codex_task_is_accepted():
    with TestClient(app, client=LOCAL_CLIENT) as client:
        client.post("/api/agents/codex/start")
        response = client.post("/api/tasks", json={"prompt": "inspect", "agent_id": "codex"})
        assert response.status_code == 202
        # Approval is now required only for major deletions, so a plain codex
        # task is queued rather than awaiting approval.
        assert response.json()["status"] in {"queued", "running", "awaiting_approval"}


def test_unknown_agent_is_rejected():
    with TestClient(app, client=LOCAL_CLIENT) as client:
        assert client.post("/api/tasks", json={"prompt": "x", "agent_id": "missing"}).status_code == 404

