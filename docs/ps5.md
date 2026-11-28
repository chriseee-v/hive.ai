# PlayStation 5

The PlayStation tab controls the console over the local network. Status, wake and rest mode use the same Remote Play protocol as Sony's own client; nothing here calls a cloud service after pairing, and nothing is exposed outside the LAN.

| Capability | State |
| --- | --- |
| Reachability, name, firmware, power state | works, no pairing needed |
| Wake from rest mode | works once paired |
| Rest mode | works once paired (4-digit passcode supported) |
| Chat + MCP tools for the above | works |
| Launching a game or app | works via the local chiaki-ng sidecar (see [Launching](#launching)) |

## Install

The console client is optional and lives beside the backend:

```powershell
.\install-ps5.ps1
```

The script installs `ps5-remoteplay==0.1.8` from `backend/requirements-ps5.txt` into `backend/.venv`. The package declares Python `>=3.12` while this backend runs 3.11; the 0.1.8 release only uses 3.11-era language features, so the installer passes `--ignore-requires-python`. If that ever breaks, the feature reports itself unavailable instead of taking the backend down — `backend/app/ps5.py` imports the library lazily and returns an install hint.

`ps5-remoteplay` is AGPL-3.0. Treat that as fine for a private, self-hosted command centre, and re-read the licence before shipping this code to someone else.

Restart the backend after installing (`.\run-backend.ps1`).

## Console settings

On the PS5:

1. **Settings → System → Remote Play → Enable Remote Play.**
2. **Settings → System → Power Saving → Features Available in Rest Mode → Stay Connected to the Internet** and **Enable Turning On PS5 from Network.**

Both machines must share a LAN segment. A VPN client with a kill switch or full tunnel will break both the discovery broadcast and the TCP session; split-tunnel this host or disconnect while pairing.

## Pairing

Pairing is one-time and proves this PC to the console. It needs the console **awake**.

1. On the PS5: **Settings → System → Remote Play**. Turn on **Enable Remote Play** for the signed-in user; the **Pair Device** row (older firmware calls it **Link Device**) only appears once that is on. Select it and leave the 8-digit code on screen.
2. In your browser, sign in at **playstation.com** with that same account, then open **https://ca.account.sony.com/api/v1/ssocookie** and copy the 64-character `npsso` value.
3. In the PlayStation tab press **Pair this PC**, paste the `npsso` value, type the 8-digit code, and press **Pair device**.

The console validates the account id at registration: a placeholder gets `403 Invalid PSN ID (80108b02)`. The `npsso` value is saved in the local gitignored `.run/admin/ps5.json` so it can be reused for later pairing; leave the field blank to reuse it. `COMMAND_CENTRE_PS5_NPSSO` overrides the saved token, and **Forget saved token** clears it. Treat the token like a password — anyone holding it can read your account.

The rest is stored in `.run/admin/ps5.json` (console address, host id, name, Remote Play registration and account id). Only this host reads it; the dashboard sees names, power states and a `credentials` count. Delete the credentials with **Forget pairing** or by removing the file; re-pairing reuses the saved account id even without the token.

Pairing binds local UDP 9295 for the registration announcement, so close Sony's official Remote Play client while pairing. A console that is not showing its pairing code ignores the announcement and the tab says so.

### Fallback: link with a PlayStation Network sign-in

If the console refuses the code-only link, the pairing panel has a sign-in route (`pair.start` → `pair.finish`) that exchanges a PSN browser redirect for the account id before registering. That sign-in code is single-use and expires within about a minute, so paste the redirect URL immediately; the tab keeps the flow behind a disclosure because it is rarely needed.

## API

All routes are served by the backend on port 8001. They are LAN-only by design and expect no bearer token, matching the other admin surfaces; do not publish them to the internet.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/ps5` | Status, pairing state, capabilities |
| `GET` | `/api/ps5/library?refresh=` | PSN game library (needs a saved token) |
| `POST` | `/api/ps5/action` | `{op}` actions below |

Actions for `POST /api/ps5/action`:

| `op` | Body | Result |
| --- | --- | --- |
| `refresh` | `{force?: true}` | fresh status |
| `wake` | — | sends WAKEUP, waits for awake, returns status |
| `standby` | `{passcode?: "1234"}` | rest mode, then status |
| `config` | `{host?: "10.10.141.240"}` | pins the console address (blank = discovery) |
| `pair.start` | — | `{url, steps, host}` for the pairing panel |
| `pair.pin` | `{pin: "12345678", npsso?: "…", account_id?}` | code + PSN account-id registration; saves credentials |
| `pair.finish` | `{redirect, pin}` | fallback: PSN redirect + code registration |
| `pair.clear` | — | forgets the console pairing (keeps the saved token) |
| `pair.forget-token` | — | clears the saved PSN token |
| `psn.save` | `{npsso}` | validates and stores the token without re-pairing |
| `launch` | `{title}` | only with a configured bridge, else HTTP 501 |
| `go_home` | — | PS + hold PS to Home |
| `close_selected` | — | OPTIONS → DOWN → X on highlighted tile |
| `close_game` | — | from a game: Home, then OPTIONS → Close Game; no screenshot |
| `play_selected` | — | X on the currently highlighted tile, + screenshot |

Example:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/ps5
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8001/api/ps5/action -ContentType application/json -Body '{"op":"wake"}'
```

Status fields worth knowing: `available` (client installed), `reachable` (console answered), `state` (`awake` | `standby` | `unreachable` | `unknown`), `account_paired`, `hint` (the next thing a human should do), and `launch` (`supported`, `bridge`, `reason`).

Errors are ordinary FastAPI detail responses: `400` bad input, `409` not paired / console asleep / passcode needed, `501` launch unsupported, `502` protocol failure, `503` console or client unavailable.

## Chat and MCP tools

The chat catalog registers three tools, so "turn on my PS5" and "put the PS5 in rest mode" work without opening the tab:

- `ps5_status` — read-only power and pairing state.
- `ps5_wake` — wakes and waits for `awake`.
- `ps5_standby` — rest mode; the description warns that this ends someone's session.

For external agents, the stdio MCP server exposes the same three plus capabilities:

```powershell
py -3 .\tools\ps5-mcp.py
# or: claude mcp add ps5 -- py -3 "C:\projects\hivedeck.ai\tools\ps5-mcp.py"
```

It talks to `http://127.0.0.1:8001` unless `COMMAND_CENTRE_API` is set, and sends `COMMAND_CENTRE_REMOTE_ACCESS_TOKEN` as a bearer token when present.

### AI/MCP bridge — start only when an agent is connected

There are two different bridges; do not confuse them:

| Bridge | Started by | Rule |
| --- | --- | --- |
| Launch bridge (`ps5-launch-bridge.py`, port 8766) + chiaki sidecar (8765) | `.\start-ps5-games.ps1` | Deterministic dashboard automation (open/close games, web remote). Start only while you are using those features. |
| AI/MCP bridge (`tools\ps5-mcp.py` for this project, or `tools\ps5-agent-remote\mcp_server.py` for full screen/controller tools) | the AI client, via its MCP config | **Start only when an AI agent is actually attached.** Do not leave it running unattended. |

The dashboard's own flow uses **no AI**: power/wake/rest and library launching are fixed controller sequences plus SIFT cover matching. The vendored sidecar is a video/controller bridge, not an agent; it only becomes an AI bridge when an MCP client connects to `mcp_server.py` and calls its tools. Connecting an agent gives it destructive console input (buttons, purchases are possible), so it must be an explicit, supervised decision. `tools\ps5-agent-remote\tools\connect_agents.py` prints the MCP config for an agent app; run it only at the moment you set that up.

## Launching

Sony publishes no local API for starting a title. The power protocol (`/sie/ps5/rp/sess/*` on TCP 9295 plus DDP on UDP 9302) only logs in, reports state, wakes and sleeps the console. Starting a game needs the streaming half of Remote Play: H.264/HDR video, audio, and controller input over the Takion transport with FEC — the stack chiaki-ng implements in C, and what projects such as `ps5-agent-remote` wrap in a native library.

Games are opened through a chiaki-ng sidecar, because Sony publishes no local "start title" command. The power protocol only logs in, reports state, wakes and sleeps the console; starting a game needs the video and controller channel.

Run `.\start-ps5-games.ps1` once. It starts:

- `tools\ps5-agent-remote` on `http://127.0.0.1:8765` — a browser remote with an on-screen controller, screenshots and MCP tools. **Open PS5 web remote** in the tab opens it; pick games visually there.
- `tools\ps5-launch-bridge.py` on `http://127.0.0.1:8766` — implements `POST /launch {"title","host"}`. It opens a Remote Play session, goes Home, opens the console's Search, types the name, selects the first result, and returns a screenshot so the tab can show what happened.

The link keys were migrated from `.run/admin/ps5.json` into `C:\Users\<you>\.ps5-remote\consoles.json`, so the sidecar uses the same pairing without a second PIN. The native DLL is the SHA-256-verified `ps5bridge.dll` from the upstream v0.1.0 release; its source is `tools\ps5-agent-remote\native` (AGPL-3.0). Dependencies (`mcp`, `av`) are installed in the backend venv.

The tab also has a **Your PSN library** grid. It uses the saved NPSSO token through `psnawp` to list owned and played titles with cover art, caches the list for 30 minutes in the local store, and offers a filter box. `psnawp`'s entitlement iterator stalls after its first page on this account, so the backend pages the authenticated endpoint directly. Clicking a cover calls `POST /api/ps5/action {op:"play_library_game", title, image}`; the bridge goes Home, locates the cover on the Home game row with SIFT feature matching, then **uses short analog-stick bursts** (300 ms via `/api/play`) to scroll to it. The highlighted tile's label is read with local OCR, so a changed game order does not matter; `PS5_HOME_FOCUS_X`/`PS5_TILE_WIDTH` remain as a D-pad fallback if OCR fails. Once the label matches, it presses X.

The tab also has **Press X on selected game**: pick a tile in the web remote (or with the controller), then press it — the bridge sends the single CROSS press. **Close current game** handles the exit for you from inside a game: PS → hold PS to get Home, then OPTIONS → Close Game. It returns only the steps taken, no preview image.

Name-based launching is best-effort: Sony allows one Remote Play session, so a session left open by the official app, chiaki-ng or a recent disconnect can make it fail with "already in use". The bridge retries, and the returned screenshot lets you finish manually in the web remote. If the console's search layout differs, set `PS5_LAUNCH_SEARCH_RIGHTS` to the number of RIGHT presses needed to reach the magnifying-glass icon.

### Automation test case: open and close an installed game

Input is **B** — the PC sends controller buttons through the chiaki-ng sidecar's Remote Play stream (a virtual controller). There is no physical controller and no camera/vision input; verification is the returned JPEG screenshot plus DDP state.

| # | Action | Wait | Expected screen | Pass condition |
| --- | --- | --- | --- | --- |
| 1 | Ensure Remote Play session | — | console Home or current app | `/api/state.connected` is true |
| 2 | Select the game tile (web remote or controller) | 1 s | tile has a white border | screenshot shows the intended tile highlighted |
| 3 | `X` (`CROSS`) | 6 s | splash screen or game UI | screenshot is not the Home screen |
| 4 | Capture screenshot | — | game running | image returned to the tab |
| 5 | `PS`, then hold `PS` (800 ms) | 1 s + 2 s | Home screen | console is on Home |
| 6 | `OPTIONS` | 1 s | game context menu | Close Game is the first row |
| 7 | `X` | 3 s | Home screen | game no longer on the switcher |

On current firmware **Close Game is the first row of the context menu**, so `PS5_CLOSE_MENU_DOWNS` defaults to 0; set it higher only if your console's menu differs. The close action runs steps 5–7 in one press and intentionally returns no screenshot. DDP often reports no app even while a game runs, so it does not claim success from that field alone.

The tab buttons map to this test case: **Press X on selected game** runs steps 3–4, **Close current game** runs steps 5–7, and **Open PS5 web remote** is where you select a tile (step 2) and verify visually.

The backend calls `POST {bridge}/launch` and passes the JSON answer back; `COMMAND_CENTRE_PS5_BRIDGE_URL` is preset to `http://127.0.0.1:8766` in `.env`.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `COMMAND_CENTRE_PS5_HOST` | blank | console IP or hostname; blank uses discovery and remembers the last console |
| `COMMAND_CENTRE_PS5_CREDENTIALS` | `.run/admin/ps5.json` | pairing store |
| `COMMAND_CENTRE_PS5_WAKE_TIMEOUT` | `60` | seconds to wait for the console to report awake |
| `COMMAND_CENTRE_PS5_NPSSO` | blank | reusable PSN token; overrides the saved one |
| `COMMAND_CENTRE_PS5_BRIDGE_URL` | `http://127.0.0.1:8766` | game-launch bridge |

## Troubleshooting

- **`state: unreachable`** — console unplugged, on another VLAN, or a VPN is tunnelling the LAN. Try pinning the address with `config`, then check `ping <ip>` from this host.
- **`409` "not paired"** — the store has no credentials for this host id. Pair again while the console is awake.
- **`409` "console passcode"** — send `passcode` with the `standby` action, or clear the console's user passcode.
- **Wake does nothing** — the PS5 only answers WAKEUP from a registered client. Pair first, and confirm "Stay Connected to the Internet" is on.
- **`403 Invalid PSN ID (80108b02)`** — the console rejects the account id. Get the `npsso` from a browser signed in to the **same PSN account** that is on the console; a token from another account resolves to a different id.
- **"That sign-in code was already used or has expired"** — PlayStation Network auth codes are single-use and last about a minute. Reopen the sign-in link, sign in again, and paste the new redirect URL immediately; retyping it by hand usually costs too much time.
- **No "Pair Device" row on the console** — Remote Play is still off or enabled for a different user. Turn on **Enable Remote Play** on the screen where the row is missing, back out, and re-enter Settings → System → Remote Play. The row is per-user and needs the console signed in to PlayStation Network. A 6-digit number from the add-user / "Link with PS App" screen is not a Remote Play code; Remote Play pairing is always 8 digits.
- **Pairing times out** — the PIN expires and the console must be on the Pair Device screen while you paste. Port 9295 must be free locally.
