"""Real Windows VPN and device-presence checks; unavailable tools stay explicit."""
from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any


def _run(command: list[str]) -> tuple[int, str, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        return result.returncode, result.stdout, result.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def status() -> dict[str, Any]:
    tailscale = shutil.which("tailscale.exe") or shutil.which("tailscale")
    if tailscale:
        code, stdout, stderr = _run([tailscale, "status", "--json"])
        if code == 0:
            try:
                data = json.loads(stdout)
                self_node = data.get("Self") if isinstance(data, dict) else None
                peers = data.get("Peer", {}) if isinstance(data, dict) else {}
                connected = [
                    {
                        "id": key,
                        "name": str(value.get("HostName") or value.get("DNSName") or key),
                        "online": bool(value.get("Online")),
                        "address": (value.get("TailscaleIPs") or [None])[0],
                        "last_seen": value.get("LastSeen"),
                    }
                    for key, value in peers.items()
                    if isinstance(value, dict)
                ]
                return {
                    "provider": "tailscale",
                    "installed": True,
                    "connected": bool(data.get("BackendState") == "Running"),
                    "self": {"name": (self_node or {}).get("HostName"), "addresses": (self_node or {}).get("TailscaleIPs", [])},
                    "peers": connected,
                    "error": None,
                }
            except json.JSONDecodeError as exc:
                return {"provider": "tailscale", "installed": True, "connected": False, "peers": [], "error": f"Tailscale returned invalid JSON: {exc}"}
        return {"provider": "tailscale", "installed": True, "connected": False, "peers": [], "error": stderr.strip() or "Tailscale is installed but not connected"}

    wireguard = shutil.which("wg.exe") or shutil.which("wg")
    if wireguard:
        code, stdout, stderr = _run([wireguard, "show", "all", "dump"])
        return {
            "provider": "wireguard",
            "installed": True,
            "connected": code == 0 and bool(stdout.strip()),
            "peers": [],
            "error": None if code == 0 else stderr.strip() or "WireGuard status is unavailable",
        }

    return {
        "provider": None,
        "installed": False,
        "connected": False,
        "peers": [],
        "error": "No Tailscale or WireGuard command was found on this Windows host.",
    }
