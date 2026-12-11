<div align="center">

# Hivedeck

**Local-first command deck for machines, AI agents, devices, and automations.**

[Features](./docs/FEATURES.md) • [Version History](./docs/VERSION_HISTORY.md) • [Docs](./docs/FEATURES.md)

</div>

---

## What is Hivedeck?

Hivedeck is a local-first control centre that brings your machines, AI agents, tasks, and connected devices into one secure dashboard. It’s built for real operations: monitor systems, control hardware, run workflows, and manage automations from a single interface.

> **Design principle:** Brain on EC2, execution local when needed.  
> EC2 handles auth, routing, tenancy, and orchestration. Local connected agents handle machine/browser/device actions.

## ✨ Highlights

- **Multi-tenant foundation** — tenant-aware identity, scoped tasks/agents/machines, and owner-guarded shared integrations.
- **In-app browser (no relay)** — interactive browser tab routed to a local connected PC agent; plus a Cursor-style Electron desktop shell with a real embedded Chromium pane.
- **Swarm & Agent Builder** — run backend agents, create built agents, inspect task logs.
- **Machine control** — connected machine visibility, Windows/process/workspace/screen flows (capability-dependent).
- **Voice control** — mic commands with browser STT + local recording fallback.
- **MCP integration** — control Hivedeck from AI clients via MCP.
- **Device integrations** — PlayStation, lights, music, Docker, and more (host/config dependent).

## 🧭 Main Tabs

| Group | Tabs |
|---|---|
| Command | Swarm, Command Centre, Machines, Review, Connect |
| Systems | Hardware, Containers, Servers, Logs, Devices, Audit, Changes, Compute |
| Workspace | Work, Hours, Money, Inbox, Blueprints, Repos, Automations, Browser, Test Tabs |
| Personal | Music, PlayStation, Lights |

## 🏗 Architecture

```text
Hivedeck UI (React/Vite/TanStack)
        │
        ▼
EC2 Brain (FastAPI/Hub/Proxy)  ── auth • tenancy • routing • orchestration
        │
        ▼
Local Hive Agent (Windows/PC)  ── status • shell • hardware • browser
```

More detail: [docs/FEATURES.md](./docs/FEATURES.md)

## 🚀 Quick Start (local)

### Frontend
```powershell
cd frontend
npm install
npm run dev
```

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

### Desktop in-app browser (Cursor-style)
```powershell
cd desktop
npm install
npm start
```

## 🌐 Browser Modes

| Mode | Where it runs | Best for |
|---|---|---|
| **Desktop shell** (`desktop/`) | Local Electron + embedded Chromium | True in-app browser feel, full interaction |
| **Web Browser tab** | Frontend + hub + local agent | In-Hivedeck control with local PC execution |

## 🔌 MCP / Agent

- MCP server: `tools/hivedeck-mcp.py`
- Windows agent: `hub/agent/agent.py`
- Join/install flow: `installer/join.ps1`

## 📦 Tech Stack

**Frontend:** React 19, TypeScript, TanStack Start, TanStack Router, TanStack Query, Vite, Tailwind CSS v4, Radix UI, Lucide, Recharts

**Backend:** Python, FastAPI, Uvicorn, Pydantic, asyncio, WebSockets/SSE, JSON store

**Agent/MCP:** Python, WebSocket agent, MCP stdio JSON-RPC, Playwright (browser control), psutil

**Infra:** Ubuntu EC2, systemd, Tailscale/HTTPS proxy, Docker (where used)

## 🗂 Version History

See the full changelog: **[docs/VERSION_HISTORY.md](./docs/VERSION_HISTORY.md)**

Latest:
- **v0.4.0 (2026-12-08)** — in-app browser + local execution
- **v0.3.0 (2026-12-07)** — multi-tenant isolation foundation
- **v0.2.0 (2026-11)** — voice/swarm/agent builder improvements
- **v0.1.0 (2026-10)** — initial Hivedeck foundation

## 🔒 Security Notes

- Never commit secrets: `.env`, tokens, PEM keys, device tokens.
- Tenant-scoped isolation is applied in implemented paths; shared integrations (like T3/global lights/music) remain owner-only until fully partitioned.
- Treat browser/DOM content as untrusted input.

## 📚 Documentation

- [Features & Architecture](./docs/FEATURES.md)
- [Agentic Design Principles](./docs/AGENTIC_PRINCIPLES.md)
- [Version History](./docs/VERSION_HISTORY.md)

---

<div align="center">

Built for control, visibility, and fast local execution.

</div>
