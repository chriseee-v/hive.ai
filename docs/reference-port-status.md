# Reference port status

Source of truth: [srsubin/admin-dashboard-share](https://github.com/srsubin/admin-dashboard-share) at
`f4d68c4` ("Owner Admin board: share copy"). The local `reference/admin-dashboard-share` checkout was
one commit behind and is now synced to that commit.

The rule for this port: **existing Command Centre behaviour is unchanged**; missing reference surfaces
are added alongside it. That is why the reference "Review" page became a new **Inbox** tab instead of
replacing the existing task-approval **Review** tab.

## Added

| Reference page | Command Centre tab | Backend | Store |
| --- | --- | --- | --- |
| My work — tasks | **Work** (above the existing projects/timer UI) | `GET /api/work/tasks`, `POST /api/work/tasks/action`, token-scoped `/api/v1/*` | `work_tasks` table in the existing SQLite work DB; token at `.run/admin/work-api-token` |
| Audit | **Audit** | `GET /api/audit/sessions`, `GET /api/audit/export`, `POST /api/audit/visits`, `GET /api/visits/top`, `POST /api/audit/logout`, `POST /api/audit/logout-all`, `GET /api/pair`, `POST /api/pair/decide` | `sessions.json`, `audit.jsonl`, `actions.jsonl` |
| Live changes | **Changes** | `POST /changes/rows`, `GET /api/changes`, `GET /api/changes/archive.json` | `.run/admin/changes/changes.jsonl` + `changes-archive.jsonl` |
| My work (hours half) | **Hours** | `GET /api/hours`, `POST /api/hours/action` | `.run/admin/hours.json` |
| Payments | **Money** | `GET /api/payments`, `POST /api/payments/action` | `payments.json`, `cards.json` |
| Spending (bank export) | **Money** | `GET /api/spending`, `POST /api/spending/import`, `POST /api/spending/action` | `spending.json` |
| Devices + Alarms + notifications | **Devices** | `GET /api/devices`, `POST /api/devices/action` | `alarms.json`, `devices.json`, `notifications.json`, `rings.json` |
| Review (email inbox) | **Inbox** | `GET /api/review`, `POST /api/review/items`, `POST /api/review/action`, `GET /api/review/{id}/files/{name}` | `review.json` + `review/<id>/` files |
| Servers | **Servers** | `GET /api/servers`, `POST /api/servers/action` | `servers.json` |
| Blueprint templates + canvas | **Blueprints** | `GET /api/blueprint-templates`, `GET /api/blueprint-templates/{name}`, `POST /api/blueprints/status` | `backend/app/blueprint_templates/*.json` (read-only) + blueprint JSON store |
| Blueprint MCP | any MCP chat (stdio) | `blueprint_template`, `blueprint_post`, `blueprint_status`, `blueprint_list`, `blueprint_get`, `blueprint_rules` | calls the same routes |
| Command Centre window wall | **Map** (machine panel, Windows view) | `GET /api/machines/local/windows/{handle}/thumb`, `POST .../windows/{handle}/layout`, `GET/POST /api/machines/local/window-layouts`, `GET/POST /api/machines/local/window-spaces` | `.run/admin/window-layouts.json`, `window-spaces.json` |
| Command palette | every tab (⌘/Ctrl-K) | deck header, no backend | — |
| Music (synced) | **Music** | `GET /api/music`, `POST /api/music` | `deploy/music/` container: snapserver + `player.py` (yt-dlp + ffmpeg) |

Shared plumbing: `backend/app/store.py` (atomic JSON writes under `.run/admin`, override with
`COMMAND_CENTRE_ADMIN_DIR`).

Behaviour notes:

- **Work tasks** add status (`todo`/`doing`/`waiting`/`done`), priority, due date, the Today list,
  waiting-on, reference, link and stamped notes to the existing projects and timers. The page uses
  `POST /api/work/tasks/action`; chats and `tools/work` use `Authorization: Bearer` against
  `/api/v1/tasks` (add/dedupe, patch, done, note). The token is created at startup and shown on the
  Work tab; `COMMAND_CENTRE_WORK_API_TOKEN` overrides it, `COMMAND_CENTRE_WORK_TOKEN_FILE` moves it.
- **Audit** keeps one hashed pass record per paired browser (`sessions.json`) with address, browser,
  first/last seen and live views, and writes `audit.jsonl` (sign-ins, wrong keys, new addresses,
  log-outs, pairing decisions) and `actions.jsonl` (small safe request summaries plus page visits,
  90 days / 8 MB cap). Sign-in approvals reuse the existing `remote_pairing` codes. Export downloads
  both trails as one JSON file; page time is computed from the visit trail (30 min cap per hop).
- **Changes** accepts small rows at `POST /changes/rows` (same review token as the reference, or the
  work token, or this host), keyed by `(project, id)` so a repeat replaces the row. The page shows the
  last five India-time days newest first; older rows move to the archive and download as JSON.
- **Hours** keeps one timer at a time with exact pause/resume (time is stored as segments), plus
  switch, edit minutes and delete. Totals for today, this week, per project and per day.
- **Money** refuses card numbers (12-19 digit runs); only a label and last four digits are stored.
  Marking a bill paid advances its due date by the cadence and keeps a 24-entry history.
  CSV import is de-duplicated on date + amount + merchant, and categorises common merchants.
- **Devices** fires due alarms when the page polls, writes a ring + notification, and lists device
  heartbeats (this browser checks in every 30 s). No push credentials are stored.
- **Inbox** accepts an email copy with up to 6 attachments (8 MB each, base64 JSON), keeps
  Inbox/Approved folders, and records Approve / Needs-changes with a note. `POST /api/review/items`
  is the ingestion point a chat or agent uses.
- **Servers** is a registry plus a parallel TCP connect (1.2 s timeout, default port 22), refreshed
  every 15 s. There is no ssh command execution.
- **Blueprints** keeps the original single-level graph and adds Blueprint v2 (format 2, `kind`
  zone/box/part, numbered `flows`, `phases`, `views`, `traces`). The reference starter templates are
  shipped read-only under `backend/app/blueprint_templates/` and appear in a picker; the linter
  auto-detects v2 and returns every problem at once. The canvas shows map / plan / table / cards /
  trace views with a node panel whose status dots call `POST /api/blueprints/status`. `tools/blueprint-mcp.py`
  is a stdlib stdio MCP server over the same routes.
- **Window wall** lists real Win32 top-level windows (skipping tool windows and the menu bar),
  streams JPEG thumbnails cropped from the desktop capture (409 when minimized), and keeps the
  existing focus / minimize / restore / close / UI-Automation actions. Saved layouts are
  rule-based placements by app/process/title into named slots (`left`, `right`, `full`, ...);
  Spaces save the exact rectangles of every open window and restore them by handle, then by
  process + title. Windows has no desktop-switch API, so a Space is an honest snapshot rather
  than a virtual desktop.
- **Command palette** opens with ⌘/Ctrl-K and lists every deck tab plus dispatch / stop-all actions;
  it is mounted in the deck header and does not change any existing control.
- **Music** is the reference's own Snapcast stack (`deploy/music/player.py`, `Dockerfile`,
  `snapserver.conf` copied from `deploy/portal/music/`), because snapserver does not build for
  Windows. `start-music.ps1` builds and starts the `chill-music` container, creates
  `deploy/music/data/token`, publishes the browser player (1780) and audio stream (1704), and can
  install the Windows snapclient (`-InstallClient`, host id `this-pc`). The Music tab now has a
  **Play this PC's sound on** selector backed by `GET/POST /api/music/*device*`; it lists real
  PCM devices from `snapclient.exe --list`, saves the choice in `deploy/music/data/device`, and
  restarts the client on it. `music-client-watchdog.ps1` (Task Scheduler, every minute) keeps the
  client joined and honours that saved choice. Buttons update optimistically; the player warms the
  next song's stream link right after the current one starts. Search (`GET /api/music/search`)
  uses a fast flat YouTube search with cached results; clicking a result pre-resolves its stream in
  the background so Play uses the cached source. Note that sound still starts ~1 s after a click
  (ffmpeg connecting to YouTube plus a 120 ms snapcast buffer). The backend only proxies the
  token-protected player API on `127.0.0.1:1791`. Film mode is not ported (Mac helper).

## Agent awareness (scoped to the deck's T3 only)

The T3 server embedded in the deck runs with `--base-dir .run/t3-code-command-centre`.
Only that workspace gets [AGENTS.md](../.run/t3-code-command-centre/AGENTS.md) and the
stdlib helper [hivedeck.py](../.run/t3-code-command-centre/tools/hivedeck.py) (`now-playing`,
`processes`, `services`, `music-search`, …). They point at the local APIs instead of
guessing PowerShell/SMTC (where shell quoting strips `$variables`). The desktop T3
installation and other machines are untouched. The deck's "Windows action" box also gains
`hivedeck_services`, `now_playing` and `hivedeck_query` tools in the orchestrator catalog.

## Isolated store for the deck's T3

`deploy/t3-sync/` (Postgres + sync/restore containers, all free) keeps a Docker-owned copy of
the Hivedeck T3's threads, messages, context checkpoints and pairing links. The live SQLite stays
on the host as T3's working file and is mounted **read-only** into the sync container; Postgres
holds the durable copy, and `restore` exports to a new SQLite file without touching the live DB.
Start with `docker compose -f deploy/t3-sync/docker-compose.yml up -d --build`.

## Docker-based T3 for Hivedeck (isolated chat/context)

The deck's **Chat** tab points at `127.0.0.1:3773`, now served by the container in
[deploy/hivedeck](C:/projects/hivedeck.ai/deploy/hivedeck) (`ghcr.io/hambn/t3code`). All T3
threads, messages, context checkpoints and provider sessions live in the named volume
`t3_home` — **not** in the Windows user profile. `t3_integration.pairing_url()` mints a fresh
pairing URL from that container. The Docker socket is mounted so the container's agents can
run commands on the machine where Hivedeck runs via short-lived helper containers (root
access in the container is required because Docker Desktop owns the socket as root:root).

Isolation test: `docker compose -f deploy/hivedeck/docker-compose.yml down -v && ... up -d`
deletes `t3_home`; the container then reports 0 threads / 0 messages / 0 checkpoints, while
the old host file under `.run\t3-code-command-centre` is untouched and unused. The previous
`deploy/t3-sync` stack is now only a historical backup of that old host store.

## Still missing from the reference

Grouped by why it is not in this batch.

1. **Needs an external service or macOS** — Aide (proxies a personal-assistant API), usage
   dashboard/Claude pool seat limits (`/api/usage/*`), Mac temperatures/fans/SMC, brightness/Night
   Shift, VNC interactive viewer, mobile-data meter, phishing-case collectors, Watch (phone camera),
   Car mode, and Music's Film mode (any app's sound via the Mac mini helper).
2. **Larger surfaces, next in the queue** — theme toggle.
3. **Deliberately out of scope on Windows** — multi-machine collectors over ssh, launchd jobs,
   Cork/Bootstrap styling (this UI keeps the deck look).
