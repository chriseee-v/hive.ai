# Hivedeck Deck — Tabs, Data, and What Happens in Each

The deck is served from **EC2** at `https://deck.hivedeck.online/`.

## Where the data comes from (important)

- **EC2 backend** (`hivedeck-backend.service`, `127.0.0.1:8001`): most `/api/*` routes — tasks, work, money, hours, devices, inbox, servers, audit, changes, review, blueprints, music, Docker status, swarm, agents, T3 status.
- **Windows agent** (device `hive-2`, via the hub gateway): hardware-only routes — windows/processes/browser/workspace/screen/input on machines, PS5, lights, Windows audio/media, hardware telemetry.
- **Simulated / demo data**: a few legacy views (Swarm cards, Hardware gauges, Containers list, Logs, Constellation) are seeded in `frontend/src/lib/hive.ts` and are **not** real machine data. They are clearly separated from the live tabs below.

All API calls use `VITE_COMMAND_CENTRE_API_PORT=443` (the deck origin) and go through the hub gateway at `/api`, which routes hardware paths to the Windows agent and everything else to the EC2 backend.

---

## Tabs

| Tab | Live data source | What data it shows | What you can do |
|---|---|---|---|
| **Today** (landing, not a tab) | Local browser state + seeds | Clock/day progress, notes, todos, quick links, and section cards. The **Constellation** card shows `{agents.length + 1}` nodes from the simulated seed (3 demo agents + 1 master) — **not** real machines. | Open sections, edit notes/todos/links, search. |
| **Swarm** | Simulated agents (`lib/hive.ts`) + real `/api/tasks`, `/api/agents`, `/api/t3/telemetry` | Agent cards (Forge/Scout/Ledger demo agents), statuses, task logs, live task list, delegated-agent counts. | Dispatch tasks, start/stop agents, cancel tasks, pause/resume swarm (`POST /api/swarm/pause|resume`). |
| **Hardware** | `/api/hardware/status` + `/api/windows/audio` (Windows agent) | CPU/GPU/RAM, load history, Windows audio device, volume, mute. | Set volume, mute/unmute, send media keys (`POST /api/windows/media`). Gauges partly seeded. |
| **Containers** | `/api/docker/status` (EC2 Docker) + seeded list | Container names, state, CPU/memory, ports, uptime, health, restart counts, logs. | Restart/stop/start containers via `POST /api/docker/action`. |
| **Logs** | Simulated (`lib/hive.ts`) | Live terminal-style log lines from the demo agents. | Read only (legacy demo view). |
| **Map** (Machines) | `/api/machines`, `/api/network/status`, `/api/t3/status`, `/api/t3/telemetry`; hardware per machine via `/api/machines/{id}/*` (Windows agent) | **Real machines**: `local` (this PC / Chris) and `hive-2` (CHRIS-WINDOWS-PC, hive agent). Machine nodes, online status, Tailscale presence, OpenCode/Codex/Claude provider availability, delegated agents. Selected machine shows open Windows, processes, browser tabs, workspace, live screen, layouts/spaces. | Click a machine to control it: focus/minimize/close windows, kill processes, close browser tabs, manage layouts/spaces, remote input, screen view, PS5 pairing. |
| **Work** | `/api/work/projects`, `/api/work/entries` (JSON store on EC2) | Projects, work entries, active timer, notes, durations. | Add projects/entries, start/stop timers (`POST /api/work/projects/{id}/timer`, `/api/work/entries/{id}/stop`). |
| **Hours** | `/api/hours` | Time entries, active timer, projects, today's minutes. | Clock in/out, manage time entries. |
| **Money** | `/api/payments`, `/api/spending` | Bills/payments, due dates, cards, monthly total, spending entries. | Mark payments, import/act on spending. |
| **Devices** | `/api/devices`, `POST /api/devices/action` | Paired devices, alarms, browser heartbeats (`device.beat`), device presence. | Save/delete alarms, trigger device actions. |
| **PlayStation** | `/api/ps5`, `/api/ps5/action`, `/api/ps5/library` (Windows agent) | PS5 state (on/off/remote-play), reachability, account pairing, game library. | Refresh status, launch/close games, go home, play selected/library game. |
| **Inbox** | `/api/review` | Review inbox items (email-like queue), counts, folder. | Read/act on inbox items. |
| **Servers** | `/api/servers`, `POST /api/servers/action` | Watched hosts, live/down counts, last check time. | Probe/refresh hosts, run server actions. |
| **Audit** | `/api/audit`, `/api/audit/sessions`, `/api/audit/export` (token often required) | Paired devices, sign-ins, visits, session records, exports. | View sessions, export audit data, track visits. |
| **Changes** | `/api/changes`, `/api/changes/archive.json` | Recent system changes, affected projects, older archive. | Browse change log. |
| **Review** | `/api/tasks` filtered `awaiting_approval`, `/api/agents`, `POST /api/tasks/{id}/approval` | Tasks awaiting approval and available agents. | Approve/reject tasks (polls every 1.5 s). |
| **Blueprints** | `/api/blueprints`, `/api/blueprint-templates`, `POST /api/blueprints/status` | Plans/blueprints, templates, graph documents, status dots. | Create/update blueprints, set status, open templates. |
| **Music** | `/api/music`, `/api/music/search`, `/api/music/devices`, `POST /api/music` (EC2 Docker snapcast) | Now playing, queue, duration/position, master volume, speakers (connected/level/on), search results, stream port. | Search/add URL, play/pause/stop/next/prev, reorder queue, set master and per-speaker volume, toggle speakers. |
| **Chat** | Embedded T3 Code iframe `https://hivedeck.perch-kingsnake.ts.net:3776/`; `/api/t3/status`, `/api/t3/telemetry` | T3 Code UI, provider availability, thread/run/subagent telemetry. | Chat with T3 Code, run tasks, use the **hivedeck MCP tools** (`hivedeck_shell`, `hivedeck_music_play`, etc.) to control machines and services. |
| **Lights** | `/api/lights` (Windows agent) | Light availability, connected device, color, brightness, on/off, reactive mode. | Connect, turn on/off, presets (Red/Green/Blue/White/Warm/Purple/Cyan/Off), custom color, brightness, GRB/reactive mode. |
| **Repos** | `/api/github` (EC2) | GitHub repository analysis, issues and code search. | Browse repositories, inspect issues and code. |
| **Connect** | `/api/share`, `/api/invite`, device pairing (EC2 + hub) | Share QR codes, nearby WiFi devices, invitations and pairing links. | Share access, scan devices, invite users. |
| **Automations** | n8n on the sibling subdomain `https://n8n.hivedeck.online/`, reached through the gate bridge `/n8n/bridge` | Embedded n8n workflow editor. | Create, edit and run n8n workflows that call back into the deck. |
| **Compute** | `/api/compute/*`, `/api/compute/providers` (EC2) | External compute hosts: Kaggle, Colab and backup machines. | Start/stop compute sessions, check provider status, run jobs on backup hosts. |

---

## Data types at a glance

- **Machine/device data**: `id`, `name`, `host`, `os`, `online`, `kind` (`this_pc` / `hive_agent`), `capabilities`, `last_seen_at`.
- **Task/agent data**: `id`, `status`, `prompt`, `agent`, `plan`, `history`, `approval` state; agent `id`, `name`, `kind`, `state`.
- **Music data**: track `id/url/title/duration`, queue array, `status`, `pos`, `master` volume, speaker `id/name/connected/level/on`.
- **Windows control data**: `handle`, `title`, `class_name`, `pid`, `process`, bounds; browser tab `id/title/url`; process `pid/name/cpu_percent/memory_mb`.
- **PS5 data**: `state`, `reachable`, `account_paired`, `host`, library entries.
- **Audit/change data**: sessions, sign-ins, visits, `detail` JSON, timestamps.
- **Work/money/hours data**: projects, entries, timers, payments, cards, spending rows — all JSON stores under the backend admin data directory.
- **Simulated data**: agent scripts/log lines, demo containers, hardware gauges — seeded locally in the browser, not from a real host.

## Related files

- Tabs: [frontend/src/components/deck/hive-provider.tsx](C:\projects\hivedeck.ai\frontend\src\components\deck\hive-provider.tsx)
- Tab routing: [frontend/src/routes/index.tsx](C:\projects\hivedeck.ai\frontend\src\routes\index.tsx)
- API catalog: [backend/app/service_catalog.py](C:\projects\hivedeck.ai\backend\app\service_catalog.py)
- Machine control: [frontend/src/components/deck/machines-map.tsx](C:\projects\hivedeck.ai\frontend\src\components\deck\machines-map.tsx)
- Seed/demo data: [frontend/src/lib/hive.ts](C:\projects\hivedeck.ai\frontend\src\lib\hive.ts)
