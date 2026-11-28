# Music (synced, multiroom)

The deck's **Music** tab controls a Snapcast player that runs in a Linux container on the Windows
host. Snapserver does not build for Windows, so the container is the player; the Windows host (and
any phone, tablet or Mac) joins it as a snapclient.

```powershell
.\start-music.ps1                 # build + start, create the token
.\start-music.ps1 -InstallClient  # also run the Windows snapclient on this PC
docker compose -f deploy/music/docker-compose.yml down
```

## What runs

| Piece | Where | Port |
| --- | --- | --- |
| `snapserver` + `player.py` (yt-dlp + ffmpeg queue) | `chill-music` container | — |
| Player control API (token-protected) | container → host loopback | `127.0.0.1:1791` |
| snapweb browser player | container → host LAN | `1780` |
| Snapcast audio stream | container → host LAN | `1704` |
| Snapserver JSON-RPC | container loopback only | `1705` |

The token is `deploy/music/data/token`, created by `start-music.ps1` and never printed. The backend
reads it (`COMMAND_CENTRE_MUSIC_TOKEN_FILE`) and talks to the player at
`COMMAND_CENTRE_MUSIC_API` (default `http://127.0.0.1:1791`).

## Play

- **This PC**: `.\start-music.ps1 -InstallClient` runs `snapclient.exe --hostID this-pc tcp://<ip>:1704`.
  Use the **Play this PC's sound on** selector in the deck to switch between the Echo Pop,
  Realtek speakers and any other PCM device; the choice is saved and kept by
  `music-client-watchdog.ps1` (Task Scheduler). `COMMAND_CENTRE_MUSIC_DEVICE` overrides it.
- **Any browser** (iPad, phone): open `http://<host>:1780` — snapweb plays the same stream.
- **Mac / Linux / Android**: `snapclient --hostID <name> tcp://<host>:1704`.

Paste a YouTube link (video or playlist) or a direct audio link into the Music tab. The player
fetches it with yt-dlp, decodes with ffmpeg and feeds snapserver, which syncs every client.

## Notes

- YouTube is fetched from this host's own address, so no proxy is configured. If YouTube answers
  with a bot check, set `COMMAND_CENTRE_MUSIC_PROXY=http://<host>:8899` before starting.
- `deploy/music/player.py`, `Dockerfile` and `snapserver.conf` are the reference board's own files
  (`deploy/portal/music/`), with the bind addresses changed so Docker Desktop can publish them.
- Film mode (the reference's Mac mini app-audio mode) is not ported; it needs the Mac helper.
