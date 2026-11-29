"""A small registry of other hosts, with a TCP reachability probe.

The reference board watched a handful of servers over ssh and showed live/late/
down from a probe of each host's ssh port.  The Windows host keeps the same
contract without ssh: a name, a host, a port, and a short TCP connect.
"""
from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import json
import os
import shutil
import subprocess

from . import store
from .store import new_id, now_iso

TIMEOUT = 1.2


def _load() -> list[dict[str, Any]]:
    return store.read_json("servers.json", [])


def _probe(server: dict[str, Any]) -> dict[str, Any]:
    host = str(server.get("host") or "").strip()
    try:
        port = int(server.get("port") or 22)
    except (TypeError, ValueError):
        port = 22
    started = time.perf_counter()
    if not host:
        return {**server, "status": "unset", "latency_ms": None, "checked_at": now_iso()}
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT):
            latency = round((time.perf_counter() - started) * 1000, 1)
        return {**server, "status": "live", "latency_ms": latency, "checked_at": now_iso()}
    except OSError as exc:
        return {**server, "status": "down", "latency_ms": None, "checked_at": now_iso(), "error": str(exc)[:160]}


POOL = {}  # id -> last row, so auto-discovered ports stay stable


def _tailscale_peers() -> list[dict[str, Any]]:
    ts = shutil.which("tailscale")
    if not ts:
        return []
    try:
        result = subprocess.run([ts, "status", "--json"], capture_output=True, text=True, timeout=8)
        data = json.loads(result.stdout or "{}")
    except Exception:
        return []
    rows = []
    for peer in (data.get("Peer") or {}).values():
        if not isinstance(peer, dict):
            continue
        addr = (peer.get("Addresses") or [None])[0]
        if addr:
            rows.append({"name": str(peer.get("HostName") or addr).split(".")[0], "host": addr, "port": 22, "kind": "tailnet"})
    return rows


def _machines() -> list[dict[str, Any]]:
    try:
        from . import machine_control
        rows = machine_control.list_machines()
    except Exception:
        return []
    out = []
    for m in rows:
        host = str(m.get("host") or "").strip()
        if host in {"", "local", "127.0.0.1", "localhost"}:
            host = "127.0.0.1"
        if host:
            out.append({"name": str(m.get("name") or host), "host": host, "port": 8001, "kind": "machine"})
    return out


def _containers() -> list[dict[str, Any]]:
    docker = shutil.which("docker")
    if not docker:
        return []
    try:
        result = subprocess.run(
            [docker, "ps", "--format", "{{.Names}}|{{.Ports}}"],
            capture_output=True, text=True, timeout=10,
        )
    except Exception:
        return []
    out = []
    for line in (result.stdout or "").splitlines():
        if "|" not in line:
            continue
        name, ports = line.split("|", 1)
        import re
        found = re.findall(r"(?:0\.0\.0\.0|127\.0\.0\.1|::)?:?(\d+)->", ports)
        for port in found[:2]:
            out.append({"name": name, "host": "127.0.0.1", "port": int(port), "kind": "container"})
    return out


def _discovered() -> list[dict[str, Any]]:
    rows = _machines() + _containers() + _tailscale_peers()
    seen = set()
    out = []
    for row in rows:
        key = (row.get("host"), row.get("port"))
        if key in seen:
            continue
        seen.add(key)
        prior = POOL.get(f"auto:{row['host']}:{row['port']}", {})
        out.append({
            "id": f"auto:{row['host']}:{row['port']}",
            "name": row["name"],
            "host": row["host"],
            "port": row["port"],
            "kind": row["kind"],
            "group": "discovered",
            "notes": "Auto-discovered",
            "discovered": True,
            "created_at": prior.get("created_at") or now_iso(),
        })
    return out


def view() -> dict[str, Any]:
    servers = _load() + _discovered()
    if not servers:
        return {"servers": [], "live": 0, "down": 0, "checked_at": now_iso()}
    with ThreadPoolExecutor(max_workers=min(8, len(servers))) as pool:
        rows = list(pool.map(_probe, servers))
    for row in rows:
        if row.get("discovered"):
            POOL[row["id"]] = row
    rows.sort(key=lambda row: (row.get("status") != "live", str(row.get("name") or "")))
    return {
        "servers": rows,
        "live": sum(1 for row in rows if row["status"] == "live"),
        "down": sum(1 for row in rows if row["status"] == "down"),
        "checked_at": now_iso(),
    }


def apply(body: dict[str, Any]) -> dict[str, Any]:
    op = str(body.get("op") or "").strip()
    servers = _load()

    if op == "save":
        incoming = body.get("server") or {}
        existing = next((item for item in servers if item.get("id") == incoming.get("id")), None)
        name = str(incoming.get("name", (existing or {}).get("name", ""))).strip()
        host = str(incoming.get("host", (existing or {}).get("host", ""))).strip()
        if not name or not host:
            raise ValueError("A server needs a name and a host")
        try:
            port = int(incoming.get("port", (existing or {}).get("port", 22)) or 22)
        except (TypeError, ValueError) as exc:
            raise ValueError("port must be a number") from exc
        if not (0 < port < 65536):
            raise ValueError("port must be between 1 and 65535")
        clean = {
            **(existing or {}),
            "id": (existing or {}).get("id") or new_id(),
            "name": name[:80],
            "host": host[:200],
            "port": port,
            "kind": str(incoming.get("kind", (existing or {}).get("kind", "server")) or "server")[:24],
            "group": str(incoming.get("group", (existing or {}).get("group", "")) or "")[:40],
            "notes": str(incoming.get("notes", (existing or {}).get("notes", "")) or "")[:300],
            "created_at": (existing or {}).get("created_at") or now_iso(),
        }
        if existing:
            servers[servers.index(existing)] = clean
        else:
            servers.append(clean)
        store.write_json("servers.json", servers)
        return {"server": clean}

    if op == "delete":
        identifier = str(body.get("id") or "")
        store.write_json("servers.json", [item for item in servers if item.get("id") != identifier])
        return {"deleted": identifier}

    raise ValueError("Unknown servers action")
