"""Windows snapclient output-device selection for the Music tab.

The snapclient is the speaker that actually plays the synced stream. Its device is
chosen at launch, so changing it means restarting the client with a new `-s` value.
The choice is written to deploy/music/data/device; the scheduled watchdog reads the
same file, so the choice survives a client crash or a backend restart.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

_REPO = Path(__file__).resolve().parents[2]
_EXE = Path(
    os.environ.get("COMMAND_CENTRE_SNAPCLIENT_EXE")
    or str(_REPO / ".run" / "music" / "snapclient" / "snapclient.exe")
)
_DEVICE_FILE = Path(
    os.environ.get("COMMAND_CENTRE_MUSIC_DEVICE_FILE")
    or str(_REPO / "deploy" / "music" / "data" / "device")
)
_STREAM_PORT = int(os.environ.get("COMMAND_CENTRE_MUSIC_STREAM_PORT", "1704"))
_LINE = re.compile(r"^\s*(\d+):\s*(.+?)\s*$")


def installed() -> bool:
    return _EXE.is_file()


def devices() -> list[dict[str, str]]:
    """The PCM devices snapclient.exe --list reports on this PC."""
    if not installed():
        return []
    try:
        output = subprocess.run(
            [str(_EXE), "--list"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found: list[dict[str, str]] = []
    pending: str | None = None
    for line in output.splitlines():
        match = _LINE.match(line)
        if match:
            pending = match.group(2).strip()
            continue
        name = line.strip()
        if pending and name:
            found.append({"id": pending, "name": name})
            pending = None
    return found


def current() -> str:
    try:
        return _DEVICE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def status() -> dict[str, Any]:
    rows = devices()
    chosen = current()
    running = any(
        proc.info.get("name", "").lower() == "snapclient.exe"
        for proc in psutil.process_iter(["name"])
    )
    return {
        "installed": installed(),
        "devices": rows,
        "device": chosen or "default",
        "running": running,
        "stream_port": _STREAM_PORT,
    }


def _server_address() -> str:
    for interface in psutil.net_if_addrs().values():
        for address in interface:
            if address.family == psutil.AF_LINK or not getattr(address, "address", None):
                continue
            ip = str(address.address)
            if ip.startswith(("127.", "169.254.", "172.1")) or ":" in ip:
                continue
            return ip
    return "127.0.0.1"


def set_device(value: str) -> dict[str, Any]:
    """Validate, persist, then restart snapclient on the chosen output."""
    if not installed():
        raise ValueError("snapclient is not installed on this PC")
    wanted = str(value or "").strip()
    if not wanted:
        raise ValueError("which output?")
    allowed = {row["id"] for row in devices()} | {"default"}
    if wanted not in allowed:
        raise ValueError("that output is not available on this PC")
    _DEVICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _DEVICE_FILE.write_text(wanted + "\n", encoding="utf-8")
    for proc in list(psutil.process_iter(["name"])):
        if proc.info.get("name", "").lower() == "snapclient.exe":
            try:
                proc.terminate()
            except psutil.Error:
                pass
    time.sleep(1.0)
    args = [
        str(_EXE),
        "--hostID", "this-pc",
        "-s", wanted,
        "--logsink", "stderr",
        "--logfilter", "*:notice",
        f"tcp://{_server_address()}:{_STREAM_PORT}",
    ]
    subprocess.Popen(
        args,
        cwd=str(_EXE.parent),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"ok": True, "device": wanted, "name": next(
        (row["name"] for row in devices() if row["id"] == wanted), wanted
    )}
