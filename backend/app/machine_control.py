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


def list_machines() -> list[dict[str, Any]]:
    machines = [machine_info()]
    # Future: load additional configured remote machines from config/storage.
    return machines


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
