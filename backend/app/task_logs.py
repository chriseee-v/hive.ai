"""Bounded task event replay; owned reads are authorized by the API handlers."""
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

class TaskLogStore:
    def __init__(self, capacity: int = 500):
        self.capacity = capacity
        self.events: dict[str, deque[dict[str, Any]]] = defaultdict(lambda: deque(maxlen=capacity))
        self.sequence: dict[str, int] = defaultdict(int)

    def record(self, event: dict[str, Any]) -> dict[str, Any]:
        task_id = event["task_id"]
        self.sequence[task_id] += 1
        row = {**event, "id": f"{task_id}-{self.sequence[task_id]}", "sequence": self.sequence[task_id], "created_at": datetime.now(timezone.utc).isoformat()}
        self.events[task_id].append(row)
        return row

    def after(self, task_id: str, sequence: int) -> list[dict[str, Any]]:
        return [row for row in self.events.get(task_id, ()) if row["sequence"] > sequence]

def owned_tasks(tasks: dict[str, Any], user_id: str, agent_id: str | None = None) -> list[Any]:
    return sorted([task for task in tasks.values() if task.user_id == user_id and (agent_id is None or task.agent_id == agent_id)], key=lambda task: task.created_at, reverse=True)