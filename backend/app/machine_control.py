"""Local machine monitoring and control: processes, browser tabs (CDP), screen frames."""
from __future__ import annotations

import base64
import io
import json
import os
import platform
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

import psutil

from .errors import WorkerError


def machine_info() -> dict[str, Any]:
    return {
        "id": "local",
        "name": socket.gethostname(),
        "host": "local",
        "os": f"{platform.system()} {platform.release()}",
        "online": True,
        "kind": "this_pc",
    }


# Remote machines can be declared in .env as a JSON list, e.g.
#   COMMAND_CENTRE_MACHINES=[{"id":"pi","name":"Pi","host":"10.10.141.60"}]
# Machines connected through the cloud hub are discovered from its device API.
HUB_URL = os.getenv("COMMAND_CENTRE_HUB_URL", "http://127.0.0.1:8787").rstrip("/")
_MACHINES_ENV = os.getenv("COMMAND_CENTRE_MACHINES", "").strip()


def _configured_machines() -> list[dict[str, Any]]:
    if not _MACHINES_ENV:
        return []
    try:
        raw = json.loads(_MACHINES_ENV)
    except ValueError:
        return []
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("id") or not item.get("host"):
            continue
        result.append({
            "id": str(item["id"]),
            "name": str(item.get("name") or item["host"]),
            "host": str(item["host"]),
            "os": str(item.get("os") or "remote"),
            "online": True,
            "kind": str(item.get("kind") or "remote_machine"),
            "source": "configured",
        })
    return result


_hub_token_cache: dict[str, Any] = {"token": "", "until": 0.0}


def _hub_token() -> str:
    """The hub's device registry needs an admin bearer token."""
    import time

    token = os.getenv("COMMAND_CENTRE_HUB_TOKEN", "").strip()
    if token:
        return token
    if _hub_token_cache["token"] and _hub_token_cache["until"] > time.monotonic():
        return _hub_token_cache["token"]
    user = os.getenv("COMMAND_CENTRE_HUB_USER", "").strip()
    password = os.getenv("COMMAND_CENTRE_HUB_PASSWORD", "").strip()
    if not user or not password:
        return ""
    request = urllib.request.Request(
        f"{HUB_URL}/api/auth/login",
        data=json.dumps({"username": user, "password": password}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=4) as response:
        token = str(json.loads(response.read().decode("utf-8")).get("access_token") or "")
    _hub_token_cache.update({"token": token, "until": time.monotonic() + 1800})
    return token


def _hub_machines(owner_email: str | None = None) -> list[dict[str, Any]]:
    token = _hub_token()
    if not token:
        return []
    headers = {"Authorization": f"Bearer {token}"}
    email = (owner_email or "").strip().lower()
    url = f"{HUB_URL}/api/devices"
    if email:
        url += f"?owner_email={urllib.parse.quote(email)}"
    try:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=2.5) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return []
    devices = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(devices, list):
        return []
    result: list[dict[str, Any]] = []
    for device in devices:
        if not isinstance(device, dict) or not device.get("id"):
            continue
        if device.get("is_enabled") is False:
            continue
        result.append({
            "id": f"hive-{device['id']}",
            "name": str(device.get("name") or f"hive-{device['id']}"),
            "host": str(device.get("last_ip") or ""),
            "os": "hive agent",
            "online": bool(device.get("is_online")),
            "kind": "hive_agent",
            "source": "hive",
            "capabilities": device.get("capabilities") or [],
            "last_seen_at": device.get("last_seen_at"),
        })
    return result


def list_machines(owner_email: str | None = None) -> list[dict[str, Any]]:
    """Machines visible to the requesting tenant.

    Hub devices are filtered by owner_email when provided. Configured machines
    are only shown to the owner (global env config). The synthetic local row is
    only shown when there is no tenant filter (owner/local context).
    """
    email = (owner_email or "").strip().lower()
    hub_machines = _hub_machines(email) if email else _hub_machines()
    seen: set[str] = set()
    machines: list[dict[str, Any]] = []

    if hub_machines:
        local = machine_info()
        primary = os.getenv("COMMAND_CENTRE_PRIMARY_DEVICE_ID", "").strip()
        main_agent = next((a for a in hub_machines if a["id"] == f"hive-{primary}"), None)
        if main_agent is None:
            main_agent = next((a for a in hub_machines if "shell" in (a.get("capabilities") or [])), hub_machines[0])
        merged = {
            **local,
            **main_agent,
            "id": main_agent["id"],
            "name": main_agent.get("name") or local["name"],
            "kind": "this_pc",
            "source": "hive",
            "online": bool(main_agent.get("online")) or bool(local.get("online")),
        }
        machines.append(merged)
        seen.add(merged["id"])
        for other in hub_machines:
            if other["id"] not in seen:
                seen.add(other["id"])
                machines.append(other)
    elif not email:
        local = machine_info()
        machines.append(local)
        seen.add(local["id"])

    # Configured machines are global env config; only owner/local no-tenant context sees them.
    if not email:
        for item in _configured_machines():
            if item["id"] not in seen:
                seen.add(item["id"])
                machines.append(item)
    return machines


def find_machine(machine_id: str, owner_email: str | None = None) -> dict[str, Any]:
    for item in list_machines(owner_email):
        if item["id"] == machine_id:
            return item
    raise WorkerError(f"Unknown machine: {machine_id}")


def _remote_request(machine: dict[str, Any], path: str, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    host = str(machine.get("host") or "").strip()
    if not host or host in {"127.0.0.1", "localhost"}:
        raise WorkerError(f"Machine {machine['name']} has no directly reachable host for this action")
    url = f"http://{host}:8001{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise WorkerError(f"Could not reach {machine['name']} at {host}: {exc}") from exc


def audio_state(machine_id: str, owner_email: str | None = None) -> dict[str, Any]:
    machine = find_machine(machine_id, owner_email)
    if machine["id"] == "local":
        from . import windows_audio
        return windows_audio.state()
    return _remote_request(machine, "/api/windows/audio")


def set_audio(machine_id: str, *, volume: float | None = None, muted: bool | None = None, owner_email: str | None = None) -> dict[str, Any]:
    machine = find_machine(machine_id, owner_email)
    if volume is None and muted is None:
        raise WorkerError("Provide volume and/or muted")
    if machine["id"] == "local":
        from . import windows_audio
        if volume is not None:
            windows_audio.set_volume(volume)
        if muted is not None:
            windows_audio.set_mute(muted)
        return windows_audio.state()
    if volume is not None:
        _remote_request(machine, "/api/windows/audio/volume", "POST", {"value": volume})
    if muted is not None:
        _remote_request(machine, "/api/windows/audio/mute", "POST", {"muted": muted})
    return audio_state(machine_id, owner_email)


def _mem_mb(bytes_value: int | float) -> float:
    return round(float(bytes_value) / (1024 * 1024), 1)


def list_processes(query: str = "", limit: int = 300) -> list[dict[str, Any]]:
    query_l = query.strip().lower()
    procs: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "username", "memory_info", "cpu_percent", "cmdline", "create_time", "status"]):
        try:
            info = proc.info
            name = str(info.get("name") or "")
            cmdline = info.get("cmdline") or []
            cmd = " ".join(cmdline) if isinstance(cmdline, list) else str(cmdline)
            mem = info.get("memory_info")
            rss = int(getattr(mem, "rss", 0) or 0)
            item = {
                "pid": int(info.get("pid") or 0),
                "name": name,
                "username": str(info.get("username") or ""),
                "memory_mb": _mem_mb(rss),
                "memory_bytes": rss,
                "cpu_percent": float(info.get("cpu_percent") or 0.0),
                "status": str(info.get("status") or ""),
                "cmdline": cmd[:500],
                "create_time": info.get("create_time"),
            }
            if query_l and query_l not in name.lower() and query_l not in cmd.lower() and query_l not in str(item["pid"]):
                continue
            procs.append(item)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    procs.sort(key=lambda p: (p["memory_bytes"], p["cpu_percent"]), reverse=True)
    return procs[: max(1, min(limit, 1000))]


def kill_process(pid: int) -> dict[str, Any]:
    if pid <= 0:
        raise WorkerError("A valid process id is required")
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess as exc:
        raise WorkerError(f"Process {pid} is not running") from exc
    name = proc.name()
    try:
        proc.terminate()
        try:
            proc.wait(timeout=3)
            return {"pid": pid, "name": name, "killed": True, "signal": "terminate"}
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
            return {"pid": pid, "name": name, "killed": True, "signal": "kill"}
    except psutil.AccessDenied as exc:
        raise WorkerError(f"Access denied when trying to close {name} ({pid}). Try running as administrator.") from exc
    except psutil.NoSuchProcess:
        return {"pid": pid, "name": name, "killed": True, "signal": "gone"}


CDP_PORTS = (9222, 9223, 9229, 9333)


def _cdp_get(port: int, path: str, timeout: float = 1.2) -> Any:
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read().decode("utf-8", errors="replace")
    return json.loads(data)


def _find_cdp_port() -> int | None:
    for port in CDP_PORTS:
        try:
            _cdp_get(port, "/json/version", timeout=0.6)
            return port
        except Exception:
            continue
    # try /json/list as fallback
    for port in CDP_PORTS:
        try:
            data = _cdp_get(port, "/json/list", timeout=0.6)
            if isinstance(data, list):
                return port
        except Exception:
            continue
    return None


def list_browser_tabs() -> dict[str, Any]:
    port = _find_cdp_port()
    if port is None:
        return {
            "available": False,
            "port": None,
            "tabs": [],
            "hint": "Start Chrome or Edge with remote debugging enabled, e.g. chrome.exe --remote-debugging-port=9222",
        }
    try:
        targets = _cdp_get(port, "/json/list")
    except Exception as exc:
        return {"available": False, "port": port, "tabs": [], "hint": str(exc)}
    tabs = []
    for t in targets if isinstance(targets, list) else []:
        if str(t.get("type", "")) != "page":
            continue
        tabs.append(
            {
                "id": str(t.get("id", "")),
                "title": str(t.get("title", "")),
                "url": str(t.get("url", "")),
                "favicon": t.get("favIconUrl"),
                "webSocketDebuggerUrl": t.get("webSocketDebuggerUrl"),
                "devtoolsFrontendUrl": t.get("devtoolsFrontendUrl"),
            }
        )
    return {"available": True, "port": port, "tabs": tabs, "count": len(tabs)}


def close_browser_tab(target_id: str) -> dict[str, Any]:
    port = _find_cdp_port()
    if port is None:
        raise WorkerError("No browser with remote debugging (CDP) was found on ports 9222/9223/9229/9333")
    target_id = str(target_id).strip()
    if not target_id:
        raise WorkerError("A browser tab id is required")
    # /json/close/<id> returns "Target is closing" on success
    try:
        url = f"http://127.0.0.1:{port}/json/close/{target_id}"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        return {"closed": True, "id": target_id, "port": port, "response": body[:200]}
    except urllib.error.HTTPError as exc:
        raise WorkerError(f"Could not close tab {target_id}: HTTP {exc.code}") from exc
    except Exception as exc:
        raise WorkerError(f"Could not close tab {target_id}: {exc}") from exc


def capture_screen_jpeg(quality: int = 55, max_width: int = 1280) -> bytes:
    try:
        import mss
        from PIL import Image
    except ImportError as exc:
        raise WorkerError("Screen capture requires 'mss' and 'Pillow' to be installed in the backend environment") from exc

    with mss.mss() as sct:
        monitor = sct.monitors[0]  # all monitors combined
        shot = sct.grab(monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if max_width and img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=max(20, min(quality, 90)), optimize=True)
    return buf.getvalue()


def capture_screen_base64(quality: int = 55, max_width: int = 1280) -> str:
    return base64.b64encode(capture_screen_jpeg(quality=quality, max_width=max_width)).decode("ascii")


def capture_rect_jpeg(
    left: int, top: int, width: int, height: int, quality: int = 60, max_width: int = 320
) -> bytes:
    """One screen region as JPEG, used for the window wall thumbnails."""
    try:
        import mss
        from PIL import Image
    except ImportError as exc:
        raise WorkerError("Screen capture requires 'mss' and 'Pillow' to be installed in the backend environment") from exc

    if width <= 0 or height <= 0:
        raise WorkerError("The window has no visible area")
    with mss.mss() as sct:
        shot = sct.grab({"left": int(left), "top": int(top), "width": int(width), "height": int(height)})
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if max_width and img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=max(20, min(quality, 90)), optimize=True)
    return buf.getvalue()


def remote_desktop_status() -> dict[str, Any]:
    """Describe the configured interactive desktop bridge without inventing availability.

    The JPEG stream is deliberately not reported as interactive control. A
    Windows VNC/RDP/WebRTC bridge can be supplied through environment variables
    and the frontend will expose its URL only when configured.
    """
    url = (
        os.getenv("COMMAND_CENTRE_REMOTE_DESKTOP_URL", "").strip()
        or os.getenv("COMMAND_CENTRE_VNC_WS_URL", "").strip()
    )
    kind = os.getenv("COMMAND_CENTRE_REMOTE_DESKTOP_KIND", "vnc").strip().lower() or "vnc"
    if not url:
        rdp_available = os.name == "nt" and os.path.exists(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "mstsc.exe"))
        return {
            "state": "unconfigured",
            "kind": kind,
            "url": None,
            "message": "No browser-interactive Windows bridge is configured. JPEG preview remains available." + (" Windows Remote Desktop (mstsc) is installed, but it is a native-client option rather than an iPad browser bridge." if rdp_available else ""),
        }
    return {
        "state": "interactive",
        "kind": kind,
        "url": url,
        "message": "Interactive desktop bridge configured. The browser must still establish its authenticated session.",
    }
