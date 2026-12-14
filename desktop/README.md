# Hivedeck Desktop Companion (prototype)

A desktop shell around the existing Hivedeck web deck: the deck on the left,
a real in-app browser pane on the right (toolbar: navigate / back / forward /
inspect-element picker), plus a small native bridge the deck can use when it
runs inside the shell.

This evolved from the original Electron split-view shell (`main.js`).
A Tauri port is the planned hardening step (smaller binary, capability-based
permissions) once a Rust toolchain is available — the bridge surface below is
intentionally Tauri-command-shaped so the port is mechanical.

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
