"""Real Windows top-level window inspection and control.

This is the Windows equivalent of the reference project's macOS CC Helper
window wall. It uses only user32/kernel32 APIs and returns no simulated data.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import time
from typing import Any

from . import store
from .errors import WorkerError

if os.name == "nt":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )
else:  # pragma: no cover - the application targets Windows
    user32 = None
    kernel32 = None
    EnumWindowsProc = None
    MonitorEnumProc = None

SW_MINIMIZE = 6
SW_RESTORE = 9
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
WM_CLOSE = 0x0010
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
MONITOR_DEFAULTTONEAREST = 2

# Fractions of a monitor's work area, the same names the reference board uses.
SLOTS: dict[str, tuple[float, float, float, float]] = {
    "left": (0.0, 0.0, 0.5, 1.0),
    "right": (0.5, 0.0, 0.5, 1.0),
    "top": (0.0, 0.0, 1.0, 0.5),
    "bottom": (0.0, 0.5, 1.0, 0.5),
    "center": (1 / 6, 1 / 6, 2 / 3, 2 / 3),
    "full": (0.0, 0.0, 1.0, 1.0),
    "left23": (0.0, 0.0, 2 / 3, 1.0),
    "right13": (2 / 3, 0.0, 1 / 3, 1.0),
    "left13": (0.0, 0.0, 1 / 3, 1.0),
    "right23": (1 / 3, 0.0, 2 / 3, 1.0),
    "topleft": (0.0, 0.0, 0.5, 0.5),
    "topright": (0.5, 0.0, 0.5, 0.5),
    "bottomleft": (0.0, 0.5, 0.5, 0.5),
    "bottomright": (0.5, 0.5, 0.5, 0.5),
}

DEFAULT_LAYOUTS: list[dict[str, Any]] = [
    {"name": "Code | Chrome", "place": [{"app": "Code", "slot": "left", "screen": 0}, {"app": "chrome", "slot": "right", "screen": 0}]},
    {"name": "Meeting", "place": [{"app": "Teams", "slot": "left23", "screen": 0}, {"app": "Notepad", "slot": "right13", "screen": 0}]},
    {"name": "Review", "place": [{"app": "chrome", "slot": "full", "screen": 0}, {"app": "Code", "slot": "full", "screen": 1}]},
]

_dpi_set = False


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _require_windows() -> None:
    global _dpi_set
    if os.name != "nt" or user32 is None:
        raise WorkerError("Window control is available only on Windows")
    if not _dpi_set:
        # Keep GetWindowRect in the same physical pixels mss captures, so a
        # cropped thumbnail lines up on scaled displays.
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
        _dpi_set = True



def _text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def _class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _rect(hwnd: int) -> dict[str, int]:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return {"left": 0, "top": 0, "right": 0, "bottom": 0, "width": 0, "height": 0}
    return {
        "left": int(rect.left), "top": int(rect.top), "right": int(rect.right), "bottom": int(rect.bottom),
        "width": max(0, int(rect.right - rect.left)), "height": max(0, int(rect.bottom - rect.top)),
    }


def _process_name(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return ""


def list_windows() -> list[dict[str, Any]]:
    _require_windows()
    foreground = int(user32.GetForegroundWindow() or 0)
    result: list[dict[str, Any]] = []

    @EnumWindowsProc
    def callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindow(hwnd):
            return True
        visible = bool(user32.IsWindowVisible(hwnd))
        title = _text(hwnd)
        if not visible or not title:
            return True
        exstyle = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE))
        if (exstyle & WS_EX_TOOLWINDOW) and not (exstyle & WS_EX_APPWINDOW):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        bounds = _rect(hwnd)
        result.append({
            "id": str(int(hwnd)),
            "handle": int(hwnd),
            "title": title,
            "class_name": _class_name(hwnd),
            "pid": int(pid.value),
            "process": _process_name(int(pid.value)),
            "foreground": int(hwnd) == foreground,
            "minimized": bool(user32.IsIconic(hwnd)),
            "bounds": bounds,
        })
        return True

    user32.EnumWindows(callback, 0)
    return result


def _hwnd(value: int | str) -> int:
    try:
        hwnd = int(value)
    except (TypeError, ValueError) as exc:
        raise WorkerError("A valid window handle is required") from exc
    if hwnd <= 0 or not user32.IsWindow(hwnd):
        raise WorkerError(f"Window {hwnd} no longer exists")
    return hwnd


def act_window(value: int | str, action: str) -> dict[str, Any]:
    _require_windows()
    hwnd = _hwnd(value)
    if action == "focus":
        user32.ShowWindow(hwnd, SW_RESTORE)
        if not user32.SetForegroundWindow(hwnd):
            raise WorkerError(f"Windows refused to focus window {hwnd}")
    elif action == "minimize":
        user32.ShowWindow(hwnd, SW_MINIMIZE)
    elif action == "restore":
        user32.ShowWindow(hwnd, SW_RESTORE)
    elif action == "close":
        # WM_CLOSE requests an application-level close and allows the app to
        # save state. It is not a forced process termination.
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    else:
        raise WorkerError(f"Unknown window action: {action}")
    return {"ok": True, "handle": hwnd, "action": action}


def window_bounds(value: int | str) -> dict[str, Any]:
    """The live rectangle and size of one window, for a cropped thumbnail."""
    _require_windows()
    hwnd = _hwnd(value)
    return {
        "handle": hwnd,
        "title": _text(hwnd),
        "minimized": bool(user32.IsIconic(hwnd)),
        **{key: _rect(hwnd)[key] for key in ("left", "top", "width", "height")},
    }


def _monitors() -> list[dict[str, int]]:
    """Every display's work area (menu bar / taskbar excluded), left to right."""
    _require_windows()
    found: list[dict[str, int]] = []

    @MonitorEnumProc
    def callback(monitor: int, _dc: int, _rect: Any, _lparam: int) -> bool:
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            work = info.rcWork
            found.append({
                "left": int(work.left),
                "top": int(work.top),
                "width": max(0, int(work.right - work.left)),
                "height": max(0, int(work.bottom - work.top)),
            })
        return True

    user32.EnumDisplayMonitors(0, 0, callback, 0)
    return sorted(found, key=lambda item: (item["left"], item["top"]))


def _monitor_for(hwnd: int) -> dict[str, int] | None:
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return None
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    work = info.rcWork
    return {
        "left": int(work.left),
        "top": int(work.top),
        "width": max(0, int(work.right - work.left)),
        "height": max(0, int(work.bottom - work.top)),
    }


def _area(hwnd: int, screen: Any = None) -> dict[str, int]:
    monitors = _monitors()
    if isinstance(screen, int) and 0 <= screen < len(monitors):
        return monitors[screen]
    own = _monitor_for(hwnd)
    if own:
        return own
    return monitors[0] if monitors else {"left": 0, "top": 0, "width": 1280, "height": 720}


def move_window(value: int | str, slot: str, screen: Any = None) -> dict[str, Any]:
    """Move and resize one window into a slot of a display's work area."""
    _require_windows()
    if slot not in SLOTS:
        raise WorkerError(f"Unknown slot: {slot}")
    hwnd = _hwnd(value)
    user32.ShowWindow(hwnd, SW_RESTORE)
    area = _area(hwnd, screen)
    fx, fy, fw, fh = SLOTS[slot]
    x = area["left"] + int(round(area["width"] * fx))
    y = area["top"] + int(round(area["height"] * fy))
    width = max(200, int(round(area["width"] * fw)))
    height = max(120, int(round(area["height"] * fh)))
    if not user32.SetWindowPos(hwnd, 0, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE):
        raise WorkerError(f"Windows refused to move window {hwnd}")
    return {"ok": True, "handle": hwnd, "slot": slot, "bounds": {"left": x, "top": y, "width": width, "height": height}}


def _placements_path():
    return store.data_dir() / "window-layouts.json"


def _spaces_path():
    return store.data_dir() / "window-spaces.json"


def load_layouts() -> list[dict[str, Any]]:
    data = store.read_json("window-layouts.json", {})
    layouts = data.get("layouts") if isinstance(data, dict) else None
    good = [
        item for item in (layouts or [])
        if isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("place"), list)
    ]
    return good or [dict(item) for item in DEFAULT_LAYOUTS]


def save_layout(name: str, place: Any) -> dict[str, Any]:
    clean_name = str(name or "").strip()[:80]
    if not clean_name:
        raise WorkerError("A layout needs a name")
    if not isinstance(place, list) or not place:
        raise WorkerError("A layout needs at least one placement")
    clean: list[dict[str, Any]] = []
    for item in place[:20]:
        if not isinstance(item, dict) or item.get("slot") not in SLOTS:
            raise WorkerError(f"Each placement needs a slot: {', '.join(SLOTS)}")
        row: dict[str, Any] = {"slot": item["slot"]}
        for key in ("app", "title", "process"):
            if isinstance(item.get(key), str) and item[key].strip():
                row[key] = item[key].strip()[:120]
        if not any(key in row for key in ("app", "title", "process")):
            raise WorkerError("Each placement needs an app, process or title to match")
        if isinstance(item.get("screen"), int):
            row["screen"] = item["screen"]
        clean.append(row)
    layouts = [item for item in load_layouts() if item.get("name") != clean_name] + [{"name": clean_name, "place": clean}]
    store.write_json("window-layouts.json", {"layouts": layouts})
    return {"ok": True, "name": clean_name, "place": clean}


def delete_layout(name: str) -> dict[str, Any]:
    layouts = load_layouts()
    kept = [item for item in layouts if item.get("name") != name]
    store.write_json("window-layouts.json", {"layouts": kept})
    return {"ok": True, "removed": len(layouts) - len(kept)}


def _wanted(window: dict[str, Any], place: dict[str, Any]) -> bool:
    title = str(window.get("title") or "").lower()
    process = str(window.get("process") or "").lower()
    stem = process[:-4] if process.endswith(".exe") else process
    for key in ("app", "process"):
        wanted = str(place.get(key) or "").lower()
        if wanted and wanted not in (process, stem) and wanted not in title:
            return False
    if place.get("title") and str(place["title"]).lower() not in title:
        return False
    return True


def apply_layout(name: str) -> dict[str, Any]:
    """Move the front-most matching window for each placement, none twice."""
    layout = next((item for item in load_layouts() if item.get("name") == name), None)
    if not layout:
        raise WorkerError("No such layout")
    windows = list_windows()
    used: set[str] = set()
    moved: list[dict[str, Any]] = []
    for place in layout.get("place", []):
        candidate = next(
            (window for window in windows if window["id"] not in used and _wanted(window, place)),
            None,
        )
        if not candidate:
            continue
        used.add(candidate["id"])
        result = move_window(candidate["handle"], str(place["slot"]), place.get("screen"))
        moved.append({"handle": candidate["handle"], "title": candidate["title"], "slot": place["slot"], "bounds": result["bounds"]})
    if not moved:
        raise WorkerError("No matching windows")
    return {"ok": True, "name": name, "moved": moved}


def capture_space(name: str) -> dict[str, Any]:
    """Save the current window rectangles as a named Space."""
    clean_name = str(name or "").strip()[:80]
    if not clean_name:
        raise WorkerError("A Space needs a name")
    windows = [
        {
            "handle": window["handle"],
            "title": window["title"],
            "process": window["process"],
            "pid": window["pid"],
            "bounds": {key: window["bounds"][key] for key in ("left", "top", "width", "height")},
        }
        for window in list_windows()
        if not window["minimized"] and window["bounds"]["width"] > 0 and window["bounds"]["height"] > 0
    ]
    if not windows:
        raise WorkerError("No open windows to save")
    data = store.read_json("window-spaces.json", {})
    spaces = data.get("spaces") if isinstance(data, dict) and isinstance(data.get("spaces"), list) else []
    spaces = [item for item in spaces if isinstance(item, dict) and item.get("name") != clean_name]
    space = {"id": store.new_id(), "name": clean_name, "created": time.time(), "windows": windows}
    spaces.append(space)
    store.write_json("window-spaces.json", {"spaces": spaces})
    return {"ok": True, **space}


def list_spaces() -> list[dict[str, Any]]:
    data = store.read_json("window-spaces.json", {})
    spaces = data.get("spaces") if isinstance(data, dict) and isinstance(data.get("spaces"), list) else []
    return [
        {
            "id": item.get("id"),
            "name": item.get("name"),
            "created": item.get("created"),
            "window_count": len(item.get("windows") or []),
        }
        for item in spaces
        if isinstance(item, dict)
    ]


def apply_space(identifier: str) -> dict[str, Any]:
    """Put the saved windows back where they were, by handle then process+title."""
    data = store.read_json("window-spaces.json", {})
    spaces = data.get("spaces") if isinstance(data, dict) and isinstance(data.get("spaces"), list) else []
    space = next((item for item in spaces if isinstance(item, dict) and item.get("id") == identifier), None)
    if not space:
        raise WorkerError("No such Space")
    windows = list_windows()
    used: set[str] = set()
    restored: list[dict[str, Any]] = []
    for saved in space.get("windows") or []:
        if not isinstance(saved, dict):
            continue
        candidate = next(
            (
                window for window in windows
                if window["id"] not in used
                and (
                    window["handle"] == saved.get("handle")
                    or (
                        window["process"] == saved.get("process")
                        and window["title"] == saved.get("title")
                    )
                )
            ),
            None,
        )
        if not candidate:
            continue
        bounds = saved.get("bounds") or {}
        if not all(isinstance(bounds.get(key), int) for key in ("left", "top", "width", "height")):
            continue
        used.add(candidate["id"])
        user32.ShowWindow(candidate["handle"], SW_RESTORE)
        if user32.SetWindowPos(
            candidate["handle"], 0,
            bounds["left"], bounds["top"], max(200, bounds["width"]), max(120, bounds["height"]),
            SWP_NOZORDER | SWP_NOACTIVATE,
        ):
            restored.append({"handle": candidate["handle"], "title": candidate["title"], "bounds": bounds})
    if not restored:
        raise WorkerError("None of the windows in that Space are open")
    return {"ok": True, "name": space.get("name"), "restored": restored}


def delete_space(identifier: str) -> dict[str, Any]:
    data = store.read_json("window-spaces.json", {})
    spaces = data.get("spaces") if isinstance(data, dict) and isinstance(data.get("spaces"), list) else []
    kept = [item for item in spaces if not (isinstance(item, dict) and item.get("id") == identifier)]
    store.write_json("window-spaces.json", {"spaces": kept})
    return {"ok": True, "removed": len(spaces) - len(kept)}


