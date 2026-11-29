# Hivedeck

Hivedeck is an iPad-friendly command dashboard for agents, machines, host telemetry, Docker, work and personal systems. It retains a black-and-white dot-matrix identity with saved light/dark modes, Space Grotesk headings, JetBrains Mono metrics, clear borders and touch-sized controls.

**Important:** a working interface is not proof that a machine or service is connected. Hivedeck separates real backend records, explicitly labeled previews and prepared integration contracts. Mail service authorization, agent building, external T3 context and some host integrations still require the corresponding backend capability.

## Contents

- [Recent changes](#recent-changes)
- [Navigation and multi-view](#navigation-and-multi-view)
- [Every tab](#every-tab)
- [Agents, logs and pictures](#agents-logs-and-pictures)
- [Command Centre, history and memory](#command-centre-history-and-memory)
- [Backend integrations and readiness](#backend-integrations-and-readiness)
- [Architecture and persistence](#architecture-and-persistence)
- [Development and deployment](#development-and-deployment)
- [Verification and limitations](#verification-and-limitations)

## Recent changes

1. **Multi-view:** open several distinct dashboard sections at once. Choose side-by-side columns, stacked rows or a grid. Each pane scrolls independently and can be focused or closed. Opening an existing section focuses it rather than creating duplicates. Sections adapt their grids to the width of their own pane.
2. **Command Centre shortcut:** the message icon beside the top search opens Command Centre alongside the current section. It replaces the need to find Chat in the scrolling tab row.
3. **Open-view agent context:** local agent requests include the currently open section names, focus and layout. The backend validates that metadata and appends it to authenticated account/task context. An opt-in, exact-origin bridge is prepared for the external T3 iframe.
4. **Consistent controls:** recognizable icon-led commands replace text glyphs and tiny controls across Music, Machines, Containers, Logs, Work, Hours, Money, Devices, Servers, Audit, Changes, Review and Blueprints. Music transport and volume/seek controls match the Hardware controls. The monochrome palettes and compact corner radius apply in both modes.
5. **Mail-style Inbox:** a minimal mailbox selector, message list, search, reading pane, sender/date hierarchy and compact toolbar replace the former review-only layout. Existing local review records and decisions are preserved. Provider-neutral mail account, folder, action, reply/send and attachment-download contracts are prepared.
6. **Agent state animation:** working agents show animated activity bars, idle agents have a quiet breathing treatment, and stopped/killed agents power down. Blocked agents retain a recognizable waiting indicator. Reduced-motion preferences are respected.
7. **Demo agents:** Scout, Sentinel and Relay preview working, idle and stopped states. Their state selectors and sample logs never run tools, register agents or inflate live counts.
8. **Agent inspection:** tap an agent name/picture or View task logs to see its task state and timestamped output. The local backend now exposes owner-scoped task lists and event replay, with one-use-ticket WebSocket streaming.
9. **Agent pictures:** choose one of eight icons or upload a raster photo. Changes are saved on this device and appear on cards and in agent details; they do not change agent capabilities or permissions.
10. **Documentation:** integration contracts distinguish what is implemented in this repository from what an external host, service or T3 application must supply.

## Navigation and multi-view

- `/today` is the daily hub; `/` redirects there when no section is selected.
- Sections remain inside the deck at `/?tab=Swarm`, `/?tab=Hardware`, etc. Machines uses the internal tab key `Map`; Command Centre uses `Chat`.
- The top search matches section names and descriptions. Search results open/focus sections.
- The icon-led top bar scrolls horizontally. There is no global sidebar or Jump to button.
- The multi-view icon beside search enables/disables split-screen. While enabled, top tabs, search and Add view add or focus panes.
- Command Centre opens alongside an existing section; from Today it can open as the initial deck section.
- The pane header focuses a view; its close icon removes that pane. The final pane cannot be closed. Exiting multi-view retains the current section.
- Multi-view membership, focus and layout last for the current browser session. They are not durable chat memory. Narrow screens can scroll side-by-side panes or use stacked/grid layouts.
- Closing a pane stops its view subscription/polling; it does not cancel backend work.

## Every tab

### Today

A daily overview with the cycling HIVEDECK dot-matrix board, current time and telemetry indicators, notes, to-dos and quick links. Notes/to-dos/links are device-local. The control-centre overview reads connected-machine, Docker and per-machine audio data when the host provides it. It does not create machines from simulator counts.

### Swarm

Shows the real backend agent registry, installed/ready provider information, running-agent/task counts and Docker/T3 summaries. Build an agent opens a form for name, instructions, provider/model, target machine and tools. Agent cards expose task-log inspection and picture editing. The separate Preview agents strip is clearly marked DEMO and can be hidden. Its working/idle/killed selectors only change preview state.

Global dispatch/pause controls call the configured host API. Their availability and success depend on that API, not animations or preview cards. Agent building sends a versioned specification with `enabled:false`, `requires_approval:true` and `auto_start:false`; an accepted receipt is not proof that building has completed.

### Command Centre (`Chat`)

Accessible through the button beside search. The current section embeds the external T3 Code workspace and includes a local-action field for the Windows/local agent. Local requests carry the authenticated bearer token and a validated snapshot of open Hivedeck views. The open-view strip makes the scope visible.

T3 is a separate application; iframe loading alone does not mean T3 received workspace context. Until its receiver implements the documented handshake, the interface reports that T3 context is not connected. Agent monitoring and changes require actual authorized backend tools; an open-tab list is not live telemetry or an authorization grant.

### Machines (`Map`)

Displays existing connected-machine records with distinct machine, server and MCP icons, online/offline state and editable device-local icon preferences. Select a machine to inspect its Windows, Apps & Processes, Browser Tabs, Workspace or Live Screen subview. Depending on host capability, these expose window arrangement/focus/minimize/restore/close, process lists, browser CDP tabs, detected workspaces, screen streaming and paired virtual input. Remote control requires the host adapter, connectivity and its existing authorization/pairing flow. Presentation icons never imply a new machine or capability.

### Hardware

Reads host/system CPU, GPU, memory and disk measurements, available temperatures and device information. CPU/GPU/Both and recent-range selectors provide load-history comparisons. Windows audio exposes mute and volume; Windows media uses previous/play-pause/next/stop icons. Missing telemetry is shown explicitly. Historical chart support retains the project's existing simulation/history adapter; do not interpret disconnected values as verified host readings.

### Containers

Shows backend Docker container records, image/status/health, resource fields and restart information. View logs opens available container detail/log data. Restart uses a confirmation gate. Health/restart status and failed-restart alerts are part of the existing container-state contract. The host must supply the actual Docker log/restart lifecycle; the frontend cannot observe Docker by itself.

### Logs

Combines local task output/lifecycle information with available T3 run/subagent information and the host's persisted audit feed. Output/Events modes and agent filters help locate activity. Backend feed access and pairing requirements remain in force. Agent-specific live log inspection is also available directly from Swarm cards.

### Work

Manages host-stored projects and tasks with project/status/priority filters, search, notes, references, due dates, planned-today state and task editing. Project creation and work timers use the local backend. Work API token controls retain their existing host-specific implementation; never share those tokens in screenshots or logs.

### Hours

Tracks project time with start/pause/resume/stop/switch controls, current elapsed time, today/week totals, recent entries and per-project/day summaries. Existing timer behavior and host persistence are unchanged by the icon refresh.

### Money

Tracks recurring bills, due/paid state, payment-card labels/last four digits and spending summaries. CSV import reads bank-statement rows through the host adapter. No full payment-card credentials are collected by the card-label form. This is tracking, not a payment processor.

### Devices

Displays paired devices, heartbeats, alarms, snooze controls and notifications. Alarms and notification acknowledgements use the existing host API; browser presence does not guarantee background alarm delivery when a device is asleep or the app is closed.

### PlayStation

Shows console reachability, awake/rest state, Remote Play pairing, host configuration and available game-library/launch controls. Power, pairing, library and launch capabilities depend on the configured console/PSN/Remote Play bridge. Missing capabilities are explicit. Credentials belong to the host credential store, not the public frontend.

### Inbox

Provides a minimal mail-reading experience in two/three columns on larger screens and list-to-reader navigation on small screens. Search filters loaded messages. The local review source keeps existing email-copy creation, attachments, Approve and Needs changes with notes; this is not outbound email.

A connected mail adapter supplies account records and canonical messages. The prepared mail UI supports Inbox/Starred/Sent/Drafts/Archive/Trash folders, read/unread, starring, archive/trash actions, replies, compose/send receipts and authenticated attachment downloads. Gmail/Outlook authorization and other/IMAP setup are surfaced by Connect account. No mail service is connected by this frontend update. Draft-folder contents are supplied by the provider; the local compose form is not an autosaving provider-draft system.

### Servers

Maintains watched-host records, host/port/kind/group metadata, probe state/latency and refresh/remove controls through the local backend. Probe success is host-reported; a server icon does not imply monitoring is active.

### Audit

Shows device/session activity, sign-in/pairing requests, active/offline devices, time-per-page summaries and recent security events. Approval/deny, per-device logout, logout-everything and export controls retain the host's existing semantics. Privileges are not derived from browser icon preferences or storage.

### Changes

Displays host-reported changes to live systems with project filters, timestamps, result/verification state, backups and check links. It is an audit/feed reader; it does not infer a successful deployment from a chat response.

### Review

Lists backend tasks explicitly awaiting approval. Task reason, plan and proposed tool arguments are visible before Approve/Reject. An empty list means no visible pending review tasks, not that every action is automatically safe. Backend approval policy remains authoritative.

### Blueprints

Loads/saves validated workflow documents, templates, graphs, map/plan/table/card/trace views and node-status controls. It reads the host's blueprint API; graph presentation alone does not execute a workflow.

### Music

Controls the configured Snapcast/music adapter: current track, progress/seek, previous/play-pause/next/stop, link/song input, search, queue addition/reordering/removal/clear, master volume, speaker levels/on-off and optional output-device selection. Seek and volume changes are committed deliberately rather than flooding the host during dragging. Playback success must come from the actual music service.

### Lights

Provides host LED controls and a touch color wheel, brightness/value slider, selected six-digit hex output, copy and explicit Apply. Choosing a color edits a local draft; polling does not overwrite it. Only Apply submits the normalized RGB hex request, with the existing GRB option when selected. A disconnected LED adapter cannot produce physical light output.

## Agents, logs and pictures

### Log flow

1. The agent card opens an inspection dialog; authenticated `GET /api/tasks?agent_id=…` returns only caller-owned tasks.
2. The selected task shows its prompt, status, available plan and result.
3. `GET /api/tasks/:id/events?after=…` supplies buffered events.
4. An owner-checked POST obtains a one-use stream ticket.
5. The WebSocket receives a task snapshot, unseen buffered events and subsequent live output. Events have IDs, sequence numbers and UTC timestamps.
6. Follow/pause affects scrolling only. Reconnect obtains a fresh ticket and de-duplicates replay. Download exports currently displayed log rows as text.

Workers emit output through the existing `publish(Event(...))` broker. The latest 500 events per task are buffered in backend memory; they disappear on backend restart. These operational logs are not canonical chat history or account memory. External T3 runs need a compatible adapter to appear as local task streams. See [agent-log-stream-contract.md](docs/agent-log-stream-contract.md).

### Picture options

The built-in icon set covers bot, code, research, shield, terminal, network, tools and brain roles. PNG/JPEG/WebP uploads are validated, center-cropped and resized locally to 256px. External image URLs and SVG are not accepted. Preferences are keyed by agent ID in device-local browser storage; reset returns the default icon. Pictures are not yet account-synchronized and never mutate agent identity/capabilities.

## Command Centre, history and memory

The repository contains a per-chat transcript/account-memory architecture and migration documentation:

- Canonical transcript history is isolated per chat/thread.
- Durable memory belongs to the signed-in account and can be shared across that account's chats, never across accounts.
- The authenticated browser is the canonical transcript writer; local tasks validate caller identity and thread ownership before reading history/memory under user-scoped access.
- Shared local SQLite/Cognee memory is not used as account chat context.
- The existing app-owned chat implementation includes backend-provided conversation titles, compact overview state, send-box clearing, Stop and FIFO per-selected-chat queue helpers. Queues are in-memory, pause on failures/Stop, and do not replay ambiguous requests automatically.

**Current presentation boundary:** the active Command Centre embeds T3. T3's conversations/composer/queue are owned by that external application; they are not automatically wired to the repository's app-owned chat persistence modules. Do not assume T3 history is saved to Lovable Cloud or that legacy chat queue controls appear in the iframe without integration.

See [chat-memory-migration.md](docs/chat-memory-migration.md) and [chat-memory-live-status.md](docs/chat-memory-live-status.md) for ownership, schema and rollout details. No new chat/memory database migration is required for multi-view, icons or the mail frontend.

## Backend integrations and readiness

| Capability | Repository status | Still needed |
| --- | --- | --- |
| Monochrome modes, top navigation, multi-view | Implemented frontend | No external service |
| Demo animations/logs and local agent pictures | Implemented frontend | No real agent registration |
| Owned task list/event replay/ticketed streams | Implemented local Python endpoints | Deploy updated backend; real worker output |
| Open-view context in local agent requests | Implemented frontend and validation | Updated local backend and authorized monitoring tools |
| External T3 workspace context | Opt-in bridge prepared | Receiver in the separately hosted T3 application |
| Agent building | Versioned form/request contract | Host `/api/agents/build` implementation and build lifecycle |
| Mail accounts/messages/actions/sending | Provider-neutral frontend contract | Gmail/Outlook/IMAP adapter, OAuth/configuration, owner-scoped credentials |
| Host systems, Docker, remote desktop, console, audio, LED | Existing frontend adapters | Matching local endpoints, hardware/services and secure connectivity |
| Chat/account memory | Existing architecture/migration/modules | Correct active-chat integration and local deployment configuration |

Related contracts: [agent-build-contract.md](docs/agent-build-contract.md), [multi-view-agent-context.md](docs/multi-view-agent-context.md), [mail-provider-contract.md](docs/mail-provider-contract.md), [agent-log-stream-contract.md](docs/agent-log-stream-contract.md).

## Architecture and persistence

```text
Bun workspace
  frontend: TanStack Start v1 / React 19 / Vite / Tailwind v4
    DashboardFrame -> top search, modes, section bar
    WorkspaceProvider -> mounted, independently scrollable panes
    HiveProvider -> shared state + existing telemetry/simulation adapters
    AgentAvatarProvider -> device-local picture preferences
    browser -> local Command Centre HTTP / ticketed WebSockets
    browser -> external T3 iframe + opt-in context bridge
    authenticated persistence modules -> Lovable Cloud
  backend: standalone FastAPI / local workers / task broker
    identity + task ownership -> canonical account/thread context
    bounded operational event replay -> authenticated viewers
  scripts/stage-dist.ts -> stages frontend output at root dist/
```

Local browser preferences include theme, machine icons, agent pictures and Today content. Multi-view and queues are session/in-memory state. Host work/administrative data uses the existing backend adapters. Task/event broker state is in memory. Cloud transcript/account-memory persistence is owner-scoped. Mail provider tokens must remain encrypted/server-only; no browser preference grants authorization.

## Development and deployment

### Frontend

Install Bun and dependencies at the workspace root:

```bash
bun install
bun run dev
```

The root preview command uses port **8080**. Standalone frontend development defaults to **3001**, with `VITE_COMMAND_CENTRE_FRONTEND_PORT` and `VITE_COMMAND_CENTRE_FRONTEND_HOST` overrides.

Production `build` and `build:dev` delegate to the frontend and stage its complete output at root `dist/`, including server output/metadata. The hosting system runs these checks; do not replace root scripts with a different output layout. Saving a commit does not publish the hosted app.

### Local backend on Windows

Use the existing launch scripts (`start-command-centre.ps1`, `run-backend.ps1`, `run-frontend.ps1`, `run-ollama.ps1`, `run-cliproxyapi.ps1`) or create the backend virtual environment and install `backend/requirements.txt`. A direct development API start is:

```powershell
& .\backend\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001
```

The API defaults to **8001**. The browser's existing same-host local adapter uses `VITE_COMMAND_CENTRE_API_PORT` to select its port. T3 embedding uses the same host on **3776**. These ports must actually be reachable from the iPad/preview origin; a backend reachable only on the laptop's loopback is not reachable from the iPad.

For remote use, configure secure HTTPS/WSS transport and the exact frontend origin in `COMMAND_CENTRE_FRONTEND_ORIGINS`. In particular, the root 8080 development origin must be allowed explicitly when it is not covered by your host configuration. Hosted HTTPS pages cannot use mixed-content HTTP/WS backends. Do not expose the local agent API publicly without authentication and appropriate transport/origin restrictions.

Configure private provider keys and Cloud/backend access settings server-side, never in public frontend variables or source. The generated browser connection uses only publishable configuration. Optional Ollama, CLIProxyAPI, Windows-Use/Windows-MCP, Docker, Snapcast and console integrations need their corresponding runtimes and explicit configuration. See [windows-setup.md](docs/windows-setup.md) and [REMOTE_ACCESS.md](REMOTE_ACCESS.md).

### Tests

Run frontend tests from the workspace script or frontend folder so aliases/configuration resolve correctly:

```bash
bun run test -- --maxWorkers=2
```

Focused local-backend validation:

```bash
PYTHONPATH=backend python3 -m pytest backend/tests/test_persistence.py backend/tests/test_workspace.py backend/tests/test_task_logs.py backend/tests/test_agent_log_api.py -q
```

These cover account/thread isolation, workspace validation, event replay and task ownership. Older milestone API tests may still assume the former unauthenticated/demo-only contract; they are not a substitute for these authenticated checks.

## Verification and limitations

The frontend tests cover existing reducer/routing/chat contracts plus workspace state, mail contract validation, log de-duplication and image validation. Browser checks exercise iPad/mobile multi-view, theme changes, controlled authenticated local requests, an opt-in T3 receiver, local-review decisions, provider-neutral reply/send read-back, music controls, demo state changes and reduced motion.

Controlled responses verify UI/contracts, **not** a live Gmail account, external T3 deployment, physical LED, console, Docker daemon or real agent execution. A real local-agent path and real mail-provider send/read-back still require those services. New agent-log backend tests validate owner-scoped HTTP and WebSocket replay with authenticated fixtures; they do not certify production worker execution.

Known boundaries: multi-view state/queued messages are not reload-durable; operational log retention is in-memory; avatar pictures are device-local; T3 is external; mail and agent-build adapters are prepared but not newly provisioned. Missing capabilities are errors or explicit disconnected states, never silent demo success.
