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

## MCP Server (for T3 Code, Claude Desktop, Cursor, etc.)

A Model Context Protocol (MCP) server is available at `hivedeck-mcp` (installed at `/usr/local/bin/hivedeck-mcp`).
It exposes all Hivedeck controls as native MCP tools — no shell commands needed.

Tools: hivedeck_status, hivedeck_music_play, hivedeck_music_pause, hivedeck_music_next,
hivedeck_music_prev, hivedeck_music_stop, hivedeck_music_volume, hivedeck_music_search,
hivedeck_music_state, hivedeck_music_devices, hivedeck_lights_on, hivedeck_lights_off,
hivedeck_ps5_status, hivedeck_ps5_home, hivedeck_tasks_list, hivedeck_services

Install on any machine:
  bash:  curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash
  windows: powershell -ExecutionPolicy Bypass -File install-mcp.ps1

MCP config (add to your MCP client settings):
  {
    "mcpServers": {
      "hivedeck": {
        "command": "hivedeck-mcp",
        "args": [],
        "env": { "HIVEDECK_API": "http://127.0.0.1:8787/api" }
      }
    }
  }

For remote machines (not on the Hivedeck backend), use the EC2 hub URL:
  HIVEDECK_API=https://hivedeck.perch-kingsnake.ts.net/api
'