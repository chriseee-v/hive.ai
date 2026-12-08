# Hivedeck and Agentic Design Principles

Hivedeck is built around the agentic-design pattern catalog
([agentic-design.ai/patterns](https://agentic-design.ai/patterns)): 24 categories of
patterns for reasoning, memory, tools, multi-agent coordination, security,
evaluation, and human interaction. This page maps each principle to where it is
actually implemented in Hivedeck, so the claim can be checked in code.

## How Hivedeck applies the catalog

| Principle (catalog category) | Hivedeck implementation |
| --- | --- |
| **Routing** | `backend/app/orchestrator.py` routes each request: T3 Code is the reasoning router (`T3CodeClient`), with deterministic fast paths for Windows, web, and explicit agent selection. Explicit playground agents run directly, never re-routed. |
| **Supervisor-Worker / Multi-Agent** | The Orchestrator agent plans and delegates; each built agent runs as its own named T3 thread (`backend/app/agents.py`, `OpenCodeWorker`), and thread IDs persist per agent (`t3_agent_threads.json`) so agents keep identity across runs. |
| **Episodic Memory Retrieval & Injection** | `backend/app/brain_vector.py` stores each completed task as an episode and injects the top similar episodes into new prompts (`reuse_block`), surfaced as `task.brain_reuse`. |
| **Memory Consolidation, Decay & Contradiction Resolution** | `record_outcome` merges near-duplicate episodes (cosine ≥ 0.95), tracks hit counts, refreshes `updated_at`, and caps the store (`HIVEDECK_BRAIN_MAX_ROWS`, default 1000). `consolidate()` runs on backfill. |
| **Knowledge Retrieval (RAG)** | Hybrid retrieval: ONNX embeddings (`fastembed`, bge-small, 384-dim) for meaning plus TF-IDF for precision; falls back to lexical-only if the model is unavailable. Vault sources and wiki notes live in `backend/app/second_brain.py`. |
| **Context Management** | Prompts are bounded: conversation context is capped, brain context is capped, and reuse blocks are trimmed before injection (`backend/app/main.py`, `execute()`). |
| **Tool Use / Function Calling** | `tools/hivedeck-mcp.py` exposes Hivedeck tools (machines, shell, tasks, brain read/write, media, hardware) over MCP; `hub/agent/agent.py` executes device/browser actions locally. |
| **Planning** | Tasks carry a `plan` list shown in the UI; the Orchestrator decomposes multi-step goals into sub-tasks and delegates them. |
| **Human-in-the-Loop** | Actions that require approval stop at `awaiting_approval` and are decided from the Review tab or the Jobs board (`/api/tasks/{id}/approval`). |
| **Human-on-the-Loop Monitoring** | The Swarm playground streams the running trace; the Jobs Kanban shows the live queue and supports cancel/approve/deny. |
| **Observability / Evaluation** | Every step is an event (`task.routing`, `task.route_selected`, `task.brain_context`, `task.brain_reuse`, `task.thinking`, `task.trace`, `task.progress`, `task.completed`), persisted with the conversation and rendered as a collapsible trace. |
| **Durable Execution** | Task events and thread IDs persist, and agent conversations are saved server-side (and to Supabase when configured), so reloads resume where you left off. |
| **Reflection / Learning** | Completed task outcomes feed back into the brain; the next similar task receives the prior result as reusable context instead of starting from scratch. |
| **Security & Privacy** | Tenant isolation on tasks, agents, devices, browser, and brain data; owner-only guardrails for shared integrations; secrets stay in `.env`; the browser treats page content as untrusted. |
| **Resource-Aware Optimization** | Browser frames use JPEG at reduced quality, polling skips overlapping refreshes, voice uses greedy Whisper decoding, and the brain uses a small ONNX model instead of a GPU stack. |

## Concrete flow of one request

```
User goal
  -> Router (T3 Code)                         [Routing]
  -> explicit agent? run directly             [Routing fast path]
  -> Brain retrieval (hybrid embeddings)      [Episodic Memory / RAG]
  -> Inject agent registry + memories         [Context Management]
  -> Named T3 thread (start or send)          [Supervisor-Worker / Durable Execution]
  -> Stream trace events                     [Observability]
  -> Approval gate when risky                [Human-in-the-Loop]
  -> Outcome stored + consolidated            [Reflection / Memory Consolidation]
```

## Rules the code follows

1. **Brain before work.** Every run queries the brain first; similar past work is
   injected, not repeated.
2. **Nothing is silently shared.** Every tenant-scoped endpoint filters by tenant;
   global integrations stay owner-only until isolated.
3. **Every action is traceable.** If the UI says an agent did something, there is a
   corresponding event with the real data.
4. **Agents have identity.** Each agent is a named T3 thread with its own stored
   instructions, not an anonymous prompt.
5. **Approval for the irreversible.** Broad deletions and sensitive actions pause
   for a human decision.

## Where to read more

- [FEATURES.md](./FEATURES.md) — what each surface does.
- [VERSION_HISTORY.md](./VERSION_HISTORY.md) — when each capability landed.
- [agentic-design.ai/patterns](https://agentic-design.ai/patterns) — the catalog itself.
