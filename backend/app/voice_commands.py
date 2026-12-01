"""Local-first voice command router backed by the Hivedeck MCP tool registry.

The browser supplies a transcript (Web Speech API). This module classifies it
into a safe intent, calls the SAME ``call_tool()`` implementation that the MCP
server exposes to OpenCode/Alexa+, and falls back to keyword-retrieved knowledge
from ``docs/DECK-TABS.md``. No embeddings, vector DB or paid LLM key required.

Destructive operations (shell, kill, delete) are intentionally not exposed.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("COMMAND_CENTRE_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
HUB_API = os.getenv("COMMAND_CENTRE_HUB", "http://127.0.0.1:8787/api").rstrip("/")
KNOWLEDGE = ROOT / "docs" / "DECK-TABS.md"
TOOL_FILE = Path(os.getenv("HIVEDECK_MCP_TOOL_FILE", str(ROOT / "tools" / "hivedeck-mcp.py")))

# Match the environment used by the deployed MCP service so call_tool() reaches
# the hub gateway with the same credentials.
os.environ.setdefault("HIVEDECK_API", HUB_API)
os.environ.setdefault("HIVEDECK_USER", "admin")
os.environ.setdefault("HIVEDECK_PASSWORD", "kXj7Za6bLwP1H503qRqTBGAC")

TAB_ALIASES: dict[str, str] = {
    "today": "Today", "home": "Today", "dashboard": "Today",
    "swarm": "Swarm", "agents": "Swarm",
    "hardware": "Hardware", "containers": "Containers", "docker": "Containers",
    "logs": "Logs", "map": "Map", "machines": "Map", "machine": "Map",
    "work": "Work", "tasks": "Work", "hours": "Hours", "money": "Money",
    "payments": "Money", "devices": "Devices", "playstation": "PlayStation",
    "ps5": "PlayStation", "inbox": "Inbox", "review": "Review",
    "servers": "Servers", "audit": "Audit", "changes": "Changes",
    "blueprints": "Blueprints", "music": "Music", "chat": "Chat",
    "lights": "Lights", "light": "Lights", "compute": "Compute",
    "automations": "Automations", "workflows": "Automations", "n8n": "Automations",
}

LIGHT_PRESETS = {
    "red": "ff0000", "green": "00ff00", "blue": "0000ff",
    "white": "ffffff", "warm": "ffb347", "purple": "8000ff", "cyan": "00ffff",
}

EXAMPLES = [
    "what's playing", "play Waka Waka", "play on all devices",
    "play Waka Waka on Windows", "pause music", "next track",
    "set volume to 40", "lights on", "PS5 status", "list machines",
    "list tasks", "open Music", "what does the Compute tab do?",
]

_TOOLS: Any = None


def _registry():
    """Import the MCP tool implementation once (the same one the MCP server uses)."""
    global _TOOLS
    if _TOOLS is None:
        spec = importlib.util.spec_from_file_location("hivedeck_tools", str(TOOL_FILE))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _TOOLS = module
    return _TOOLS


def _sections() -> list[dict[str, str]]:
    try:
        text = KNOWLEDGE.read_text(encoding="utf-8")
    except OSError:
        return []
    rows: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.startswith("| **"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4:
            rows.append({
                "label": cells[0].replace("*", "").strip(),
                "source": cells[1],
                "data": cells[2],
                "actions": cells[3],
            })
    return rows


STOPWORDS = {"the", "and", "for", "with", "what", "does", "do", "how", "can",
             "you", "your", "from", "this", "that", "is", "are", "my", "it", "tab", "tabs"}


def retrieve(query: str, limit: int = 2) -> list[str]:
    """Keyword-score the tab knowledge table — no embeddings needed."""
    tokens = {t for t in re.findall(r"[a-z0-9]+", query.lower())
              if len(t) > 2 and t not in STOPWORDS}
    scored: list[tuple[int, dict[str, str]]] = []
    for section in _sections():
        haystack = " ".join(section.values()).lower()
        label = section["label"].lower()
        score = sum(3 if token in label else 1 for token in tokens if token in haystack)
        if score:
            scored.append((score, section))
    scored.sort(key=lambda item: -item[0])
    return [
        f"{s['label']}: {s['data']} You can: {s['actions']}"
        for _, s in scored[:limit]
    ]


def _tool_result(name: str, args: dict[str, Any]) -> Any:
    return _registry().call_tool(name, args)


def _tool_text(result: Any) -> str:
    if not isinstance(result, dict):
        return str(result)[:2000]
    texts = [str(part.get("text", "")) for part in result.get("content", []) if isinstance(part, dict)]
    return " ".join(texts).strip()


def _tool_call(name: str, args: dict[str, Any]) -> str:
    result = _tool_result(name, args)
    answer = _tool_text(result) or "Done."
    if isinstance(result, dict) and result.get("isError"):
        return "Hivedeck tool reported an error: " + answer[:400]
    return answer[:2500]


def parse_music_target(text: str, context: dict[str, Any] | None) -> str | None:
    """Resolve a playback target from context or voice words."""
    value = text.lower().replace("-", " ")
    # An explicit spoken target beats the saved selector.
    if re.search(r"\b(all|every)\s+(devices?|speakers?|rooms?)\b|\beverywhere\b", value):
        return "all"
    for key in ("windows", "this pc", "ipad", "mac", "phone", "laptop"):
        if key in value:
            return key
    configured = (context or {}).get("musicTarget")
    if configured and str(configured).strip():
        return str(configured).strip()
    return None


def route_music(target: str) -> str | None:
    """Unmute the chosen snapcast client(s), mute the rest. Returns label."""
    raw = _tool_text(_tool_result("hivedeck_api", {"path": "/music", "method": "GET"}))
    try:
        speakers = json.loads(raw).get("speakers") or []
    except (ValueError, AttributeError):
        return None
    if not speakers:
        return None
    if target == "all":
        chosen = speakers
    else:
        needle = target.lower().replace("this pc", "this-pc")
        chosen = [s for s in speakers if needle in str(s.get("id", "")).lower()
                  or needle in str(s.get("name", "")).lower()]
    if not chosen:
        return None
    chosen_ids = {s.get("id") for s in chosen}
    for speaker in speakers:
        _tool_result("hivedeck_api", {
            "path": "/music", "method": "POST",
            "body": {"op": "on", "id": speaker.get("id"), "value": speaker.get("id") in chosen_ids},
        })
    return ", ".join(str(s.get("name") or s.get("id")) for s in chosen)


def classify(text: str) -> tuple[str | None, dict[str, Any], str | None]:
    """Return (intent, params, tab_to_open)."""
    value = text.strip().lower()
    value = re.sub(r"^(alexa[, ]+)?(ask|tell|open|hey) hivedeck (to )?", "", value)

    nav = re.match(r"^(open|go to|show|switch to|take me to)\s+(.+)$", value)
    if nav:
        target = nav.group(2).strip()
        for word, tab in TAB_ALIASES.items():
            if word in target:
                return "open_tab", {"tab": tab}, tab

    if re.search(r"^(help|commands|what can you do|what do you do)\b", value):
        return "help", {}, None

    if re.search(r"\b(what'?s playing|now playing|current track|music state|status of (the )?music)\b", value):
        return "music_state", {}, None

    volume = re.search(r"\b(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})\b", value)
    if volume:
        return "music_volume", {"volume": max(0, min(100, int(volume.group(1))))}, None
    if re.search(r"\b(mute|volume down)\b", value):
        return "music_volume", {"volume": 0}, None

    if re.search(r"\b(play|resume)\b", value):
        query = re.sub(r"^(play|resume)\s+", "", value).strip(" .!")
        query = re.sub(r"\bon\s+(all|every)\s+(devices?|speakers?|rooms?)\b|\beverywhere\b", "", query)
        query = re.sub(r"\bon\s+(windows|this[-\s]*pc|ipad|mac|phone|laptop)\b", "", query)
        query = re.sub(r"\b(on|some music|a song|the music)\b", "", query).strip(" .!")
        if query:
            return "music_search_play", {"query": query}, None
        return "music_resume", {}, None
    if re.search(r"\b(pause|hold)\b", value):
        return "music_pause", {}, None
    if re.search(r"\b(next|skip)\b", value):
        return "music_next", {}, None
    if re.search(r"\b(previous|prev|back|last track)\b", value):
        return "music_prev", {}, None
    if re.search(r"\b(stop music|stop the music|stop playback)\b", value):
        return "music_stop", {}, None

    light = re.search(r"\b(?:turn|switch)?\s*(?:the\s*)?lights?\s+(on|off|red|green|blue|white|warm|purple|cyan)\b", value)
    if light:
        state = light.group(1)
        if state in ("on", "off"):
            return "lights", {"on": state == "on"}, None
        return "light_color", {"color": LIGHT_PRESETS[state]}, None

    if re.search(r"\b(ps5|playstation)\b", value):
        if re.search(r"\b(wake|start|launch|home|refresh)\b", value):
            action = next((a for a in ("wake", "launch", "go_home", "refresh") if a in value), "refresh")
            return "ps5_action", {"op": action}, None
        return "ps5_status", {}, None

    if re.search(r"\b(machines?|status of my machines)\b", value):
        return "machines", {}, None
    if re.search(r"\b(tasks?|to.?dos?)\b", value):
        return "tasks", {}, None
    if re.search(r"\bservices\b", value):
        return "services", {}, None
    return None, {}, None


# intent -> (MCP tool name, argument builder)
TOOL_ACTIONS: dict[str, tuple[str, Any]] = {
    "music_state": ("hivedeck_music_state", lambda p: {}),
    "music_resume": ("hivedeck_api", lambda p: {"path": "/music", "method": "POST", "body": {"op": "play"}}),
    "music_search_play": ("hivedeck_music_play", lambda p: {"query": p["query"]}),
    "music_pause": ("hivedeck_music_pause", lambda p: {}),
    "music_next": ("hivedeck_music_next", lambda p: {}),
    "music_prev": ("hivedeck_music_prev", lambda p: {}),
    "music_stop": ("hivedeck_music_stop", lambda p: {}),
    "music_volume": ("hivedeck_music_volume", lambda p: {"volume": p["volume"]}),
    "lights": ("hivedeck_lights", lambda p: {"on": p["on"]}),
    "light_color": ("hivedeck_api", lambda p: {"path": "/lights", "method": "POST", "body": {"op": "color", "color": p["color"]}}),
    "ps5_status": ("hivedeck_ps5_status", lambda p: {}),
    "ps5_action": ("hivedeck_ps5_action", lambda p: {"op": p["op"]}),
    "machines": ("hivedeck_machines", lambda p: {}),
    "tasks": ("hivedeck_tasks_list", lambda p: {}),
    "services": ("hivedeck_services", lambda p: {}),
}


def handle(text: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = str(text or "").strip()
    intent, params, tab = classify(text)
    result: dict[str, Any] = {
        "transcript": text,
        "intent": intent or "knowledge",
        "action": None,
        "knowledge": [],
        "response": "",
        "suggestions": EXAMPLES,
    }

    if intent == "help":
        result["response"] = "I can play music on the selected device or all devices, control lights, PS5, tasks and machines, open any tab, and explain what each tab does. Try: " + ", ".join(EXAMPLES[:6])
        return result

    if intent == "open_tab":
        result["action"] = {"type": "navigate", "tab": tab}
        result["response"] = f"Opening {tab}."
        return result

    if intent in TOOL_ACTIONS:
        tool_name, build_args = TOOL_ACTIONS[intent]
        args = build_args(params)
        result["action"] = {"type": "mcp_tool", "tool": tool_name, "arguments": args}
        prefix = ""
        if intent in ("music_search_play", "music_resume", "music_play"):
            target = parse_music_target(text, context)
            if target:
                routed = route_music(target)
                if routed:
                    prefix = f"Playing on {routed}. "
                result["action"]["target"] = target
        result["response"] = prefix + _tool_call(tool_name, args)
        return result

    result["knowledge"] = retrieve(text)
    if result["knowledge"]:
        result["response"] = result["knowledge"][0]
    else:
        result["response"] = "I didn't catch a command. Try: " + ", ".join(EXAMPLES[:5])
    return result
