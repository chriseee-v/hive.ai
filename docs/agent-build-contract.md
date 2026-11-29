# Agent builder handoff

The Swarm builder submits `POST /api/agents/build` to the existing configured Command Centre origin. This frontend update does **not** install a backend agent builder. A missing endpoint is shown as an error, never a successful build.

## Request

```json
{
  "schema_version": 1,
  "action": "build_agent",
  "agent": {
    "name": "Scout",
    "description": "Research assistant",
    "instructions": "Summarize findings and cite sources.",
    "provider": "ollama",
    "model": "",
    "machine_id": "local",
    "tools": ["web_search"],
    "enabled": false,
    "requires_approval": true
  },
  "auto_start": false
}
```

Machine IDs and tool names come from `/api/machines` and `/api/tools`. Empty model means provider default. The browser includes the current account bearer token when signed in.

## Backend requirements

- Authenticate the caller and authorize ownership/access to the target machine and agent registry; reject unauthenticated callers.
- Validate fields, provider availability, tool allowlist, instruction length and schema version server-side. Never treat client `requires_approval` as authorization.
- Persist the specification scoped to the caller; register the resulting agent disabled. Do not run arbitrary supplied instructions during configuration.
- Return HTTP 202 with `{ "id": "build-task-id", "status": "queued" }`, or HTTP 201 with `{ "id": "agent-id", "status": "created" }` only after durable registration.
- Expose created agents through the existing `/api/agents` list. Async builds should use existing task status/review APIs and preserve explicit approval before activation.
- Return 400/422 for validation, 401/403 for access, 409 for conflicts, and 503 for unavailable providers.
- Apply request deduplication server-side. The frontend disables repeat clicks while awaiting a receipt and never automatically retries a failed or ambiguous POST.

The frontend displays the receipt status only; it does not infer build completion from request acceptance.