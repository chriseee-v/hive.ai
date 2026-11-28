"""Real Windows default-audio endpoint inspection and control.

Uses the Windows Core Audio endpoint exposed by pycaw.  No values are
invented: when the dependency or endpoint is unavailable the API reports the
capability as unavailable instead of returning demo state.
"""
from __future__ import annotations

import os
from typing import Any

from .errors import WorkerError


def _endpoint() -> Any:
    if os.name != "nt":
        raise WorkerError("Windows audio is available only on Windows")
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError as exc:
        raise WorkerError("Windows audio requires the pycaw and comtypes packages") from exc
    device = AudioUtilities.GetSpeakers()
    volume = getattr(device, "EndpointVolume", None)
    if volume is None:
        raise WorkerError("The Windows default audio endpoint has no volume interface")
    return device, volume


def _com_initialize() -> Any:
    try:
        import comtypes
        comtypes.CoInitialize()
        return comtypes
    except ImportError as exc:
        raise WorkerError("Windows audio requires the comtypes package") from exc


def state() -> dict[str, Any]:
    comtypes = _com_initialize()
    try:
        device, volume = _endpoint()
        name = getattr(device, "FriendlyName", None)
        if not name:
            try:
                name = str(getattr(device, "properties", {}).get("{a45c254e-df1c-4efd-8020-67d146a850e0},14") or "Default audio endpoint")
            except Exception:
                name = "Default audio endpoint"
        return {"available": True, "device": str(name), "volume_percent": round(float(volume.GetMasterVolumeLevelScalar()) * 100, 1), "muted": bool(volume.GetMute())}
    finally:
        comtypes.CoUninitialize()


def set_volume(value: float) -> dict[str, Any]:
    if isinstance(value, bool) or not 0 <= float(value) <= 100:
        raise WorkerError("Volume must be between 0 and 100")
    comtypes = _com_initialize()
    try:
        _, volume = _endpoint()
        volume.SetMasterVolumeLevelScalar(float(value) / 100, None)
    finally:
        comtypes.CoUninitialize()
    return state()


def set_mute(muted: bool) -> dict[str, Any]:
    if not isinstance(muted, bool):
        raise WorkerError("muted must be true or false")
    comtypes = _com_initialize()
    try:
        _, volume = _endpoint()
        volume.SetMute(muted, None)
    finally:
        comtypes.CoUninitialize()
    return state()
