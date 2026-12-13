from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AgentState(str, Enum):
    stopped = "stopped"
    idle = "idle"
    running = "running"
    blocked = "blocked"


class Agent(BaseModel):
    id: str
    name: str
    kind: str
    description: str
    state: AgentState = AgentState.stopped
    enabled: bool = True
    requires_approval: bool = False
    deck_context: dict[str, Any] | None = None
    logo: str | None = None


class TaskCreate(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    agent_id: str = "demo"
    model: str | None = None
    parent_task_id: str | None = None
    conversation_id: str = ""
    approved: bool = False
    context: str = Field(default="", max_length=12000)
    thread_id: str | None = None
    workspace_context: dict[str, Any] | None = None


class Task(BaseModel):
    id: str
    prompt: str
    agent_id: str
    status: str = "queued"
    result: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    approval_required: bool = False
    mode: str | None = None
    reason: str | None = None
    plan: list[str] = Field(default_factory=list)
    tool_proposal_id: str | None = None
    tool_proposal: dict[str, Any] | None = None
    repair_attempts: int = 0
    repair_note: str | None = None
    tenant_id: str = ""
    owner_email: str = ""
    model: str | None = None
    parent_task_id: str = ""


class ApprovalDecision(BaseModel):
    approved: bool


class Event(BaseModel):
    type: str
    task_id: str
    payload: dict[str, Any] = Field(default_factory=dict)

