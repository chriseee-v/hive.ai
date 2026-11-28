# Hivedeck features — step-by-step playbook

Everything the deck can do, with the deterministic tool to call instead of
reading code or guessing shell commands. The MCP server in this folder
(`mcp-server.py`) is registered for this project in [../.opencode/opencode.json](../.opencode/opencode.json),
so the T3/OpenCode agent sees tools named `hivedeck_*`.

## Ground rules

1. For any question about this machine, call `hivedeck_status` or the matching
   tool **first**. Do not search files or use SMTC/PowerShell to answer.
2. "What is playing?" -> `now_playing`. "What processes?" -> `processes`.
3. To change something, use the matching control tool. Ask before destructive actions.
4. The agent has full shell/browser access, but the tools below are preferred —
   they are deterministic and safe.

## Feature guides

| Feature | Guide | Main tools |
| --- | --- | --- |
| Music | [music.md](music.md) | `now_playing`, `music_search`, `music_control`, `music_devices`, `music_set_device` |
| Work / tasks | [work.md](work.md) | `work_tasks`, `work_action` |
| Windows, processes, audit | [system.md](system.md) | `processes`, `windows_list`, `window_action`, `audit_sessions`, `changes_recent` |
| Blueprints | [blueprints.md](blueprints.md) | `blueprint_list`, `blueprint_template`, `blueprint_post`, `blueprint_status` |
| Other tabs | [other-tabs.md](other-tabs.md) | `api_get`, `api_post` |
| Chat / T3 | [chat.md](chat.md) | `hivedeck_status` |
| PS5 | [ps5.md](ps5.md) | `ps5_status`, `ps5_action`, `ps5_library` |

## Verify the MCP connection

In OpenCode: `/mcps` should show `hivedeck` connected. From a terminal:

```
py -3 all-features/mcp-server.py
{"jsonrpc":"2.0","id":1,"method":"tools/list"}
```

The server prints the tool list as JSON. Add `{"id":2,"method":"tools/call","params":{"name":"now_playing"}}`
to test a live call (needs the backend running on port 8001).
