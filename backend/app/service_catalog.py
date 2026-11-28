"""Compact catalog of Hivedeck services for chat agents and the MCP tool.

Agents should query these local HTTP APIs instead of guessing shell/PowerShell
commands. Every endpoint is on the backend at 127.0.0.1:8001 unless overridden.
"""
from __future__ import annotations

from typing import Any

SERVICES: list[dict[str, Any]] = [
    {
        "name": "Music",
        "tab": "Music",
        "answers": "what is playing, play/pause/next, queue order, volume, speakers, search a song",
        "endpoints": {
            "state": "GET /api/music",
            "search": "GET /api/music/search?q=<song name>",
            "action": "POST /api/music {op: play|pause|next|prev|stop|add|move|remove|jump|master|level|on}",
            "speakers": "GET /api/machines/local/windows (not needed for audio)",
            "devices": "GET /api/music/devices",
            "set_device": "POST /api/music/device {device: <id>}",
        },
    },
    {
        "name": "Work / tasks",
        "tab": "Work",
        "answers": "open tasks, add a task, due dates, planning, notes",
        "endpoints": {"tasks": "GET /api/work/tasks", "action": "POST /api/work/tasks/action"},
    },
    {
        "name": "Audit",
        "tab": "Audit",
        "answers": "paired devices, sign-ins, visits, exports",
        "endpoints": {"sessions": "GET /api/audit/sessions", "export": "GET /api/audit/export"},
    },
    {
        "name": "Live changes",
        "tab": "Changes",
        "answers": "recent system changes",
        "endpoints": {"list": "GET /api/changes"},
    },
    {
        "name": "Blueprints",
        "tab": "Blueprints",
        "answers": "plans, graph documents, status dots",
        "endpoints": {"list": "GET /api/blueprints", "templates": "GET /api/blueprint-templates"},
    },
    {
        "name": "Windows / desktop",
        "tab": "Map",
        "answers": "open windows, focus/minimize/close, media keys, audio device, screen capture",
        "endpoints": {
            "windows": "GET /api/machines/local/windows",
            "audio": "GET /api/windows/audio",
            "media": "POST /api/windows/media {action: play_pause|next|previous|stop}",
        },
    },
    {
        "name": "Inbox / Servers / Hours / Money / Devices",
        "tab": "Inbox, Servers, Hours, Money, Devices",
        "answers": "email review, watched hosts, timers, bills and spending, alarms",
        "endpoints": {
            "inbox": "GET /api/review",
            "servers": "GET /api/servers",
            "hours": "GET /api/hours",
            "payments": "GET /api/payments",
            "devices": "GET /api/devices",
        },
    },
]


def catalog() -> dict[str, Any]:
    return {
        "api_base": "http://127.0.0.1:8001",
        "services": SERVICES,
        "hint": "For questions about this machine or the deck, call these APIs directly. "
        "Do not guess PowerShell/SMTC commands: shell quoting strips $variables. "
        "'What is playing?' -> GET /api/music and read current.title.",
    }
