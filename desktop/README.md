# Hivedeck Desktop App

The proper Hivedeck desktop application (not a companion/sidecar): the full
Hivedeck deck — auth, Brain, Swarm, Chat, and every other tab — as a native
single-window app loading the hosted deck, with a built-in browser pane
(toolbar: navigate / back / forward / inspect-element picker), tray, menus,
deep links, and a local bridge API for agents/tools on this PC.

Built on the original Electron split-view shell (`main.js`).
A Tauri port is a possible later hardening step (smaller binary,
capability-based permissions) once a Rust toolchain is available — the
bridge surface below is intentionally Tauri-command-shaped so the port is
mechanical.

## Run it (Windows, this repo)

```powershell
cd desktop
npm install
npm start
```

Optional env:

- `HIVEDECK_URL` — deck base URL (default `https://hivedeck.perch-kingsnake.ts.net:8443`)
- `HIVEDECK_OLLAMA_URL` — local Ollama base (default `http://127.0.0.1:11434`)

The toolbar **Ollama** chip probes the local Ollama daemon and reports how
many models are installed; hover for the model list and the context env var.
If it says “not running”, start Ollama (`run-ollama.ps1` in the repo root).
For agent use, Ollama must load models with a large context
(`OLLAMA_CONTEXT_LENGTH=32768` as a **User** environment variable, then
restart Ollama — see the root `run-ollama.ps1` / OpenCode config), otherwise
agent prompts overflow the 4096 default.

## Full app shell

The companion is a single-window desktop app around the deck:

- **Layout:** the deck fills the window; the native browser pane is
  on-demand — toolbar **Browser** button or `Ctrl+B`, and it auto-shows when
  an agent/deck call opens a page (`browserOpen`). Visibility and window
  bounds persist in `%APPDATA%\hivedeck-desktop\window-state.json`.
- **Tray:** closing the window hides to the tray (click tray icon to show/
  hide); real quit is tray/menu `Quit` (also stops the bridge).
- **Menu:** File (reload deck `Ctrl+R`, toggle browser `Ctrl+B`, quit),
  View (toggle browser, fullscreen `F11`), Help (about).
- **Deep links:** `hivedeck://<path>` focuses the app and loads that deck
  path; single-instance enforced (second launch focuses the first).
- **Packaging:** `npm run dist` builds the NSIS installer into `dist/`
  (via electron-builder; config in `package.json` → `build`), `npm run pack`
  builds an unpacked app in `dist/win-unpacked/`. Unsigned for now — code
  signing + auto-update are pre-release steps.

## Troubleshooting

- **`TypeError: Cannot read properties of undefined (reading 'handle')`
  (ipcMain) at startup:** `ELECTRON_RUN_AS_NODE=1` leaked into the launch
  environment (some agent/IDE shells set it), making the Electron binary act
  as plain Node. Clear it before launching:
  `Remove-Item Env:ELECTRON_RUN_AS_NODE` (PowerShell) or `unset
  ELECTRON_RUN_AS_NODE` (bash), then `npm start` again.
- **Deck pane shows connection refused:** the deck default URL is
  `https://hivedeck.perch-kingsnake.ts.net` (port 443). Override with
  `HIVEDECK_URL` if your deck is served elsewhere.
- **Electron failed to install correctly:** npm's install-script policy may
  block Electron's postinstall. Run it manually inside this folder only:
  `node node_modules/electron/install.js`, then `npm start`.

## Bridge API (allowlisted, no generic IPC)

Deck preload (`deck-preload.js`) exposes `window.hivedeckDesktop`:

| Method | IPC channel | Returns |
| --- | --- | --- |
| `info()` | `desktop:info` | app version, platform, deck URL, Ollama env hint |
| `browserOpen(url)` | `browser:open` | navigate the companion browser pane to a URL |
| `ollamaStatus()` | `desktop:ollamaStatus` | `{ running, models[], contextLengthEnv, base }` |

The toolbar preload additionally exposes the browser controls
(navigate/back/forward/reload/inspect/pick + state events).

Frontend helper: `frontend/src/lib/desktop.ts`
(`isDesktopCompanion()`, `desktopOllamaStatus()`, `desktopOpenBrowserUrl()`).
In a plain browser the bridge is `undefined` and the helpers are no-ops.

## Local bridge server (127.0.0.1 only)

On launch the companion also starts `bridge-server.js`: an HTTP API bound to
loopback only, authenticated by a per-launch token written to
`~/.hivedeck/desktop-bridge.json` (`{port, token}`). Local agents/tools on
this PC can then drive the companion browser pane:

| Route | Body / returns |
| --- | --- |
| `GET /health` | browser state + local Ollama status |
| `GET /browser/state` | `{active, url, title, canGoBack, canGoForward}` |
| `POST /browser/open` · `/browser/navigate` | `{url}` → navigate pane |
| `GET /browser/screenshot` | `{mime: "image/png", base64}` |
| `POST /browser/click` | `{selector}` or `{text}` or `{x, y}` |
| `POST /browser/type` | `{text, selector?, press_enter?}` |
| `POST /browser/inspect` | `{selector}` → `{url, title, html, text}` |

Auth header: `x-hivedeck-desktop-token: <token>` (or `Authorization: Bearer`).
Port: `HIVEDECK_DESKTOP_BRIDGE_PORT` (default 8799). No CORS headers are
sent — the deck web app uses IPC, not this HTTP API.

Example (PowerShell):

```powershell
$b = Get-Content ~/.hivedeck/desktop-bridge.json | ConvertFrom-Json
$h = @{ "x-hivedeck-desktop-token" = $b.token }
Invoke-RestMethod "http://127.0.0.1:$($b.port)/browser/open" -Method Post -Headers $h -ContentType application/json -Body '{"url":"https://www.youtube.com"}'
```

Tests (no Electron needed): `npm test` in `desktop/` runs the bridge-server
suite against fake handlers.

**Not yet:** EC2-hosted Swarm agents cannot reach this loopback API — that
needs the hub relay (companion makes an outbound authenticated connection to
the hub, which forwards bridge calls). Until then, the bridge serves
agents/tools running on the same PC (local T3 sessions, scripts).

## Security posture (prototype)

- `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true` on all
  windows/views; the deck gets only the allowlisted bridge above.
- Deck view navigation is pinned to the deck origin (plus Clerk auth hosts);
  off-origin links open in the browser pane instead of navigating the deck.
- Browser pane navigates to http(s) only.
- Still prototype-grade: no code signing, no auto-update, deck origin is
  configurable by env. Before shipping: pin origins, add signing + updates,
  and review the inspect/pick feature (it executes JS in the browser pane —
  keep it local-only).

## Next steps (not in this prototype)

1. **Agent-attached browser:** expose a local bridge endpoint (localhost
   HTTP/MCP) that agent sessions can call to drive the companion browser
   pane, relayed through the hub so EC2-hosted agents can reach the user's
   PC without exposing ports. This is what replaces T3 desktop's
   `[browser.not_attached]` dead end for web-spawned agents.
2. **Local process management:** start/stop Ollama and T3 agents from the
   companion with the correct env (context length, workspace), instead of
   users hand-running `run-*.ps1` scripts.
3. **Tray + autostart + notifications**, then the Tauri port.
