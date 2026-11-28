"""Hivedeck hive agent: connects out to the hub, reports status, runs allowed actions."""
from __future__ import annotations

import asyncio
import json
import os
import platform
import socket
import subprocess
import traceback
from pathlib import Path

import httpx
import psutil
import websockets
from dotenv import load_dotenv

load_dotenv()

HUB_URL = os.getenv("HUB_URL", "http://127.0.0.1:8787").rstrip("/")
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
PAIRING_CODE = os.getenv("PAIRING_CODE", "").strip()
DEVICE_NAME = os.getenv("DEVICE_NAME", socket.gethostname())
DEVICE_DESCRIPTION = os.getenv("DEVICE_DESCRIPTION", "")
CAPABILITIES = [c.strip() for c in os.getenv("DEVICE_CAPABILITIES", "status,shell,windows").split(",") if c.strip()]
SHELL_TIMEOUT = int(os.getenv("SHELL_TIMEOUT", "120"))
HEARTBEAT = int(os.getenv("AGENT_HEARTBEAT_SECONDS", "20"))
TOKEN_FILE = Path(os.getenv("DEVICE_TOKEN_FILE", ".device_token"))


def save_token(token: str) -> None:
    TOKEN_FILE.write_text(token, encoding="utf-8")


def load_token() -> str:
    global DEVICE_TOKEN
    if DEVICE_TOKEN:
        return DEVICE_TOKEN
    if TOKEN_FILE.exists():
        DEVICE_TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return DEVICE_TOKEN


async def pair_if_needed() -> str:
    token = load_token()
    if token:
        return token
    if not PAIRING_CODE:
        raise RuntimeError("DEVICE_TOKEN missing and PAIRING_CODE not set")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{HUB_URL}/api/pairing/use", json={
            "code": PAIRING_CODE,
            "name": DEVICE_NAME,
            "description": DEVICE_DESCRIPTION,
            "capabilities": CAPABILITIES,
        })
        response.raise_for_status()
        token = str(response.json()["device_token"])
        save_token(token)
        print(f"Paired as {DEVICE_NAME}", flush=True)
        return token


def system_status() -> dict:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home().anchor or "/"))
    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "memory": {"total": vm.total, "used": vm.used, "percent": vm.percent},
        "disk": {"total": disk.total, "used": disk.used, "percent": disk.percent},
        "capabilities": CAPABILITIES,
    }


def run_shell(command: str, cwd: str | None = None, timeout: int = SHELL_TIMEOUT) -> dict:
    if platform.system().lower().startswith("win"):
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
    else:
        cmd = ["bash", "-lc", command]
    try:
        proc = subprocess.run(cmd, cwd=cwd or None, capture_output=True, text=True,
                              timeout=max(1, min(timeout, 600)), shell=False)
        return {"exit_code": proc.returncode, "stdout": proc.stdout[-20000:],
                "stderr": proc.stderr[-20000:], "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"") if isinstance(exc.stdout, bytes) else (exc.stdout or "").encode()
        err = (exc.stderr or b"") if isinstance(exc.stderr, bytes) else (exc.stderr or "").encode()
        return {"exit_code": None, "stdout": out.decode(errors="replace")[-20000:],
                "stderr": (err.decode(errors="replace") + "\n[TIMED OUT]")[-20000:], "timed_out": True}
    except Exception as exc:
        return {"exit_code": None, "stdout": "", "stderr": str(exc), "timed_out": False}


def _ps5(payload: dict) -> dict:
    """Proxy PS5 actions to the local Hivedeck backend on this Windows machine."""
    base = os.getenv("LOCAL_HIVEDECK_URL", "http://127.0.0.1:8001").rstrip("/")
    op = str(payload.get("op") or "refresh").strip() or "refresh"
    try:
        with httpx.Client(timeout=90) as client:
            if op in {"refresh", "view", "status"}:
                response = client.get(f"{base}/api/ps5", params={"force": "true"})
            else:
                # Game/UI actions need the Remote Play bridge; start it if down.
                if op in {"launch", "play_selected", "play_library_game", "close_game", "go_home", "close_selected"}:
                    for port in (8765, 8766):
                        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                            if probe.connect_ex(("127.0.0.1", port)) != 0:
                                script = Path(__file__).resolve().parents[2] / "start-ps5-games.ps1"
                                subprocess.run(
                                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                     "-File", str(script), "-NoBrowser"],
                                    capture_output=True, text=True, timeout=60,
                                )
                                break
                response = client.post(f"{base}/api/ps5/action", json={"op": op, **{
                    k: v for k, v in payload.items() if k != "op"
                }})
            return response.json()
    except Exception as exc:
        return {"error": f"PS5 proxy failed: {exc}"}


def _api_action(payload: dict) -> dict:
    """Relay a deck API request to the local Hivedeck backend on this machine."""
    base = os.getenv("LOCAL_HIVEDECK_URL", "http://127.0.0.1:8001").rstrip("/")
    method = str(payload.get("method") or "GET").upper()
    path = str(payload.get("path") or "/")
    if not path.startswith("/"):
        path = "/" + path
    query = payload.get("query") or {}
    body = payload.get("body")
    try:
        with httpx.Client(timeout=120) as client:
            response = client.request(
                method, f"{base}{path}", params=query,
                json=body if isinstance(body, (dict, list)) else None,
                content=None if isinstance(body, (dict, list)) else (str(body).encode() if body is not None else None),
                headers={"Content-Type": "application/json"} if body is not None else None,
            )
        try:
            parsed = response.json()
        except Exception:
            parsed = response.text
        return {"status": response.status_code, "body": parsed}
    except Exception as exc:
        return {"status": 502, "body": {"error": f"Local API relay failed: {exc}"}}


def handle(msg: dict) -> dict:
    action = msg.get("action")
    if action == "status":
        return system_status()
    if action == "shell":
        return run_shell(str(msg.get("command") or ""), cwd=msg.get("cwd"),
                         timeout=int(msg.get("timeout", SHELL_TIMEOUT)))
    if action == "ps5":
        return _ps5(msg.get("payload") or {})
    if action == "api":
        return _api_action(msg.get("payload") or {})
    return {"error": f"Unknown action: {action}"}


async def agent_loop() -> None:
    token = await pair_if_needed()
    ws_url = HUB_URL.replace("https://", "wss://").replace("http://", "ws://") + f"/ws/agent?token={token}"
    backoff = 2
    while True:
        try:
            async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20) as ws:
                backoff = 2
                await ws.send(json.dumps({"type": "hello", "capabilities": CAPABILITIES, "name": DEVICE_NAME}))
                print("Connected to hub", flush=True)

                async def heartbeat() -> None:
                    while True:
                        await asyncio.sleep(HEARTBEAT)
                        await ws.send(json.dumps({"type": "heartbeat"}))

                hb = asyncio.create_task(heartbeat())
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if msg.get("type") == "command":
                            try:
                                result = await asyncio.to_thread(handle, msg)
                            except Exception as exc:
                                result = {"error": str(exc), "traceback": traceback.format_exc()[-4000:]}
                            await ws.send(json.dumps({
                                "type": "command_result",
                                "command_id": msg.get("command_id"),
                                "result": result,
                            }))
                finally:
                    hb.cancel()
        except Exception as exc:
            print(f"Connection error: {exc}; retrying in {backoff}s", flush=True)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    try:
        asyncio.run(agent_loop())
    except KeyboardInterrupt:
        pass
