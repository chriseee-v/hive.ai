"""Bojia / MohuanLED (BJ_LED) light control for the deck.

Holds one persistent BLE connection in a background thread so commands are
fast after the first connect.  Reactive (music) mode runs as a subprocess
because it needs its own long-lived connection.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("COMMAND_CENTRE_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bojia_control as bc  # noqa: E402

_loop: asyncio.AbstractEventLoop | None = None
_thread: threading.Thread | None = None
_light: "bc.Light | None" = None
_last: dict[str, Any] = {"color": "ffffff", "brightness": 255, "on": True, "grb": False}
_lock = threading.Lock()

_reactive_proc: subprocess.Popen | None = None


def _ensure_loop() -> asyncio.AbstractEventLoop:
    global _loop, _thread
    if _loop is not None:
        return _loop
    _loop = asyncio.new_event_loop()

    def runner():
        asyncio.set_event_loop(_loop)
        try:
            _loop.run_forever()
        except Exception:
            pass

    _thread = threading.Thread(target=runner, daemon=True)
    _thread.start()
    return _loop


def _config() -> dict[str, Any]:
    cfg_path = ROOT / "bojia_device.json"
    try:
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def _connect() -> "bc.Light":
    global _light
    cfg = _config()
    addr = cfg.get("address")
    if not addr:
        raise RuntimeError("no saved light device")
    light = bc.Light(addr, cfg.get("name") or "BJ_LED_M", None)
    await light.connect()
    _light = light
    return light


def _submit(coro, timeout: float = 30.0):
    loop = _ensure_loop()
    fut = asyncio.run_coroutine_threadsafe(coro, loop)
    return fut.result(timeout=timeout)


def _get_light() -> "bc.Light":
    global _light
    if _light is not None:
        try:
            if _light.client is not None and _light.client.is_connected:
                return _light
        except Exception:
            pass
    with _lock:
        if _light is not None:
            try:
                if _light.client is not None and _light.client.is_connected:
                    return _light
            except Exception:
                pass
        _light = None
        try:
            _submit(_connect(), timeout=40.0)
        except Exception:
            _light = None
            raise
    if _light is None:
        raise RuntimeError("failed to connect")
    return _light


def _disconnect_light() -> None:
    global _light
    if _light is not None:
        try:
            _submit(_light.disconnect(), timeout=10.0)
        except Exception:
            pass
        _light = None


def _stop_reactive() -> None:
    global _reactive_proc
    process = _reactive_proc
    if process is None:
        return
    if process.poll() is not None:
        _reactive_proc = None
        return

    stop_file = ROOT / "bojia_stop.txt"
    stop_file.write_text("stop", encoding="utf-8")
    try:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        _reactive_proc = None
    finally:
        try:
            stop_file.unlink()
        except FileNotFoundError:
            pass


def view() -> dict[str, Any]:
    cfg = _config()
    reactive = _reactive_proc is not None and _reactive_proc.poll() is None
    connected = reactive
    try:
        connected = connected or (_light is not None and _light.client is not None and _light.client.is_connected)
    except Exception:
        pass
    reactive_error = None
    if not reactive and (ROOT / "bojia_reactive.log").exists():
        try:
            log = (ROOT / "bojia_reactive.log").read_text(encoding="utf-8", errors="replace").strip()
            if log and "Reactive mode stopped" not in log:
                # keep last bit if it looks like an error
                lines = [l for l in log.splitlines() if l.strip()]
                if lines:
                    reactive_error = lines[-1][-200:]
        except OSError:
            pass
    return {
        "available": (ROOT / "bojia_control.py").exists(),
        "device": cfg.get("address"),
        "name": cfg.get("name"),
        "color": _last["color"],
        "brightness": _last["brightness"],
        "on": _last["on"],
        "grb": bool(cfg.get("grb", False)),
        "connected": connected,
        "reactive": reactive,
        "reactiveError": reactive_error,
    }


def apply(body: dict[str, Any]) -> dict[str, Any]:
    global _light, _reactive_proc
    op = str(body.get("op") or "").lower()
    grb = body.get("grb")
    if grb is True:
        bc.CHANNEL_ORDER = "grb"
    elif grb is False:
        bc.CHANNEL_ORDER = "rgb"

    if op == "disconnect":
        try:
            _stop_reactive()
            with _lock:
                light = _light
                if light is not None and light.client is not None and light.client.is_connected:
                    _submit(light.disconnect(), timeout=10.0)
                _light = None
            return {"ok": True, "connected": False, "reactive": False}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    if op == "reactive":
        action = str(body.get("action") or "start").lower()
        if action == "start":
            if _reactive_proc is not None and _reactive_proc.poll() is None:
                return {"ok": True, "reactive": True, "note": "already running"}
            # Free the BLE connection for the subprocess.
            _disconnect_light()
            import time as _t
            _t.sleep(2)
            stop_file = ROOT / "bojia_stop.txt"
            try:
                stop_file.unlink()
            except FileNotFoundError:
                pass
            sensitivity = float(body.get("sensitivity", 1.0))
            use_mic = bool(body.get("mic", False))
            args = [sys.executable, str(ROOT / "bojia_control.py"), "--reactive",
                    "--reactive-sensitivity", str(sensitivity)]
            if use_mic:
                args.append("--reactive-mic")
            log_path = ROOT / "bojia_reactive.log"
            try:
                log_file = open(log_path, "w", encoding="utf-8", buffering=1)
            except OSError:
                log_file = subprocess.DEVNULL
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            try:
                _reactive_proc = subprocess.Popen(
                    args, cwd=str(ROOT), stdout=log_file, stderr=subprocess.STDOUT, env=env
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
            # Give it a moment to fail fast if something is wrong.
            time.sleep(1.5)
            if _reactive_proc.poll() is not None:
                try:
                    err = log_path.read_text(encoding="utf-8", errors="replace")[-800:]
                except OSError:
                    err = "process exited immediately"
                _reactive_proc = None
                return {"ok": False, "error": f"reactive failed: {err.strip() or 'unknown error'}"}
            return {"ok": True, "reactive": True}
        if action == "stop":
            try:
                _stop_reactive()
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
            return {"ok": True, "reactive": False}
        return {"ok": False, "error": f"unknown reactive action: {action}"}

    try:
        light = _get_light()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    try:
        if op == "on":
            _submit(light.on(), timeout=20.0)
            _last["on"] = True
            return {"ok": True}
        if op == "off":
            _submit(light.off(), timeout=20.0)
            _last["on"] = False
            return {"ok": True}
        if op == "color":
            color = str(body.get("color") or "").strip().lstrip("#")
            if len(color) != 6:
                return {"ok": False, "error": "color must be RRGGBB"}
            rgb = bc.parse_color(color)
            _submit(light.set_color(*rgb), timeout=20.0)
            _last["color"] = color
            _last["on"] = True
            return {"ok": True, "color": color}
        if op == "brightness":
            level = int(body.get("level", 255))
            level = max(0, min(255, level))
            _submit(light.set_brightness(level), timeout=20.0)
            _last["brightness"] = level
            return {"ok": True, "brightness": level}
        if op == "connect":
            return {"ok": True, "connected": light.client is not None and light.client.is_connected}
        if op == "grb":
            val = bool(body.get("value", False))
            cfg = _config()
            cfg["grb"] = val
            (ROOT / "bojia_device.json").write_text(
                json.dumps(cfg, indent=2), encoding="utf-8"
            )
            bc.CHANNEL_ORDER = "grb" if val else "rgb"
            return {"ok": True, "grb": val}
        return {"ok": False, "error": f"unknown op: {op}"}
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _light = None
        return {"ok": False, "error": str(exc)}