"""Small, truthful integration surface for the local T3 Code server.

T3 owns the coding-agent protocol and provider sessions. Command Centre only
reports whether the local T3 server and the requested provider CLIs exist; it
does not fake provider readiness or duplicate T3's session implementation.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _find_command(command: str) -> str | None:
    path = shutil.which(command)
    if path:
        return path
    for suffix in (".cmd", ".ps1", ".exe"):
        path = shutil.which(f"{command}{suffix}")
        if path:
            return path
    if command == "codex":
        root = Path(__file__).resolve().parents[2]
        bundled = sorted((root / ".run" / "t3-code-command-centre" / "tools" / "codex").glob("*\bin\codex.exe"), reverse=True)
        if bundled:
            return str(bundled[0])
    return None


def _probe(command: str, args: list[str]) -> dict[str, Any]:
    path = _find_command(command)
    if not path:
        return {"installed": False, "path": None, "version": None}
    try:
        executable = path
        executable_args = list(args)
        if path.lower().endswith(".ps1"):
            executable = shutil.which("powershell.exe") or "powershell.exe"
            executable_args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path, *args]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        result = subprocess.run(
            [executable, *executable_args],
            capture_output=True,
            text=True,
            timeout=4,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        text = (result.stdout or result.stderr).strip().splitlines()
        return {
            "installed": True,
            "path": path,
            "version": text[0][:160] if text else None,
            "ready": result.returncode == 0,
        }
    except Exception as exc:
        return {"installed": True, "path": path, "version": None, "ready": False, "error": str(exc)}


def status(host: str | None = None, scheme: str = "http") -> dict[str, Any]:
    configured_url = os.getenv("COMMAND_CENTRE_T3_URL", "").strip()
    if configured_url:
        url = configured_url.rstrip("/")
    else:
        # T3 Code runs on Windows loopback. Browsers block an HTTP iframe
        # inside the HTTPS deck, so expose T3 over Tailscale Serve on this
        # machine (https://<host>:3774) and point the iframe there.
        tailnet = os.getenv("COMMAND_CENTRE_T3_TAILNET", "chris.perch-kingsnake.ts.net:3774").strip()
        url = f"https://{tailnet}" if tailnet else f"{scheme}://{host or '127.0.0.1'}:3773"
    cached_t3 = os.path.join(os.path.expanduser("~"), ".t3", "runtime", "versions", "0.1.9", "t3.exe")
    t3_command = shutil.which("t3") or (cached_t3 if os.path.isfile(cached_t3) else None)
    providers = {
        "codex": _probe("codex", ["--version"]),
        "claude": _probe("claude", ["--version"]),
        "opencode": _probe("opencode", ["--version"]),
    }
    return {
        "enabled": os.getenv("COMMAND_CENTRE_T3_ENABLED", "true").lower() in {"1", "true", "yes", "on"},
        "url": url,
        "server_command": t3_command,
        "providers": providers,
        "source": "T3 Code server",
    }


_pair_cache = {"t": 0.0, "url": None}
_HOST_BASE = str(Path(__file__).resolve().parents[2] / ".run" / "t3-code-command-centre")
_T3_PUBLIC_URL = os.getenv("COMMAND_CENTRE_T3_TAILNET", "chris.perch-kingsnake.ts.net:3774").strip()
_T3_BASE_URL = f"https://{_T3_PUBLIC_URL}" if _T3_PUBLIC_URL else "http://127.0.0.1:3773"


def _host_pairing_url() -> str | None:
    """Mint a fresh, long-lived pairing URL from the host Hivedeck T3 server."""
    import time

    if _pair_cache["url"] and time.time() - _pair_cache["t"] < 240:
        return _pair_cache["url"]
    try:
        result = subprocess.run(
            [
                "C:\\Users\\thech\\.t3\\runtime\\versions\\0.1.9\\t3.exe",
                "auth", "pairing", "create",
                "--base-dir", _HOST_BASE,
                "--ttl", "30d",
                "--base-url", _T3_BASE_URL,
            ],
            capture_output=True,
            text=True,
            timeout=12,
            stdin=subprocess.DEVNULL,
        )
        matches = re.findall(r"Pair URL:\s*(https?://[^\s]+)", (result.stdout or "") + (result.stderr or ""))
        if matches:
            url = matches[-1].strip()
            _pair_cache.update(t=time.time(), url=url)
            return url
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return None


def _docker_pairing_url() -> str | None:
    """Mint a fresh short-lived pairing URL from the containerised Hivedeck T3."""
    import time

    if _pair_cache["url"] and time.time() - _pair_cache["t"] < 240:
        return _pair_cache["url"]
    try:
        result = subprocess.run(
            [
                "docker", "exec", "hivedeck-t3",
                "t3", "auth", "pairing", "create",
                "--ttl", "30d",
                "--base-url", _T3_BASE_URL,
            ],
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
        matches = re.findall(r"Pair URL:\s*(https?://[^\s]+)", (result.stdout or "") + (result.stderr or ""))
        if matches:
            url = matches[-1].strip()
            _pair_cache.update(t=time.time(), url=url)
            return url
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return None


def pairing_url(local: bool = False) -> str | None:
    """Read the current T3 handoff only for an already authenticated device."""
    if local:
        fresh = _host_pairing_url()
        if fresh:
            return fresh
    else:
        container = _docker_pairing_url()
        if container:
            return container
    logs_root = Path(__file__).resolve().parents[2] / "logs"
    try:
        # T3 can be launched by the unified launcher (timestamped folder) or
        # directly by run-t3.ps1 (logs/t3). Always use the newest runtime log;
        # otherwise a stale one-time token is handed to the browser.
        log_files = sorted(logs_root.glob("*/t3.out.log"), key=lambda item: item.stat().st_mtime, reverse=True)
        for log_file in log_files:
            text = log_file.read_text(encoding="utf-8", errors="replace")
            matches = re.findall(r"Pairing URL:\s*(https?://[^\s]+)", text)
            if matches:
                chosen = matches[-1].strip()
                if local:
                    # Rewrite to the HTTPS Tailscale origin so the iframe can
                    # load it (mixed-content would block http:// inside https://).
                    parsed = urlparse(chosen)
                    fragment = "#" + parsed.fragment if parsed.fragment else ""
                    return f"{_T3_BASE_URL}{parsed.path}{fragment}"
                return chosen
    except (OSError, ValueError):
        return None
    return None
