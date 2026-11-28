# Hivedeck — AI Assistant Integration

You are running inside T3 Code on the Hivedeck EC2 hub. Hivedeck controls a home
automation + productivity deck (music, lights, PS5, tasks, machines, docker, etc.).

## How to control Hivedeck

A CLI tool `hivedeck` is installed. Use it via shell commands. Examples:

- `hivedeck status` — overall system status (machines, music, PS5)
- `hivedeck music state` — what's playing, queue, volume
- `hivedeck music play "Waka Waka"` — search & play a song (YouTube/URL)
- `hivedeck music pause` / `next` / `prev` / `stop` — transport controls
- `hivedeck music volume 50` — set master volume 0-100
- `hivedeck music search "song name"` — search for songs
- `hivedeck music devices` / `hivedeck music device <id>` — audio outputs
- `hivedeck lights on` / `hivedeck lights off` — control lights
- `hivedeck ps5 status` / `hivedeck ps5 home` — PS5 control
- `hivedeck tasks list` — list tasks
- `hivedeck services` — full catalog of all endpoints

## Architecture

- Hivedeck Hub (auth, device registry, API gateway): http://127.0.0.1:8787
- Hivedeck Backend (Windows, via agent): http://127.0.0.1:8787/api/*
- Music player (Docker on EC2): http://127.0.0.1:1791
- T3 Code: this environment
- PS5, lights, audio hardware: on the Windows PC (controlled via agent)

## Important notes

- The music player streams URLs (YouTube, etc.) via snapcast. Use `hivedeck music play "<song>"` to search and play.
- For direct API calls, use `http://127.0.0.1:8787/api/<endpoint>` (hub gateway).
- The `hivedeck` CLI handles authentication and device routing automatically.
- When asked to play music, search first, then play. Use `hivedeck music play "query"`.
- For questions about this machine, call the Hivedeck APIs directly rather than guessing.
- "What is playing?" -> `hivedeck music state`
- The deck UI is at https://hivedeck.perch-kingsnake.ts.net/
'