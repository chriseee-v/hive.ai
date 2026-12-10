---
name: hivedeck-brain
description: Use the Hivedeck Second Brain (knowledge graph) before starting work, and spawn native T3 subagents via delegate_task so lineage stays visible in T3. Use for any task that might repeat past work, needs swarm delegation, or should be recorded back into the brain.
---

# Hivedeck Brain + Native Delegation

## 1. Query the brain first (before reasoning from scratch)

- MCP tool: `hivedeck_brain_query` — one compact search across facts, past
  task outcomes and notes. Returns short summaries with `id`+`type`.
- Fetch full detail only when needed: `hivedeck_brain_fetch` by id+type.
- Also check the graph directly when entities are named in the request:
  known relationships (e.g. “X uses Y”, “agent completed task T”) come back
  from the brain query/context — reuse proven approaches instead of
  re-deriving them.
- If the shell is your only route: `hivedeck` CLI / MCP `hivedeck_api` tool.

## 2. Spawn subagents natively (preferred)

- Use T3’s native `delegate_task` tool (search the tool catalog for
  `delegate_task` if it is not directly listed). Delegated children run as
  linked subagent threads under your thread — lineage stays visible in the
  T3 UI (“Previous agents”), and you can wait/collect their results.
- Use `delegate_task` for: parallel research/map tasks, independent
  subtasks, anything you would otherwise narrate yourself.
- Do NOT spawn subagents by inventing conversations in plain text.

## 3. Hivedeck-registered agents (Sentinel, built agents)

- Discover them with `hivedeck_agents` (MCP) or `GET /api/agents`.
- Delegate via the backend API only for registered Hivedeck agents:
  `POST http://127.0.0.1:8001/api/orchestrate`
  with `Authorization: Bearer <delegation token from your system note>`
  (loopback; never hunt for passwords/token files, never hub port 8787).
- Always include `"parent_task_id": "<your task id from the system note>"`
  so the child links back to your thread.

## 4. Record what worked

- End with a concise result: what was done, which tools/agents were used,
  and any durable fact worth keeping.
- Save durable facts with `hivedeck_brain_remember` (explicit facts only —
  completions are auto-recorded as outcomes + graph relations by the
  backend; do not duplicate raw transcripts).
