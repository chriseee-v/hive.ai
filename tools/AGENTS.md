# Hivedeck — AI Assistant Integration

You are running inside T3 Code on the Hivedeck EC2 hub. Hivedeck controls a home
automation + productivity deck (music, lights, PS5, tasks, machines, docker, etc.).

## Tools available to you

The **hivedeck MCP server** is registered with your client. Prefer these native tools
over shell commands — they are faster and need no quoting:

| Tool | What it does |
| --- | --- |
| `hivedeck_machines` | list every connected machine + online status |
| `hivedeck_shell` | run a shell command on any machine (`machine` param) |
| `hivedeck_status` | machines, music, PS5, target CPU/memory |
| `hivedeck_api` | call any `/api/...` endpoint directly |
| `hivedeck_music_state` | now playing, queue, volume |
| `hivedeck_music_play` | search + play a song (name or URL) |
| `hivedeck_music_pause` / `_next` / `_prev` / `_stop` | transport |
| `hivedeck_music_volume` | master volume 0-100 |
| `hivedeck_music_search` | search without playing |
| `hivedeck_music_devices` | audio outputs (snapcast clients) |
| `hivedeck_lights` | lights on/off |
| `hivedeck_ps5_status` / `hivedeck_ps5_action` | PS5 state and actions |
| `hivedeck_tasks_list` | recent tasks |
| `hivedeck_services` | full catalog of endpoints |
| `hivedeck_install_mcp` | install this MCP server onto another machine |

### Running commands on a machine

`hivedeck_shell` takes a `machine` argument:

- omitted / `auto` → the primary online agent (normally the Windows PC)
- `2` or `hive-2` or `CHRIS-WINDOWS-PC` → that specific device
- `local` → the machine this MCP server runs on (the EC2 box)

Windows targets run PowerShell, Linux/macOS targets run bash. The result contains
`exit_code`, `stdout` and `stderr`.

Examples of intent → call:

- "what's the CPU usage on my PC" → `hivedeck_shell` `{ machine: "2", command: "Get-CimInstance Win32_Processor | Select-Object LoadPercentage" }`
- "open notepad on my PC" → `hivedeck_shell` `{ machine: "2", command: "Start-Process notepad" }`
- "play Waka Waka" → `hivedeck_music_play` `{ query: "Waka Waka" }`
- "install the hivedeck mcp on my pc" → `hivedeck_install_mcp` `{ machine: "2" }`

## Fallback CLI

A `hivedeck` CLI also exists on this machine if the MCP tools are unavailable:

- `hivedeck status`
- `hivedeck music state` / `hivedeck music play "song"` / `pause` / `next` / `prev` / `stop`
- `hivedeck music volume 50` / `hivedeck music search "song"`
- `hivedeck lights on|off`
- `hivedeck ps5 status` / `hivedeck ps5 home`
- `hivedeck tasks list`
- `hivedeck services`

## Architecture

- Hivedeck Hub (auth, device registry, API gateway): http://127.0.0.1:8787
- Hivedeck Backend (Windows, reached through the agent): /api/*
- Music player (Docker on EC2): http://127.0.0.1:1791
- T3 Code: this environment
- PS5, lights, audio hardware: on the Windows PC (controlled via agent)
- Deck UI: https://hivedeck.perch-kingsnake.ts.net/

## Installing the MCP server elsewhere

From chat: `hivedeck_install_mcp` with a machine id — it copies the server over the
agent channel and registers it in that machine's Claude Desktop / Cursor / opencode
configs.

Manually:

```bash
HIVEDECK_PASSWORD='...' curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash
```

```powershell
$env:HIVEDECK_PASSWORD = '...'
irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.ps1 | iex
```

Manual config entry:

```json
{
  "mcpServers": {
    "hivedeck": {
      "command": "hivedeck-mcp",
      "args": [],
      "env": {
        "HIVEDECK_API": "https://hivedeck.perch-kingsnake.ts.net/api",
        "HIVEDECK_USER": "admin",
        "HIVEDECK_PASSWORD": "..."
      }
    }
  }
}
```

The server has zero Python dependencies and starts in ~40 ms. When a local hub is
reachable on 127.0.0.1:8787 it automatically talks to that instead of the tailnet.
