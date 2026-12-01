# Voice control of the deck (no API key)

The deck has a global voice control button (bottom-right). It uses the **browser's
built-in Web Speech API** for speech-to-text, so transcription costs nothing and
needs no API key. The transcript is sent to `POST /api/voice/command`, which
classifies it and calls the **same MCP tool registry** that OpenCode and Alexa+
use. Knowledge questions are answered from a local keyword index of
[DECK-TABS.md](DECK-TABS.md) — no embeddings, vector DB or LLM required.

## Flow

```
Mic button (Chrome/Edge Web Speech API)
  -> POST /api/voice/command { text, context }
  -> backend/app/voice_commands.py
       -> tools/hivedeck-mcp.py:call_tool()  (19 tools via hub gateway)
       OR -> docs/DECK-TABS.md keyword retrieval
  -> response shown in the voice panel; "open X" navigates the deck
```

The endpoint is behind the deck gate, so a gate session is required. You can
also type commands in the panel instead of speaking.

## Supported commands

| Say | Action (MCP tool) |
| --- | --- |
| "what's playing", "now playing" | `hivedeck_music_state` |
| "play Waka Waka" | `hivedeck_music_play` |
| "play", "resume" | POST `/music` op=play via `hivedeck_api` |
| "pause", "next", "previous", "stop playback" | corresponding music tools |
| "set volume to 40", "mute" | `hivedeck_music_volume` |
| "lights on" / "lights off" | `hivedeck_lights` |
| "lights red/blue/green/white/warm/purple/cyan" | POST `/lights` color via `hivedeck_api` |
| "PS5 status", "wake PS5" | `hivedeck_ps5_status` / `hivedeck_ps5_action` |
| "list machines" | `hivedeck_machines` |
| "list tasks" | `hivedeck_tasks_list` |
| "list services" | `hivedeck_services` |
| "open Music", "go to Machines", "show Automations" | navigate the deck |
| "what does the Compute tab do?" | knowledge lookup from DECK-TABS.md |

Shell execution, killing processes and deleting data are deliberately **not**
exposed to voice.

## Files

- `frontend/src/components/deck/voice-control.tsx` — floating button, mic, panel, text fallback.
- `frontend/src/components/deck/dashboard-frame.tsx` — mounts the control globally.
- `backend/app/main.py` — `POST /api/voice/command`.
- `backend/app/voice_commands.py` — classifier, MCP adapter, knowledge retriever.
- `docs/DECK-TABS.md` — knowledge base source.

## Extending

- Add a phrase pattern in `voice_commands.classify()` and an entry in
  `TOOL_ACTIONS` mapping the intent to an existing MCP tool name + arguments.
- Add tab knowledge by adding a row to `DECK-TABS.md`; the retriever parses the
  markdown table automatically.
- For richer natural language later, an Ollama worker already exists in
  `backend/app/agents.py` — it can be added behind this endpoint without paying
  for an external LLM, but the deterministic router is faster and more reliable
  for control commands.
