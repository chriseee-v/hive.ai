# Hivedeck Docs

Detailed reference for what Hivedeck includes.

## Table of Contents
- [Product Overview](#product-overview)
- [Architecture](#architecture)
- [Core Features](#core-features)
- [In-App Browser](#in-app-browser)
- [Multi-Tenant Isolation](#multi-tenant-isolation)
- [Voice Control](#voice-control)
- [Agent + MCP](#agent--mcp)
- [Security Notes](#security-notes)

---

## Product Overview

Hivedeck is a local-first command deck for managing machines, AI agents, automations, and connected devices from one interface. It is designed to be practical: real status when available, explicit errors when not, and tenant isolation for customer environments.

## Architecture

```text
┌──────────────────────────────┐
│        Hivedeck UI          │  React + Vite + TanStack
│  Dashboard / Browser / Chat  │
└──────────────┬───────────────┘
               │ HTTPS
┌──────────────▼───────────────┐
│      EC2 Brain / Gateway      │  FastAPI + Hub + Proxy
│ auth • tenancy • routing      │
│ orchestration • audit/state   │
└───────┬───────────────┬───────┘
        │               │
        │               │ WebSocket/HTTP
        │        ┌──────▼──────────────┐
        │        │  Local Hive Agent    │  Windows/local machine
        │        │ tools • browser • hw │
        │        └──────────────────────┘
        │
┌───────▼───────────────┐
│   T3 / AI services     │  provider/model runtime (owner-scoped / isolated by plan)
└───────────────────────┘
```

### Design rule
**Brain on EC2, execution local when needed.**  
EC2 handles identity, permissions, routing, and orchestration. Local agents handle machine-local/browser/device actions.

## Core Features

| Area | What it does |
|---|---|
| **Swarm** | View/manage backend agents, start/stop/delete built agents, dispatch tasks. |
| **Command Centre** | Chat/agent workflows and T3 integration surface. |
| **Machines** | Connected machines, status, Windows/process/browser/workspace views (capability-dependent). |
| **Hardware** | Host telemetry and controls where available. |
| **Containers** | Docker/container visibility and actions (host-dependent). |
| **Logs/Audit** | Task/event logs and audit trail. |
| **Work/Hours/Money/Inbox** | Workspace/productivity views. |
| **PlayStation/Lights/Music** | Device integrations (tenant/owner scoped as configured). |
| **MCP** | Exposes Hivedeck tools to AI clients via stdio MCP server. |

## In-App Browser

### Web tab (Hivedeck)
- URL bar + back/forward/reload/start/close.
- Live screenshot preview.
- Direct interaction: click, scroll, type, key press.
- DOM inspect/pick endpoint support.
- Routed through hub to the connected local agent for local execution.

### Desktop shell (Cursor-like)
- Electron app in `desktop/`.
- Real embedded Chromium browser pane next to Hivedeck.
- Inspect mode for picking element selector/text/HTML/box.
- Best option for true native webview feel.

## Multi-Tenant Isolation

Current foundation includes:
- Tenant identity resolution from gate headers.
- Tenant-scoped task/agent/machine filtering.
- Tenant-namespaced PS5 and alarm/device state.
- Owner-only guardrails for shared/global integrations until isolated (e.g. shared T3, global lights/music).
- Hub gateway filtering for device routing by owner.

See [VERSION_HISTORY.md](./VERSION_HISTORY.md) for rollout status.

## Voice Control

- Mic button in chat and global voice control.
- Browser SpeechRecognition when available.
- Clear error handling (permission/no speech/audio/network).
- Local recording fallback: record audio -> `POST /api/voice/transcribe` -> local STT engine (Handy/whisper) when available.

## Agent + MCP

- `hub/agent/agent.py`: local machine agent (status/shell/api/hardware/browser actions).
- `tools/hivedeck-mcp.py`: MCP stdio server for AI clients.
- `installer/join.ps1`: join/install flow for connecting a machine.

## Security Notes

- Do not commit secrets (`.env`, tokens, PEM keys, device tokens).
- Tenant isolation is enforced in code paths where implemented; shared/global integrations remain owner-only until fully partitioned.
- Treat browser/DOM content as untrusted data.
