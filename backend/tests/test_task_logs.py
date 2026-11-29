from datetime import datetime, timezone
from types import SimpleNamespace
from app.task_logs import TaskLogStore, owned_tasks

def test_log_replay_is_ordered_and_does_not_repeat_acknowledged_events():
    store = TaskLogStore()
    first = store.record({"task_id": "task-a", "type": "task.output", "payload": {"text": "Reading CPU"}})
    second = store.record({"task_id": "task-a", "type": "task.output", "payload": {"text": "CPU read"}})
    assert first["sequence"] == 1 and second["sequence"] == 2
    assert store.after("task-a", 1) == [second]
    assert store.after("task-b", 0) == []

def test_bounded_replay_keeps_latest_logs_without_reusing_sequences():
    store = TaskLogStore(capacity=2)
    for number in range(3):
        store.record({"task_id": "task-a", "type": "task.output", "payload": {"text": str(number)}})
    assert [row["sequence"] for row in store.after("task-a", 0)] == [2, 3]

def test_agent_task_list_is_owner_scoped():
    now = datetime.now(timezone.utc)
    tasks = {"a": SimpleNamespace(id="a", user_id="owner-a", agent_id="ollama", created_at=now), "b": SimpleNamespace(id="b", user_id="owner-b", agent_id="ollama", created_at=now), "c": SimpleNamespace(id="c", user_id="owner-a", agent_id="codex", created_at=now)}
    assert [task.id for task in owned_tasks(tasks, "owner-a", "ollama")] == ["a"]
    assert {task.id for task in owned_tasks(tasks, "owner-a")} == {"a", "c"}