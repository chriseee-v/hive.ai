# Version History

A human-readable changelog for Hivedeck.

---

## v0.4.0 — 2026-12-08 (In-App Browser + Local Execution)

### Highlights
- **Cursor-style in-app browser (desktop shell)**: New Electron desktop app (`desktop/`) that opens Hivedeck alongside a real embedded Chromium browser pane. Includes URL controls, back/forward/reload, inspect mode, and picked-element details. No relay.
- **Browser tab (web, no relay)**: Replaced the old PC-relay browser with an in-app Browser tab that controls a browser session and shows a live interactive preview (click/scroll/type directly).
- **Local machine execution**: Browser actions are routed through the hub to the connected Windows hive agent, so browser execution happens on the local PC while orchestration/brain stays on EC2.
- **Interaction controls**: Click by coordinates, scroll/wheel, keyboard press/type, navigate, screenshot, DOM inspect/pick.

### Notes
- Web tab uses screenshot + input forwarding for broad compatibility.
- Desktop shell provides the most native “embedded browser” experience.

---

## v0.3.0 — 2026-12-04 to 2026-12-07 (Multi-Tenant Isolation Foundation)

### Highlights
- **Tenant context end-to-end**: Backend resolves authenticated user identity (`email`, `role`, `is_owner`, `tenant_id`) from gate headers; `/api/me` returns tenant context.
- **Access control split**: Sensitive endpoints separated into tenant-scoped vs owner-only until isolated.
- **Tenant-scoped tasks/agents**: Tasks and built agents carry tenant ownership; list/get/cancel/approval/event access is tenant-filtered.
- **Tenant-scoped machine visibility**: Machine lists filtered by owner email; local desktop control restricted to owner.
- **Tenant-namespaced state**: PS5 and alarm/device state namespaced per tenant.
- **MCP/join flow**: MCP supports `HIVEDECK_USER_TOKEN`; join script propagates tenant token for scoped installs.
- **Frontend UX**: Non-owner users see “Connect your own device/MCP” when no devices are present; shared T3 hidden for non-owners.
- **Hub gateway patch**: Tenant-aware device routing/filtering for hardware endpoints.

### Notes
- Per-tenant T3 provisioning (separate workspace/DB/container per tenant) remains infra work.
- Lights/music/global stores still require full tenant partitioning.

---

## v0.2.0 — 2026-11 (Voice, Swarm, Agent Builder, UI)

### Highlights
- **Voice control**: Mic button with browser speech recognition, error handling, and local-recording fallback to `/api/voice/transcribe` when browser speech service fails.
- **Agent Builder fixes**: Tool catalog/auth handling and clearer UI states.
- **Swarm view**: Shows real backend agents (including built agents) with start/stop/delete actions.
- **Dashboard/UI**: Tab wiring improvements, Test Tabs, navigation/command palette updates.

---

## v0.1.0 — 2026-10 (Foundation)

### Highlights
- Initial Hivedeck command deck: Swarm, Hardware, Containers, Logs, Machines, Work, Hours, Money, Devices, PlayStation, Inbox, Servers, Audit, Changes, Review, Blueprints, Music, Chat/T3, Lights.
- FastAPI backend + React/Vite/TanStack frontend.
- Hive agent/hub connectivity for Windows machine control.
- MCP server for AI clients.
- Public deck proxy/gate and EC2 deployment.

---

## Legend
- **Brain on EC2**: auth/routing/orchestration/tenant policy.
- **Execution local**: device/browser actions run on the user’s connected machine where appropriate.
