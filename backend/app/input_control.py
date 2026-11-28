"""Constrained virtual mouse/keyboard input for Windows remote clients."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
from typing import Any

from .errors import WorkerError

if os.name == "nt":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
else:  # pragma: no cover
    user32 = None

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]


class _Input(ctypes.Structure):
    class _Union(ctypes.Union):
        _fields_ = [("mi", _MouseInput), ("ki", _KeyboardInput)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def _require_windows() -> None:
    if os.name != "nt" or user32 is None:
        raise WorkerError("Virtual input is available only on Windows")


def _send(inputs: list[_Input]) -> None:
    if not inputs:
        return
    array = (_Input * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), ctypes.byref(array), ctypes.sizeof(_Input))
    if sent != len(inputs):
        raise WorkerError(f"Windows accepted {sent} of {len(inputs)} virtual input events")


def _mouse(flags: int, data: int = 0) -> _Input:
    return _Input(type=INPUT_MOUSE, mi=_MouseInput(0, 0, data, flags, 0, None))


def _key(vk: int, up: bool = False) -> _Input:
    return _Input(type=INPUT_KEYBOARD, ki=_KeyboardInput(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, None))


def _unicode_key(char: str, up: bool = False) -> _Input:
    """Create a Unicode keyboard event without depending on the host layout."""
    return _Input(type=INPUT_KEYBOARD, ki=_KeyboardInput(0, ord(char), KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0), 0, None))


_SPECIAL_KEYS = {"enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "media_next": 0xB0, "media_previous": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3, "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF}


def _vk(value: str) -> int:
    key = value.strip().lower()
    if key in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[key]
    if len(key) == 1:
        code = int(user32.VkKeyScanW(ord(key))) & 0xFF
        if code:
            return code
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return 0x70 + int(key[1:]) - 1
    raise WorkerError(f"Unsupported virtual key: {value}")


def send(action: str, *, x: int | None = None, y: int | None = None, button: str = "left", delta: int = 0, key: str = "", keys: list[str] | None = None) -> dict[str, Any]:
    _require_windows()
    action = action.strip().lower()
    events: list[_Input] = []
    if action == "move":
        if x is None or y is None:
            raise WorkerError("move requires x and y")
        width = max(1, int(user32.GetSystemMetrics(0)) - 1)
        height = max(1, int(user32.GetSystemMetrics(1)) - 1)
        events.append(_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, 0))
        events[-1].mi.dx = max(0, min(65535, round(int(x) * 65535 / width)))
        events[-1].mi.dy = max(0, min(65535, round(int(y) * 65535 / height)))
    elif action in {"click", "double_click"}:
        flags = (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP) if button == "left" else (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)
        if x is not None and y is not None:
            send("move", x=x, y=y)
        events.extend([_mouse(flags[0]), _mouse(flags[1])])
        if action == "double_click": events.extend([_mouse(flags[0]), _mouse(flags[1])])
    elif action == "scroll":
        if not delta: raise WorkerError("scroll requires a non-zero delta")
        events.append(_mouse(MOUSEEVENTF_WHEEL, int(delta)))
    elif action in {"key", "hotkey", "text"}:
        if action == "text":
            if len(key) > 2000: raise WorkerError("text input is limited to 2000 characters")
            for char in key:
                events.extend([_unicode_key(char), _unicode_key(char, True)])
        else:
            requested = keys or ([key] if key else [])
            if not requested: raise WorkerError("key or keys is required")
            vks = [_vk(item) for item in requested]
            events.extend([_key(vk) for vk in vks])
            events.extend([_key(vk, True) for vk in reversed(vks)])
    else:
        raise WorkerError("Unknown virtual input action")
    _send(events)
    return {"ok": True, "action": action, "event_count": len(events), "virtual": True}
