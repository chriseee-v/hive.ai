#!/usr/bin/env python3
"""Hivedeck MCP Server — exposes Hivedeck controls as MCP tools.

Works with T3 Code, Claude Desktop, Cursor, and any MCP-compatible client.
Transport: stdio (default) for desktop apps.

Environment:
  HIVEDECK_API  API base URL (default: http://127.0.0.1:8787/api)
  HIVEDECK_TOKEN  Optional auth token (for remote access)
  HIVEDECK_MACHINE  Default target machine (default: local)

Tools accept an optional "machine" parameter to target a specific machine.
Use hivedeck_machines to list available machines.

Install on any machine:
  bash:     curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash
  windows:  powershell -ExecutionPolicy Bypass -File install-mcp.ps1
"""
from __future__ import annotations

import json
import os
import urllib.parse
import httpx
from mcp.server.mcpserver import MCPServer

API = os.environ.get("HIVEDECK_API", "http://127.0.0.1:8787/api").rstrip("/")
TOKEN = os.environ.get("HIVEDECK_TOKEN", "").strip()
DEFAULT_MACHINE = os.environ.get("HIVEDECK_MACHINE", "local")

_client = httpx.AsyncClient(
    timeout=httpx.Timeout(30, connect=10),
    limits=httpx.Limits(max_connections=20),
    headers={"Authorization": f"Bearer {TOKEN}"} if TOKEN else {},
)


async def api(method: str, path: str, body=None):
    url = f"{API}{path}"
    try:
        if method == "GET":
            r = await _client.get(url, params=body)
        elif method == "POST":
            r = await _client.post(url, json=body)
        else:
            r = await _client.request(method, url, json=body)
        try:
            return r.status_code, r.json()
        except Exception:
            return r.status_code, {"text": r.text[:500]}
    except Exception as e:
        return 0, {"error": str(e)}


def text(s: str) -> str:
    return s


async def shell_on(machine: str, command: str, timeout: int = 60) -> str:
    """Run a shell command on a specific machine via the hub."""
    code, data = await api("POST", f"/devices/{machine}/shell", {"command": command, "timeout": timeout})
    if code != 200:
        return f"Error ({code}): {data}"
    out = data.get("stdout", "")
    err = data.get("stderr", "")
    rc = data.get("exit_code", "?")
    result = f"exit_code: {rc}\n"
    if out:
        result += f"stdout:\n{out}\n"
    if err:
        result += f"stderr:\n{err}\n"
    if data.get("timed_out"):
        result += "[TIMED OUT]"
    return result


mcp = MCPServer("hivedeck")


@mcp.tool()
async def hivedeck_machines() -> str:
    """List all machines connected to Hivedeck with their status."""
    code, data = await api("GET", "/machines")
    if code != 200:
        return f"Error: {data}"
    lines = []
    for m in data.get("machines", []):
        lines.append(f"  {m.get('id','?'):12s} {m.get('name','?'):24s} {'online' if m.get('online') else 'offline':8s} {m.get('os','')}")
    return "\n".join(lines) if lines else "No machines found"


@mcp.tool()
async def hivedeck_status(machine: str = "") -> str:
    """Overall Hivedeck system status: machines, music, PS5. Optional: target machine."""
    m = machine or DEFAULT_MACHINE
    code, machines = await api("GET", "/machines")
    code2, music = await api("GET", "/music")
    code3, ps5 = await api("GET", "/ps5")
    lines = ["=== Hivedeck Status ==="]
    for mm in (machines.get("machines") or []):
        lines.append(f"  {mm.get('id','?'):12s} {mm.get('name','?'):20s} {'online' if mm.get('online') else 'offline'}")
    lines.append(f"\nMusic: {music.get('status','?')} (available={music.get('available')})")
    if music.get("current"):
        lines.append(f"  Now: {music['current'].get('title','?')}")
    lines.append(f"PS5: {ps5.get('state','?')} reachable={ps5.get('reachable')} paired={ps5.get('account_paired')}")
    # Also get target machine status
    code4, status = await api("GET", f"/devices/{m}/status" if m != "local" else "/devices/2/status")
    if code4 == 200 and isinstance(status, dict):
        lines.append(f"\nTarget machine ({m}): CPU={status.get('cpu_percent','?')}% MEM={status.get('memory',{}).get('percent','?')}%")
    return "\n".join(lines)


@mcp.tool()
async def hivedeck_shell(command: str, machine: str = "", timeout: int = 60) -> str:
    """Run a shell command on a specific machine (or default). Returns stdout/stderr/exit code."""
    m = machine or DEFAULT_MACHINE
    # Map 'local' to device id 2 (the Windows agent) for shell commands
    # The hub uses device_id (int) for shell, machines use string ids
    device_id = 2 if m in ("local", "hive-2", "") else m
    try:
        device_id = int(device_id)
    except (ValueError, TypeError):
        pass
    code, data = await api("POST", f"/devices/{device_id}/shell", {"command": command, "timeout": timeout})
    if code != 200:
        return f"Error ({code}): {data}"
    out = data.get("stdout", "")
    err = data.get("stderr", "")
    rc = data.get("exit_code", "?")
    result = f"exit_code: {rc}\n"
    if out:
        result += f"stdout:\n{out}\n"
    if err:
        result += f"stderr:\n{err}\n"
    if data.get("timed_out"):
        result += "[TIMED OUT]"
    return result


@mcp.tool()
async def hivedeck_music_state() -> str:
    """What's playing, queue, volume, speakers."""
    code, data = await api("GET", "/music")
    if not data.get("available"):
        return "Music server unavailable"
    lines = [f"Status: {data.get('status')}"]
    if data.get("current"):
        c = data["current"]
        lines.append(f"Playing: {c.get('title','?')} ({c.get('duration',0)}s, pos={c.get('pos',0):.0f}s)")
    lines.append(f"Queue: {len(data.get('queue',[]))} tracks")
    lines.append(f"Master volume: {data.get('master',0)}%")
    if data.get("error"):
        lines.append(f"Error: {data['error']}")
    return "\n".join(lines)


@mcp.tool()
async def hivedeck_music_play(query: str) -> str:
    """Search and play a song by name or URL."""
    if not query.startswith("http"):
        code, data = await api("GET", f"/music/search?q={urllib.parse.quote(query)}")
        results = data.get("results", data.get("items", [])) if code == 200 else []
        if not results:
            return f"No results for: {query}"
        url = results[0].get("url", "")
        title = results[0].get("title", query)
    else:
        url = query
        title = query
    code, data = await api("POST", "/music", {"op": "add", "url": url})
    if code != 200:
        return f"Failed to add: {data}"
    code, data = await api("POST", "/music", {"op": "play"})
    return f"Playing: {title}"


@mcp.tool()
async def hivedeck_music_pause() -> str:
    """Pause music playback."""
    code, data = await api("POST", "/music", {"op": "pause"})
    return "Paused" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_music_next() -> str:
    """Skip to next track."""
    code, data = await api("POST", "/music", {"op": "next"})
    return "Next track" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_music_prev() -> str:
    """Previous track."""
    code, data = await api("POST", "/music", {"op": "prev"})
    return "Previous track" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_music_stop() -> str:
    """Stop music playback."""
    code, data = await api("POST", "/music", {"op": "stop"})
    return "Stopped" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_music_volume(volume: int) -> str:
    """Set master volume (0-100)."""
    code, data = await api("POST", "/music", {"op": "master", "value": volume})
    return f"Volume set to {volume}%" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_music_search(query: str) -> str:
    """Search for songs."""
    code, data = await api("GET", f"/music/search?q={urllib.parse.quote(query)}")
    if code != 200:
        return f"Search failed: {data}"
    results = data.get("results", data.get("items", []))
    lines = [f"{r.get('title','?')}  —  {r.get('url','')}" for r in (results or [])[:10]]
    return "\n".join(lines) if lines else "No results"


@mcp.tool()
async def hivedeck_music_devices() -> str:
    """List audio output devices."""
    code, data = await api("GET", "/music/devices")
    devs = data.get("devices", []) if isinstance(data, dict) else []
    lines = [f"{d.get('id','?'):40s} {d.get('name','?')}" for d in devs]
    return "\n".join(lines) if lines else "No devices"


@mcp.tool()
async def hivedeck_lights_on() -> str:
    """Turn lights on."""
    code, data = await api("POST", "/lights", {"on": True})
    return "Lights on" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_lights_off() -> str:
    """Turn lights off."""
    code, data = await api("POST", "/lights", {"on": False})
    return "Lights off" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_ps5_status() -> str:
    """PS5 status (state, reachable, paired)."""
    code, data = await api("GET", "/ps5")
    return json.dumps(data, indent=2, default=str)


@mcp.tool()
async def hivedeck_ps5_home() -> str:
    """Go to PS5 home screen."""
    code, data = await api("POST", "/ps5/action", {"op": "go_home"})
    return "PS5 home" if code == 200 else f"Failed: {data}"


@mcp.tool()
async def hivedeck_tasks_list() -> str:
    """List recent tasks."""
    code, data = await api("GET", "/tasks")
    tasks = data if isinstance(data, list) else data.get("tasks", [])
    lines = [f"{t.get('id','?')[:8]}  {t.get('status','?'):12s}  {(t.get('prompt','') or '')[:60]}" for t in tasks[:20]]
    return "\n".join(lines) if lines else "No tasks"


@mcp.tool()
async def hivedeck_services() -> str:
    """Full catalog of Hivedeck services and API endpoints."""
    code, data = await api("GET", "/system/services")
    lines = []
    for s in data.get("services", []):
        lines.append(f"\n=== {s['name']} ({s['tab']}) ===")
        lines.append(f"  {s['answers']}")
        for k, v in s.get("endpoints", {}).items():
            lines.append(f"    {k}: {v}")
    lines.append(f"\nHint: {data.get('hint','')}")
    return "\n".join(lines)


@mcp.tool()
async def hivedeck_windows_list(machine: str = "") -> str:
    """List open windows on a machine."""
    m = machine or DEFAULT_MACHINE
    device_id = 2 if m in ("local", "hive-2", "") else m
    code, data = await api("GET", f"/machines/{device_id}/windows" if str(device_id).isdigit() else f"/devices/{device_id}/windows")
    if code != 200:
        return f"Error ({code}): {data}"
    wins = data.get("windows", data) if isinstance(data, dict) else data
    lines = [f"  [{w.get('id','?')}] {w.get('title','?')} ({w.get('process','?')})" for w in (wins if isinstance(wins, list) else [])]
    return "\n".join(lines[:30]) if lines else "No windows found"


@mcp.tool()
async def hivedeck_windows_action(handle: str, action: str, machine: str = "") -> str:
    """Perform an action on a window: focus, minimize, close, maximize."""
    m = machine or DEFAULT_MACHINE
    device_id = 2 if m in ("local", "hive-2", "") else m
    code, data = await api("POST", f"/machines/{device_id}/windows/{handle}/{action}")
    return f"{action} on window {handle}: {'OK' if code == 200 else f'Failed ({code}): {data}'}"


@mcp.tool()
async def hivedeck_audio_state(machine: str = "") -> str:
    """Get audio volume/mute state for a machine."""
    m = machine or DEFAULT_MACHINE
    device_id = 2 if m in ("local", "hive-2", "") else m
    code, data = await api("GET", f"/machines/{device_id}/audio")
    if code != 200:
        return f"Error ({code}): {data}"
    return json.dumps(data, indent=2, default=str)


@mcp.tool()
async def hivedeck_audio_set(volume: int = -1, mute: bool = False, machine: str = "") -> str:
    """Set audio volume (0-100) and/or mute. Use volume=-1 to skip volume change."""
    m = machine or DEFAULT_MACHINE
    device_id = 2 if m in ("local", "hive-2", "") else m
    body = {}
    if volume >= 0:
        body["volume"] = volume
    body["muted"] = mute
    code, data = await api("POST", f"/machines/{device_id}/audio", body)
    return f"Audio updated: {data}" if code == 200 else f"Failed ({code}): {data}"


if __name__ == "__main__":
    import asyncio
    asyncio.run(mcp.run_stdio_async())
