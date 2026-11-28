# PS5 — step-by-step

Backend: `GET /api/ps5`, `POST /api/ps5/action`, `GET /api/ps5/library`.
MCP tools: `ps5_status`, `ps5_action`, `ps5_library`.

## Check the console
1. Call `ps5_status`.
2. Report `state` (awake / rest / unreachable), `name`, `host`, `account_paired`,
   and `launch.supported`.
3. If `available` is false, report the `hint` — do not claim the console is off.

Currently: **awake**, reachable, paired as **Chris** at `10.10.141.240`.

## Power actions
- `ps5_action` with `{"op":"wake"}` — wake from Rest Mode.
- `ps5_action` with `{"op":"standby"}` — put into Rest Mode (ends any session;
  pass `passcode` only if the console asks).
- `{"op":"refresh"}` — re-probe.

## Launching a game ("open A Way Out on my PS5")
The bridge at `http://127.0.0.1:8766` is up; the PS5 is paired and awake.

- `{"op":"launch","title":"A Way Out"}` **fails**: the PS5 on-screen keyboard did
  not open, so a name cannot be typed. Do not keep retrying it.
- Working path — find the tile by cover art:
  1. `ps5_library` → get the game's `name` and `image` URL.
  2. `ps5_action` with
     `{"op":"play_library_game","title":"<name>","image":"<image>"}`.
     This uses OCR on the console Home screen, highlights the tile and presses X.
     Verified with **A Way Out**.
- Alternative: `{"op":"play_selected"}` starts whatever is highlighted on Home.
- `close_game`, `go_home`, `close_selected` are also supported.

After launching, report the `steps` from the bridge result (what it pressed) and
note that the actual video/controller stream is on the PS5 or PS Remote Play.

## Headless bridge
`.\start-ps5-games.ps1 -NoBrowser` starts the sidecar (8765) and bridge (8766)
without opening a browser tab; everything else behaves the same.

## What to say to the user
Offer real actions: status, wake/standby, launch by library game, or play selected.
