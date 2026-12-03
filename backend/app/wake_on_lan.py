"""Wake-on-LAN support.

A magic packet must be sent from a device that is on the same Layer-2 LAN as the
target and powered on while the target is asleep. This module sends the packet
from the host running Hivedeck (works when the backend host itself is the sender,
e.g. a Pi/always-on box) and stores target configuration locally.

Config file: .run/wol.json
"""
from __future__ import annotations

import json
import os
import socket
import struct
import threading
from pathlib import Path
from typing import Any


_lock = threading.Lock()


def _path() -> Path:
    p = Path(os.getenv("COMMAND_CENTRE_WOL_FILE", "").strip()
             or (Path(__file__).resolve().parents[2] / ".run" / "wol.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"targets": {}}
    except (OSError, json.JSONDecodeError):
        return {"targets": {}}


def _save(data: dict[str, Any]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(p)
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def _normalize_mac(mac: str) -> tuple[str, bytes]:
    raw = str(mac or "").strip().replace("-", ":").replace(".", ":")
    parts = [p for p in raw.split(":") if p]
    if len(parts) != 6 or any(len(p) != 2 for p in parts):
        raise ValueError("Invalid MAC address (expected 6 hex octets, e.g. 14:85:7F:23:15:3B)")
    octets = bytes(int(p, 16) for p in parts)
    return ":".join(p.upper() for p in parts), octets


def targets() -> dict[str, Any]:
    with _lock:
        data = _load()
    return data.get("targets", {})


def set_target(name: str, mac: str, broadcast: str = "255.255.255.255", port: int = 9,
               ip: str = "", note: str = "") -> dict[str, Any]:
    name = str(name or "").strip()[:80]
    if not name:
        raise ValueError("name is required")
    mac_norm, _ = _normalize_mac(mac)
    with _lock:
        data = _load()
        data.setdefault("targets", {})[name] = {
            "mac": mac_norm,
            "broadcast": str(broadcast or "255.255.255.255").strip(),
            "port": int(port) if 1 <= int(port) <= 65535 else 9,
            "ip": str(ip or "").strip(),
            "note": str(note or "")[:300],
            "updated_at": int(__import__("time").time()),
        }
        _save(data)
    return data["targets"][name]


def remove_target(name: str) -> bool:
    with _lock:
        data = _load()
        if name in data.get("targets", {}):
            del data["targets"][name]
            _save(data)
            return True
    return False


def magic_packet(mac: str) -> bytes:
    _, octets = _normalize_mac(mac)
    return b"\xff" * 6 + octets * 16


def wake(name: str = "", mac: str = "", broadcast: str = "", port: int = 0) -> dict[str, Any]:
    """Send a WoL magic packet. Supply a saved target name or explicit mac."""
    cfg = {}
    if name:
        cfg = targets().get(name) or {}
        if not cfg:
            raise ValueError(f"Unknown wake target: {name}")
    target_mac = mac or cfg.get("mac", "")
    if not target_mac:
        raise ValueError("mac is required (or configure a named target)")
    mac_norm, _ = _normalize_mac(target_mac)
    dest = broadcast or cfg.get("broadcast") or "255.255.255.255"
    dest_port = int(port or cfg.get("port") or 9)

    sender_url = os.getenv("COMMAND_CENTRE_WOL_SENDER_URL", "").strip().rstrip("/")
    if sender_url:
        # An always-on sender on the target LAN does the broadcast for us.
        import urllib.error
        import urllib.request
        body = json.dumps({"mac": mac_norm, "broadcast": dest, "port": dest_port}).encode()
        headers = {"Content-Type": "application/json"}
        token = os.getenv("COMMAND_CENTRE_WOL_SENDER_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(sender_url + "/wake", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read() or b"{}")
            return {"ok": True, "mac": mac_norm, "sent_to": data.get("sent_to", [sender_url]),
                    "sender": sender_url, "note": "Magic packet sent by the LAN sender."}
        except Exception as exc:
            detail = exc.read()[:300].decode(errors="replace") if isinstance(exc, urllib.error.HTTPError) else str(exc)
            raise ValueError(f"LAN sender failed: {detail}")

    packet = magic_packet(mac_norm)

    sent: list[str] = []
    errors: list[str] = []
    # IPv4 limited broadcast + directed/subnet broadcast both reach the LAN.
    addresses = [dest]
    if dest not in ("255.255.255.255", "<broadcast>"):
        addresses.append("255.255.255.255")
    for addr in dict.fromkeys(addresses):
        for family in (socket.AF_INET,):
            try:
                sock = socket.socket(family, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(packet, (addr, dest_port))
                sock.close()
                sent.append(f"{addr}:{dest_port}")
            except Exception as exc:
                errors.append(f"{addr}: {exc}")
    return {
        "ok": bool(sent),
        "mac": mac_norm,
        "sent_to": sent,
        "errors": errors,
        "note": ("Magic packet sent. The target must have WoL enabled in BIOS/UEFI and in its NIC driver, "
                 "and the sender must be on the same Layer-2 LAN."),
    }
