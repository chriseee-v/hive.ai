"""Local-first voice command router backed by the Hivedeck MCP tool registry.

The browser supplies a transcript (Web Speech API). This module classifies it
into a safe intent, calls the SAME ``call_tool()`` implementation that the MCP
server exposes to OpenCode/T3, and falls back to keyword-retrieved knowledge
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

from . import brain_vector
from . import voice_brain
from . import voice_llm

ROOT = Path(os.environ.get("COMMAND_CENTRE_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
HUB_API = os.getenv("COMMAND_CENTRE_HUB", "http://127.0.0.1:8787/api").rstrip("/")
KNOWLEDGE = ROOT / "docs" / "DECK-TABS.md"
TOOL_FILE = Path(os.getenv("HIVEDECK_MCP_TOOL_FILE", str(ROOT / "tools" / "hivedeck-mcp.py")))

# Match the environment used by the deployed MCP service so call_tool() reaches
# the hub gateway with the same credentials. Secrets come from the environment
# only (see .env.example) — never hardcode credentials in source.
os.environ.setdefault("HIVEDECK_API", HUB_API)
os.environ.setdefault("HIVEDECK_USER", "admin")
# When unset, voice tool calls fail with a clear hub-login error instead of
# silently using a shared default baked into source.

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
    "list tasks", "open Music", "remember my default music device is Windows",
    "what do you remember",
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
    """Keyword-score the tab knowledge table ���?" no embeddings needed."""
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
    explicit = voice_brain.parse_preference("music device is " + value)  # cheap probe not ideal
    # direct parse
    m = re.search(r"\b(?:on|to)\s+(windows|this pc|this-pc|ipad|mac|phone|laptop|all|everywhere|every device)\b", value)
    if m:
        t = m.group(1).replace("this pc", "this-pc")
        if t in {"all", "everywhere", "every device"}:
            return "all"
        return t
    configured = (context or {}).get("musicTarget")
    if configured and str(configured).strip():
        return str(configured).strip()
    brain_target = voice_brain.get_pref("music_target")
    if brain_target and str(brain_target).strip():
        return str(brain_target).strip()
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
    value = re.sub(r"^(ask|tell|open|hey) hivedeck (to )?", "", value)

    nav = re.match(r"^(open|go to|show|switch to|take me to)\s+(.+)$", value)
    if nav:
        target = nav.group(2).strip()
        for word, tab in TAB_ALIASES.items():
            if word in target:
                return "open_tab", {"tab": tab}, tab

    if re.search(r"^(help|commands|what can you do|what do you do)\b", value):
        return "help", {}, None

    if re.search(r"\b(clear|reset)\s+(?:the\s+)?(?:voice\s+)?brain(?:\s+memory)?\b", value):
        return "brain_clear", {}, None
    if re.search(r"\b(what do you remember|what do you know|show (?:my )?memory|show brain|brain status)\b", value):
        return "brain_recall", {"query": value}, None

    remember = re.match(r"^(?:please\s+)?(?:remember|note|save this|learn this)(?:\s+that)?[:\s]+(.+)$", value, re.I)
    if remember:
        return "brain_remember", {"fact": remember.group(1).strip()}, None
    forget = re.match(r"^(?:please\s+)?(?:forget|remove memory|delete memory)(?:\s+that)?[:\s]+(.+)$", value, re.I)
    if forget:
        return "brain_forget", {"query": forget.group(1).strip()}, None

    if re.search(r"\b(again|repeat that|do that again|same thing)\b", value):
        return "repeat_last", {}, None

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


SAFE_TOOLS_FOR_LLM = {
    "hivedeck_music_state": {"description": "Get current music playback state.", "properties": {}, "required": []},
    "hivedeck_music_play": {"description": "Search and play a song/track.", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    "hivedeck_music_pause": {"description": "Pause music.", "properties": {}, "required": []},
    "hivedeck_music_next": {"description": "Next track.", "properties": {}, "required": []},
    "hivedeck_music_prev": {"description": "Previous track.", "properties": {}, "required": []},
    "hivedeck_music_stop": {"description": "Stop music.", "properties": {}, "required": []},
    "hivedeck_music_volume": {"description": "Set music volume 0-100.", "properties": {"volume": {"type": "integer"}}, "required": ["volume"]},
    "hivedeck_lights": {"description": "Turn office lights on/off.", "properties": {"on": {"type": "boolean"}}, "required": ["on"]},
    "hivedeck_ps5_status": {"description": "Get PS5 status.", "properties": {}, "required": []},
    "hivedeck_ps5_action": {"description": "Control PS5 (wake, go_home, refresh, launch).", "properties": {"op": {"type": "string"}}, "required": ["op"]},
    "hivedeck_machines": {"description": "List machines and their status.", "properties": {}, "required": []},
    "hivedeck_tasks_list": {"description": "List tasks.", "properties": {}, "required": []},
    "hivedeck_services": {"description": "List services status.", "properties": {}, "required": []},
    "hivedeck_agents_list": {"description": "List registered Hivedeck swarm agents and also include T3 coding-agent status summary.", "properties": {}, "required": []},
    "hivedeck_agent_build": {"description": "Build/create a new Hivedeck agent (stopped, requires approval). Use when user asks to create/build an agent.", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "instructions": {"type": "string"}, "provider": {"type": "string", "enum": ["ollama","codex","claude","opencode"]}, "model": {"type": "string"}}, "required": ["name", "instructions"]},
    "hivedeck_agent_dispatch": {"description": "Dispatch a task to a named Hivedeck swarm agent (e.g. Researcher, Writer).", "properties": {"agent_name": {"type": "string"}, "prompt": {"type": "string"}}, "required": ["agent_name", "prompt"]},
    "hivedeck_t3_status": {"description": "Get T3 coding agent/control-plane status and providers.", "properties": {}, "required": []},
    "hivedeck_t3_runs": {"description": "Get T3 active runs/telemetry (coding agent sessions).", "properties": {}, "required": []},
    "hivedeck_deck_snapshot": {"description": "Get a grounded full Hivedeck snapshot (agents, tasks, machines, music, services, T3). Use this for general status/questions.", "properties": {}, "required": []},
    "hivedeck_open_tab": {"description": "Open a Hivedeck tab in the UI (Today, Swarm, Chat, Map, Hardware, Containers, Logs, Work, Hours, Money, Devices, PlayStation, Inbox, Servers, Audit, Changes, Review, Blueprints, Music, Lights, Repos, Connect, Automations, Compute).", "properties": {"tab": {"type":"string"}}, "required": ["tab"]},
    "hivedeck_api": {"description": "Call a safe Hivedeck API path. Use for read/control endpoints like /music, /lights, /tasks, /agents, /t3/status. Do NOT use destructive admin endpoints.", "properties": {"path": {"type": "string"}, "method": {"type": "string"}, "body": {"type": "object"}}, "required": ["path", "method"]},
}


def _deck_snapshot() -> str:
    parts = []
    # agents
    try:
        raw = _tool_text(_tool_result("hivedeck_api", {"path": "/agents", "method": "GET"}))
        arr = json.loads(raw)
        if isinstance(arr, list):
            names = [f"{a.get('name')} ({a.get('state','?')}, {a.get('kind','?')})" for a in arr]
            parts.append(f"Swarm agents ({len(arr)}): " + (", ".join(names) if names else "none"))
        else:
            parts.append("Swarm agents: " + raw[:500])
    except Exception as e:
        parts.append(f"Swarm agents: unavailable ({e})")
    # tasks
    try:
        raw = _tool_text(_tool_result("hivedeck_api", {"path": "/tasks", "method": "GET"}))
        arr = json.loads(raw)
        if isinstance(arr, list):
            todo = [t for t in arr if str(t.get('status','')).lower() in ('pending','todo','open','queued')]
            parts.append(f"Tasks: {len(arr)} total, {len(todo)} open")
        else:
            parts.append("Tasks: " + raw[:300])
    except Exception as e:
        parts.append(f"Tasks: unavailable ({e})")
    # machines
    try:
        raw = _tool_text(_tool_result("hivedeck_api", {"path": "/machines", "method": "GET"}))
        arr = json.loads(raw)
        if isinstance(arr, dict) and isinstance(arr.get('machines'), list):
            arr = arr['machines']
        if isinstance(arr, list):
            names = [f"{m.get('name') or m.get('id')} ({m.get('status') or m.get('state') or '?'})" for m in arr[:8]]
            parts.append(f"Machines ({len(arr)}): " + (", ".join(names) if names else "none"))
        else:
            parts.append("Machines: " + raw[:300])
    except Exception as e:
        parts.append(f"Machines: unavailable ({e})")
    # music
    try:
        raw = _tool_text(_tool_result("hivedeck_api", {"path": "/music", "method": "GET"}))
        obj = json.loads(raw)
        if isinstance(obj, dict):
            track = obj.get('now') or obj.get('track') or obj.get('current') or {}
            title = track.get('title') if isinstance(track, dict) else None
            state = obj.get('state') or obj.get('status') or ''
            parts.append(f"Music: {state or 'unknown'}" + (f" — {title}" if title else ""))
        else:
            parts.append("Music: " + raw[:200])
    except Exception as e:
        parts.append(f"Music: unavailable ({e})")
    # T3
    try:
        raw = _tool_text(_tool_result("hivedeck_api", {"path": "/t3/telemetry", "method": "GET"}))
        obj = json.loads(raw)
        if isinstance(obj, dict):
            runs = obj.get('runs') or []
            subs = obj.get('subagents') or []
            active = [r for r in runs if str(r.get('status','')).lower() not in ('completed','failed','cancelled','settled')]
            parts.append(f"T3: {len(active)} active runs, {len(subs)} subagents")
        else:
            parts.append("T3: " + raw[:200])
    except Exception as e:
        parts.append(f"T3: unavailable ({e})")
    return "\n".join(parts)


def _llm_tools_schema() -> list[dict[str, Any]]:
    tools = []
    for name, spec in SAFE_TOOLS_FOR_LLM.items():
        tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": spec["description"],
                "parameters": {"type": "object", "properties": spec["properties"], "required": spec["required"]},
            },
        })
    return tools


def _llm_route(text: str, context: dict[str, Any] | None) -> dict[str, Any] | None:
    if not voice_llm.available():
        return None
    ctx = voice_brain.build_context(text, context)
    system = (
        "You are Hivedeck Voice, the only voice brain for Hivedeck. "
        "You are Javis-style: intelligent, practical, concise, action-first. "
        "Use memory/context to understand the user. "
        "GROUNDING RULES: Never guess names, counts, statuses, or configs. For live Hivedeck state (agents, tasks, machines, music, lights, PS5, services, T3 runs) ALWAYS call a tool first and answer from tool results only. "
        "If a tool result is missing/empty/error, say that plainly. "
        "Hivedeck swarm agents are only the built/registered agents returned by hivedeck_agents_list or hivedeck_deck_snapshot. Do NOT mention ollama/proxy/langsearch unless they appear in tool results. "
        "T3 is the coding-agent control plane; use T3 status/runs tools for coding-agent questions. "
        "You can control Hivedeck (music, lights, PS5, machines, tasks, tabs, memory, agents). "
        "Available swarm role agents may include Researcher and Writer. If the user asks to research/write/draft, use hivedeck_agent_dispatch to the right agent by name. "
        "AGENT BUILD FLOW: when user asks to build/create an agent and details are missing, ask ONE short question at a time. "
        "When asking a question with choices, end your response with a JSON line exactly like: OPTIONS: [\"option1\",\"option2\"] . "
        "Collect: name, purpose, instructions/behavior, provider (opencode/codex/claude/ollama), model(optional). Then call hivedeck_agent_build. "
        "For coding/dev work, use T3 as the action arm: check T3 status/runs and open Chat tab when needed. "
        "If the user asks to run/dispatch a coding task, open T3 Chat or report T3 status; do not claim dispatch unless a tool did it. "
        "If the user asks to change Hivedeck source code/UI/design, say you can't edit code yourself and ask them to tell the coding agent in chat. "
        "Refuse only truly unsafe/destructive system actions (wipe shell/root/kill arbitrary). "
        "Keep answers short and spoken-friendly."
    )
    # include compact context
    mem_lines = []
    for k, v in (ctx.get("prefs") or {}).items():
        mem_lines.append(f"- pref {k}={v}")
    for item in (ctx.get("recalled") or []):
        mem_lines.append(f"- {item}")
    recent = []
    for ep in (ctx.get("recent_episodes") or [])[-5:]:
        recent.append(f"user: {ep.get('user','')}\nassistant: {ep.get('assistant','')}")
    deck_ctx = "Tabs: " + ", ".join(["Today","Swarm","Chat","Map","Hardware","Containers","Logs","Work","Hours","Money","Devices","PlayStation","Inbox","Servers","Audit","Changes","Review","Blueprints","Music","Lights","Repos","Connect","Automations","Compute"]) + ". T3 Chat is the coding-agent control plane."
    # Grounding snapshot for status/overview questions
    snapshot = ""
    ql = (text or "").lower()
    if any(w in ql for w in ["status","overview","what's going on","whats going on","agents","running","tasks","machines","music","t3","everything","summary","deck"]):
        try:
            snapshot = _deck_snapshot()
        except Exception:
            snapshot = ""
    reuse = ""
    try:
        reuse = brain_vector.reuse_block(text, str((context or {}).get("_tenant_id") or (context or {}).get("tenant_id") or "") or None, 3)
    except Exception:
        reuse = ""
    user_block = (
        f"Current tab: {ctx.get('current_tab')}\n"
        f"Music target pref: {ctx.get('music_target')}\n"
        f"Deck: {deck_ctx}\n"
        + (f"{reuse}\n" if reuse else "")
        + (f"Live snapshot (ground truth):\n{snapshot}\n" if snapshot else "")
        + "Memory:\n" + ("\n".join(mem_lines) if mem_lines else "- none") + "\n\n"
        f"Recent conversation:\n" + ("\n\n".join(recent) if recent else "(none)") + "\n\n"
        f"User voice request: {text}"
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user_block}]
    resp = voice_llm.chat(messages, tools=_llm_tools_schema(), temperature=0.2, max_tokens=500)
    tool_calls = resp.get("tool_calls") or []
    if tool_calls:
        outputs = []
        actions = []
        for tc in tool_calls[:3]:
            fn = (tc.get("function") or {})
            name = str(fn.get("name") or "")
            if name not in SAFE_TOOLS_FOR_LLM:
                outputs.append(f"{name}: refused (not allowed)")
                continue
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except Exception:
                args = {}
            # hard block destructive API paths
            if name == "hivedeck_api":
                path = str(args.get("path") or "")
                if any(x in path.lower() for x in ["/shell", "/kill", "/rm", "format"]):
                    outputs.append("hivedeck_api: refused (unsafe path)")
                    continue
            # special-case agent tools (not always in MCP registry)
            if name == "hivedeck_agents_list":
                agents_raw = _tool_result("hivedeck_api", {"path": "/agents", "method": "GET"})
                agents_text = _tool_text(agents_raw)
                # also build a clear count from JSON when possible
                try:
                    arr = json.loads(agents_text)
                    if isinstance(arr, list):
                        names = [str(a.get('name') or a.get('id')) for a in arr]
                        agents_text = f"Count: {len(arr)}. Names: {', '.join(names) if names else '(none)'}\nRaw: {agents_text[:4000]}"
                except Exception:
                    pass
                t3_text = _tool_call("hivedeck_api", {"path": "/t3/telemetry", "method": "GET"})
                result_text = "Hivedeck swarm agents:\n" + agents_text + "\n\nT3 coding agents/runs:\n" + t3_text
            elif name == "hivedeck_agent_build":
                body = {
                    "schema_version": 1,
                    "action": "build_agent",
                    "agent": {
                        "name": str(args.get("name") or "New Agent")[:80],
                        "description": str(args.get("description") or "")[:500],
                        "instructions": str(args.get("instructions") or "")[:8000],
                        "provider": str(args.get("provider") or "opencode"),
                        "model": str(args.get("model") or "")[:120],
                        "machine_id": "local",
                        "tools": [],
                    },
                }
                result_text = _tool_call("hivedeck_api", {"path": "/agents/build", "method": "POST", "body": body})
            elif name == "hivedeck_agent_dispatch":
                agent_name = str(args.get("agent_name") or "").strip().lower()
                prompt = str(args.get("prompt") or "").strip()
                agents_raw = _tool_text(_tool_result("hivedeck_api", {"path": "/agents", "method": "GET"}))
                target_id = None
                target_name = agent_name
                try:
                    arr = json.loads(agents_raw)
                    if isinstance(arr, list):
                        for a in arr:
                            n = str(a.get("name") or "").lower()
                            if n == agent_name or agent_name in n or n in agent_name:
                                target_id = a.get("id")
                                target_name = a.get("name") or target_name
                                break
                except Exception:
                    pass
                if not target_id:
                    result_text = f"Could not find agent named '{agent_name}'. Check Swarm agents."
                else:
                    result_text = _tool_call("hivedeck_api", {"path": "/orchestrate", "method": "POST", "body": {"prompt": prompt, "agent_id": target_id}})
                    result_text = f"Dispatched to {target_name}: " + result_text
            elif name == "hivedeck_t3_status":
                result_text = _tool_call("hivedeck_api", {"path": "/t3/status", "method": "GET"})
            elif name == "hivedeck_t3_runs":
                result_text = _tool_call("hivedeck_api", {"path": "/t3/telemetry", "method": "GET"})
            elif name == "hivedeck_deck_snapshot":
                result_text = _deck_snapshot()
            elif name == "hivedeck_open_tab":
                tab_name = str(args.get("tab") or "")
                # normalize
                for k,v in TAB_ALIASES.items():
                    if k == tab_name.lower() or v.lower() == tab_name.lower():
                        tab_name = v
                        break
                result_text = f"Opening {tab_name}."
                outputs.append(result_text)
                actions.append({"type": "navigate", "tab": tab_name})
                continue
            else:
                result_text = _tool_call(name, args)
            outputs.append(result_text)
            actions.append({"type": "mcp_tool", "tool": name, "arguments": args})
        answer = (resp.get("content") or "").strip()
        # If model didn't summarize, ask it to summarize tool results for voice.
        if outputs and (not answer or len(answer) < 40):
            try:
                summary = voice_llm.chat([
                    {"role":"system","content":"Summarize tool results for a voice assistant. Be concise, clear, spoken-friendly. No markdown tables."},
                    {"role":"user","content":f"User asked: {text}\n\nTool results:\n" + "\n\n".join(outputs)[:6000]},
                ], temperature=0.2, max_tokens=300)
                answer = (summary.get("content") or "").strip() or answer
            except Exception:
                pass
        if not answer:
            answer = "\n\n".join(outputs)[:1500] if outputs else "Done."
        return {"response": answer[:2000], "actions": actions, "model": resp.get("model"), "intent": "llm_tool"}
    content = (resp.get("content") or "").strip()
    if content:
        return {"response": content, "actions": [], "model": resp.get("model"), "intent": "llm"}
    return None
def handle(text: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    text = str(text or "").strip()
    intent, params, tab = classify(text)
    result: dict[str, Any] = {
        "transcript": text,
        "intent": intent or "llm",
        "action": None,
        "knowledge": [],
        "response": "",
        "suggestions": EXAMPLES,
        "learned": [],
        "brain": None,
    }

    if intent == "help":
        result["response"] = "I can play music, control lights/PS5/tasks/machines, open tabs, explain the deck, remember things, and handle general Hivedeck requests. Try: " + ", ".join(EXAMPLES[:6])
        result["brain"] = _brain_summary()
        _record(result, context, ok=True)
        return result

    if intent == "brain_remember":
        fact_text = str(params.get("fact") or "").strip()
        pref = voice_brain.parse_preference(fact_text)
        if pref:
            voice_brain.set_pref(pref[0], pref[1])
        fact = voice_brain.remember_fact(fact_text, source="user", tags=["voice"])
        result["action"] = {"type": "brain_remember"}
        result["response"] = f"Remembered: {fact_text}" if fact_text else "Nothing to remember."
        result["learned"] = [f"Saved: {fact_text}"] if fact_text else []
        result["brain"] = _brain_summary()
        _record(result, context, ok=bool(fact_text))
        return result

    if intent == "brain_forget":
        out = voice_brain.forget_fact(params.get("query", ""))
        result["action"] = {"type": "brain_forget", "count": out.get("count", 0)}
        result["response"] = f"Forgot {out.get('count', 0)} memory item(s)." if out.get("count") else "I couldn't find a matching memory to forget."
        result["brain"] = _brain_summary()
        _record(result, context, ok=True)
        return result

    if intent == "brain_clear":
        voice_brain.clear()
        result["action"] = {"type": "brain_clear"}
        result["response"] = "Cleared voice brain memory."
        result["brain"] = _brain_summary()
        _record(result, context, ok=True)
        return result

    if intent == "brain_recall":
        facts = voice_brain.recall(text, limit=8)
        if facts:
            result["response"] = "Here's what I remember:\n" + "\n".join(f"- {f}" for f in facts)
            result["knowledge"] = facts
        else:
            result["response"] = "I don't have saved memories yet. Say “remember that ...” to teach me."
        result["brain"] = _brain_summary()
        _record(result, context, ok=True)
        return result

    if intent == "repeat_last":
        eps = voice_brain.recent_episodes(10)
        last = None
        for ep in reversed(eps):
            if ep.get("tool") and ep.get("user") != text:
                last = ep
                break
        if not last:
            result["response"] = "I don't have a previous action to repeat yet."
            result["brain"] = _brain_summary()
            _record(result, context, ok=False)
            return result
        # repeat by re-handling the previous user text if it was a known command
        prev_text = str(last.get("user") or "")
        prev_intent, prev_params, prev_tab = classify(prev_text)
        if prev_intent and prev_intent in TOOL_ACTIONS:
            intent, params, tab = prev_intent, prev_params, prev_tab
            result["intent"] = "repeat_last"
        else:
            result["response"] = f"Last action was: {last.get('assistant','')[:200]}"
            result["brain"] = _brain_summary()
            _record(result, context, ok=True)
            return result

    if intent == "open_tab":
        result["action"] = {"type": "navigate", "tab": tab}
        result["response"] = f"Opening {tab}."
        _finalize(result, intent, params, context, tool="", ok=True)
        return result

    if intent in TOOL_ACTIONS:
        tool_name, build_args = TOOL_ACTIONS[intent]
        args = build_args(params)
        result["action"] = {"type": "mcp_tool", "tool": tool_name, "arguments": args}
        prefix = ""
        if intent in ("music_search_play", "music_resume"):
            target = parse_music_target(text, context)
            if target:
                routed = route_music(target)
                if routed:
                    prefix = f"Playing on {routed}. "
                result["action"]["target"] = target
        result["response"] = prefix + _tool_call(tool_name, args)
        _finalize(result, intent, params, context, tool=tool_name, ok=not str(result["response"]).lower().startswith("hivedeck tool reported an error"))
        return result

    # Javis-style LLM brain fallback for free-form requests
    llm = None
    llm_error = None
    try:
        llm = _llm_route(text, context)
    except Exception as e:
        llm_error = str(e)

    if llm:
        result["intent"] = llm.get("intent") or "llm"
        actions = llm.get("actions") or []
        result["action"] = actions[0] if len(actions) == 1 else ({"type": "multi", "actions": actions} if actions else None)
        response = llm.get("response") or "Done."
        # parse OPTIONS: ["a","b"] line from LLM
        opts = []
        m = re.search(r'(?im)^OPTIONS:\s*(\[[^\n]+\])\s*$', response)
        if m:
            try:
                parsed = json.loads(m.group(1))
                if isinstance(parsed, list):
                    opts = [str(x) for x in parsed[:6] if str(x).strip()]
            except Exception:
                opts = []
            response = (response[:m.start()] + response[m.end():]).strip()
        result["response"] = response
        if opts:
            result["options"] = opts
        result["model"] = llm.get("model")
        if llm.get("fallback_from"):
            result["fallback_from"] = llm.get("fallback_from")
        tool_name = actions[0].get("tool", "") if actions else ""
        _finalize(result, result["intent"], params, context, tool=tool_name, ok=True)
        return result

    # Knowledge fallback, with brain recall context.
    recalled = voice_brain.recall(text, limit=3)
    docs = retrieve(text)
    result["knowledge"] = recalled + docs
    if llm_error:
        # show a useful message but don't leak internals badly
        short = llm_error[:220]
        result["response"] = f"I couldn't reach the voice brain model ({short}). Try a direct command like: " + ", ".join(EXAMPLES[:4])
    elif recalled and docs:
        result["response"] = f"From memory: {recalled[0]}\n\n{docs[0]}"
    elif recalled:
        result["response"] = "From memory:\n" + "\n".join(f"- {r}" for r in recalled[:3])
    elif docs:
        result["response"] = docs[0]
    else:
        result["response"] = "I didn't catch that. Try: " + ", ".join(EXAMPLES[:5])
    _finalize(result, result.get("intent"), params, context, tool="", ok=False if llm_error else True)
    return result


def _brain_summary() -> dict[str, Any]:
    view = voice_brain.snapshot()
    return {"facts_count": view.get("facts_count", 0), "prefs": view.get("prefs", {}), "updated_at": view.get("updated_at")}


def _record(result: dict[str, Any], context: dict[str, Any] | None, ok: bool = True) -> None:
    voice_brain.log_episode(
        user_text=str(result.get("transcript") or ""),
        assistant_text=str(result.get("response") or "")[:800],
        intent=str(result.get("intent") or ""),
        tool=((result.get("action") or {}) or {}).get("tool", "") if isinstance(result.get("action"), dict) else "",
        ok=ok,
        meta={"context": context or {}},
    )


def _finalize(result: dict[str, Any], intent: str | None, params: dict[str, Any], context: dict[str, Any] | None, tool: str = "", ok: bool = True) -> None:
    learned = voice_brain.auto_learn(result.get("transcript", ""), result.get("response", ""), str(intent or ""), tool, ok)
    result["learned"] = learned
    result["brain"] = _brain_summary()
    _record(result, context, ok=ok)
    # Persist successful approaches into the shared Second Brain outcome store
    # so the next similar voice/task request reuses them instead of re-deriving.
    if ok and tool:
        try:
            tenant = str((context or {}).get("_tenant_id") or (context or {}).get("tenant_id") or "")
            brain_vector.record_outcome(
                f"voice command: {result.get('transcript', '')}",
                f"Used tool {tool} -> {str(result.get('response') or '')[:1500]}",
                agent=tool,
                tenant=tenant or None,
            )
        except Exception:
            pass
