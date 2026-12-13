"""Hivedeck hive agent — fast, resilient bridge between the EC2 hub and this Windows machine.

Design goals:
  * Fast: one pooled HTTP client, commands handled concurrently, status cached.
  * Break-proof: auto-reconnect with backoff+jitter, per-command timeout, no
    single failing command can kill the loop, graceful shutdown.
  * Observable: structured logs to file + console, connection state events.

Protocol: WebSocket to /ws/agent?token=...; hello -> command -> command_result.
Actions: status, shell, ps5, api.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import random
import signal
import socket
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil
import websockets
from dotenv import load_dotenv

load_dotenv()

# --- configuration -----------------------------------------------------------
HUB_URL = os.getenv("HUB_URL", "http://127.0.0.1:8787").rstrip("/")
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
PAIRING_CODE = os.getenv("PAIRING_CODE", "").strip()
DEVICE_NAME = os.getenv("DEVICE_NAME", socket.gethostname())
DEVICE_DESCRIPTION = os.getenv("DEVICE_DESCRIPTION", "")
CAPABILITIES = [c.strip() for c in os.getenv(
    "DEVICE_CAPABILITIES", "status,shell,windows,hivedeck,ps5,music,lights,browser"
).split(",") if c.strip()]
SHELL_TIMEOUT = int(os.getenv("SHELL_TIMEOUT", "120"))
HEARTBEAT = max(5, int(os.getenv("AGENT_HEARTBEAT_SECONDS", "15")))
COMMAND_TIMEOUT = max(10, int(os.getenv("AGENT_COMMAND_TIMEOUT", "150")))
RECONNECT_MIN = float(os.getenv("AGENT_RECONNECT_MIN", "1"))
RECONNECT_MAX = float(os.getenv("AGENT_RECONNECT_MAX", "30"))
LOCAL_URL = os.getenv("LOCAL_HIVEDECK_URL", "http://127.0.0.1:8001").rstrip("/")
TOKEN_FILE = Path(os.getenv("DEVICE_TOKEN_FILE", ".device_token"))
LOG_FILE = Path(os.getenv("AGENT_LOG_FILE", "logs/hive-agent.log"))

_stop = asyncio.Event()
_http: httpx.AsyncClient | None = None
_status_cache: dict[str, Any] = {"t": 0.0, "v": None}


def log(level: str, message: str) -> None:
    line = f"{datetime.now(timezone.utc).isoformat()} [{level}] {message}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


# --- token / pairing ---------------------------------------------------------
def load_token() -> str:
    global DEVICE_TOKEN
    if DEVICE_TOKEN:
        return DEVICE_TOKEN
    if TOKEN_FILE.exists():
        DEVICE_TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return DEVICE_TOKEN


async def pair_if_needed(client: httpx.AsyncClient) -> str:
    token = load_token()
    if token:
        return token
    if not PAIRING_CODE:
        raise RuntimeError("DEVICE_TOKEN missing and PAIRING_CODE not set")
    response = await client.post(f"{HUB_URL}/api/pairing/use", json={
        "code": PAIRING_CODE,
        "name": DEVICE_NAME,
        "description": DEVICE_DESCRIPTION,
        "capabilities": CAPABILITIES,
    })
    response.raise_for_status()
    token = str(response.json()["device_token"])
    TOKEN_FILE.write_text(token, encoding="utf-8")
    DEVICE_TOKEN = token
    log("INFO", f"Paired as {DEVICE_NAME}")
    return token


# --- action handlers ---------------------------------------------------------
def _system_status() -> dict:
    now = time.monotonic()
    if _status_cache["v"] and now - _status_cache["t"] < 5:
        return _status_cache["v"]
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home().anchor or "/"))
    result = {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "memory": {"total": vm.total, "used": vm.used, "percent": vm.percent},
        "disk": {"total": disk.total, "used": disk.used, "percent": disk.percent},
        "capabilities": CAPABILITIES + (["mcp"] if _mcp_registered() else []),
        "mcp_registered": _mcp_registered(),
        "agent_version": "2.1.0",
    }
    _status_cache.update(t=now, v=result)
    return result


def _run_shell(command: str, cwd: str | None = None, timeout: int = SHELL_TIMEOUT) -> dict:
    if platform.system().lower().startswith("win"):
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
    else:
        cmd = ["bash", "-lc", command]
    try:
        proc = subprocess.run(
            cmd, cwd=cwd or None, capture_output=True, text=True,
            timeout=max(1, min(timeout, 600)), shell=False,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        return {"exit_code": proc.returncode, "stdout": proc.stdout[-20000:],
                "stderr": proc.stderr[-20000:], "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode(errors="replace")
        err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode(errors="replace")
        return {"exit_code": None, "stdout": out[-20000:],
                "stderr": (err + "\n[TIMED OUT]")[-20000:], "timed_out": True}
    except Exception as exc:
        return {"exit_code": None, "stdout": "", "stderr": str(exc), "timed_out": False}


async def _ps5(payload: dict, client: httpx.AsyncClient) -> dict:
    op = str(payload.get("op") or "refresh").strip() or "refresh"
    try:
        if op in {"refresh", "view", "status"}:
            response = await client.get(f"{LOCAL_URL}/api/ps5", params={"force": "true"})
        else:
            if op in {"launch", "play_selected", "play_library_game", "close_game", "go_home", "close_selected"}:
                down = False
                for port in (8765, 8766):
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                        probe.settimeout(0.5)
                        if probe.connect_ex(("127.0.0.1", port)) != 0:
                            down = True
                            break
                if down:
                    script = Path(__file__).resolve().parents[2] / "start-ps5-games.ps1"
                    await asyncio.to_thread(subprocess.run, [
                        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(script), "-NoBrowser",
                    ], capture_output=True, text=True, timeout=60)
            extra = {k: v for k, v in payload.items() if k != "op"}
            response = await client.post(f"{LOCAL_URL}/api/ps5/action", json={"op": op, **extra})
        return response.json()
    except Exception as exc:
        return {"error": f"PS5 proxy failed: {exc}"}



# --- browser control (local Playwright, no relay) ----------------------------
_browser = {"pw": None, "browser": None, "context": None, "page": None}
_pw_install = {"running": False, "done": False, "error": "", "tail": ""}


def _playwright_present() -> bool:
    import importlib.util

    return importlib.util.find_spec("playwright") is not None


def _pw_state() -> str:
    if _pw_install["running"]:
        return "installing"
    if _playwright_present():
        return "ok"
    return "error" if _pw_install["error"] else "missing"


def _run_pw_install() -> None:
    _pw_install.update(running=True, error="")
    try:
        for cmd in (
            [sys.executable, "-m", "pip", "install", "playwright"],
            [sys.executable, "-m", "playwright", "install", "chromium"],
        ):
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
            _pw_install["tail"] = ((result.stdout or "") + (result.stderr or ""))[-1200:]
            if result.returncode != 0:
                _pw_install["error"] = f"install step failed (exit {result.returncode}): {' '.join(cmd[1:])}"
                return
        _pw_install["done"] = True
        log("INFO", "Playwright + Chromium auto-installed")
    except Exception as exc:
        _pw_install["error"] = str(exc)[:300]
        log("WARN", f"Playwright auto-install failed: {exc}")
    finally:
        _pw_install["running"] = False


def _kick_pw_install() -> None:
    """Start the one-time Playwright install in the background (idempotent)."""
    if _pw_install["running"] or _playwright_present():
        return
    try:
        asyncio.get_running_loop().create_task(asyncio.to_thread(_run_pw_install))
    except RuntimeError:
        pass


async def _browser_ensure():
    if _browser["page"] is not None:
        return _browser["page"]
    if not _playwright_present():
        _kick_pw_install()
        raise RuntimeError("Playwright is being installed on this PC automatically (one-time setup, a few minutes). Try again shortly.")
    from playwright.async_api import async_playwright

    pw = await async_playwright().start()
    try:
        browser = await pw.chromium.launch(headless=True)
    except Exception as exc:
        if "Executable doesn't exist" in str(exc) or "was downloaded" in str(exc):
            await pw.stop()
            _kick_pw_install()
            raise RuntimeError("Playwright Chromium is being installed on this PC automatically (one-time setup). Try again shortly.") from exc
        raise
    context = await browser.new_context(viewport={"width": 1280, "height": 800})
    page = await context.new_page()
    _browser.update({"pw": pw, "browser": browser, "context": context, "page": page})
    return page


async def _browser_action(payload: dict) -> dict:
    op = str(payload.get("op") or "status")
    try:
        if op == "status":
            page = _browser["page"]
            state = _pw_state()
            if state == "missing":
                # Opening the deck Browser on a machine without Playwright
                # starts the one-time auto-install in the background.
                _kick_pw_install()
                state = _pw_state()
            return {
                "active": bool(page), "url": page.url if page else "",
                "title": await page.title() if page else "",
                "playwright": state, "playwright_log": _pw_install.get("tail", "")[-500:],
                "playwright_error": _pw_install.get("error", ""),
            }
        if op == "close":
            for k in ("context","browser"):
                obj = _browser.get(k)
                if obj:
                    try: await obj.close()
                    except Exception: pass
            pw = _browser.get("pw")
            if pw:
                try: await pw.stop()
                except Exception: pass
            _browser.update({"pw": None, "browser": None, "context": None, "page": None})
            return {"ok": True, "active": False}
        page = await _browser_ensure()
        if op == "navigate":
            url = str(payload.get("url") or "").strip()
            if not url: return {"error": "url required"}
            if not url.startswith("http"): url = "https://" + url
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            except Exception:
                pass
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "back":
            try: await page.go_back(wait_until="domcontentloaded", timeout=10000)
            except Exception: pass
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "forward":
            try: await page.go_forward(wait_until="domcontentloaded", timeout=10000)
            except Exception: pass
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "reload":
            try: await page.reload(wait_until="domcontentloaded", timeout=10000)
            except Exception: pass
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "screenshot":
            quality = max(30, min(90, int(payload.get("quality") or 55)))
            data = await page.screenshot(full_page=bool(payload.get("full")), type="jpeg", quality=quality)
            import base64
            return {"ok": True, "url": page.url, "title": await page.title(), "mime": "image/jpeg", "base64": base64.b64encode(data).decode("ascii")}
        if op == "click":
            selector = payload.get("selector"); text = payload.get("text")
            x = payload.get("x"); y = payload.get("y")
            if x is not None and y is not None:
                await page.mouse.click(float(x), float(y))
            elif selector: await page.click(str(selector), timeout=8000)
            elif text: await page.get_by_text(str(text), exact=False).first.click(timeout=8000)
            else: return {"error": "selector, text, or x/y required"}
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "scroll":
            await page.mouse.wheel(float(payload.get("deltaX") or 0), float(payload.get("deltaY") or 0))
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "press":
            key = str(payload.get("key") or "")
            if not key: return {"error": "key required"}
            await page.keyboard.press(key)
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "type":
            selector = payload.get("selector"); text = str(payload.get("text") or "")
            if selector: await page.fill(str(selector), text, timeout=8000)
            else: await page.keyboard.type(text)
            if payload.get("press_enter"): await page.keyboard.press("Enter")
            return {"ok": True, "url": page.url, "title": await page.title()}
        if op == "inspect":
            selector = str(payload.get("selector") or "body")
            result = await page.evaluate("""(selector) => { const el=document.querySelector(selector); if(!el) return {found:false,selector}; const r=el.getBoundingClientRect(); const attrs={}; for(const a of (el.attributes||[])) attrs[a.name]=a.value; return {found:true,selector,tag:el.tagName.toLowerCase(),id:el.id||null,classes:Array.from(el.classList||[]),text:(el.innerText||el.textContent||'').trim().slice(0,500),outerHTML:(el.outerHTML||'').slice(0,1200),attrs,box:{x:r.x,y:r.y,width:r.width,height:r.height}}; }""", selector)
            return {"ok": True, "url": page.url, "title": await page.title(), "element": result}
        if op == "pick":
            result = await page.evaluate("""({x,y}) => { const el=document.elementFromPoint(x,y); if(!el) return {found:false}; const r=el.getBoundingClientRect(); let sel=el.tagName.toLowerCase(); if(el.id) sel='#'+CSS.escape(el.id); else if(el.getAttribute('data-testid')) sel=`[data-testid="${el.getAttribute('data-testid')}"]`; else if(el.classList.length) sel+='.'+Array.from(el.classList).slice(0,2).map(c=>CSS.escape(c)).join('.'); return {found:true,selector:sel,tag:el.tagName.toLowerCase(),id:el.id||null,classes:Array.from(el.classList||[]),text:(el.innerText||el.textContent||'').trim().slice(0,500),outerHTML:(el.outerHTML||'').slice(0,1200),box:{x:r.x,y:r.y,width:r.width,height:r.height}}; }""", {"x": float(payload.get("x") or 0), "y": float(payload.get("y") or 0)})
            return {"ok": True, "url": page.url, "title": await page.title(), "element": result}
        return {"error": f"Unknown browser op: {op}"}
    except Exception as exc:
        return {"error": str(exc)}

async def _api_action(payload: dict, client: httpx.AsyncClient) -> dict:
    method = str(payload.get("method") or "GET").upper()
    path = str(payload.get("path") or "/")
    if not path.startswith("/"):
        path = "/" + path
    query = payload.get("query") or {}
    body = payload.get("body")
    try:
        response = await client.request(
            method, f"{LOCAL_URL}{path}", params=query,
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


def _resolve_device_name(host: str) -> str:
    """Best-effort name for a LAN host: NetBIOS (Windows) then reverse DNS."""
    if os.name == "nt":
        try:
            result = subprocess.run(["nbtstat", "-A", host], capture_output=True,
                                    text=True, timeout=3,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in (result.stdout or "").splitlines():
                if "<00>" in line and "UNIQUE" in line.upper():
                    name = line.split()[0].strip()
                    if name:
                        return name[:64]
        except Exception:
            pass
    try:
        name, _, _ = socket.gethostbyaddr(host)
        if name and name != host:
            return name.split(".")[0][:64]
    except Exception:
        pass
    return ""


def _scan_network() -> dict:
    """Discover live hosts on the local WiFi/LAN subnets (Windows agent)."""
    import ipaddress
    from concurrent.futures import ThreadPoolExecutor

    nets = []
    try:
        import psutil
        for _iface, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = ipaddress.ip_address(addr.address)
                if not ip.is_private or ip.is_loopback or ip.is_link_local:
                    continue
                try:
                    net = ipaddress.ip_network(f"{addr.address}/{addr.netmask}", strict=False)
                except ValueError:
                    continue
                if net.prefixlen < 16 or net.num_addresses > 65536:
                    continue
                if not any(net == existing for existing in nets):
                    nets.append(net)
    except Exception as exc:
        return {"hosts": [], "error": str(exc)[:300], "scanned": 0}

    nets = nets[:2]
    targets = []
    for net in nets:
        hosts = list(net.hosts())
        if len(hosts) > 256:
            hosts = hosts[:256]
        targets.extend(str(host) for host in hosts)
    targets = list(dict.fromkeys(targets))

    def ping(host: str):
        try:
            args = ["ping", "-n", "1", "-w", "300", host]
            if os.name != "nt":
                args = ["ping", "-c", "1", "-W", "1", host]
            result = subprocess.run(args, capture_output=True, text=True,
                                    timeout=2, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
            return host if result.returncode == 0 else None
        except Exception:
            return None

    alive = []
    with ThreadPoolExecutor(max_workers=96) as pool:
        for host in pool.map(ping, targets):
            if host:
                alive.append(host)

    # MAC addresses from the ARP cache (already refreshed by the pings)
    macs = {}
    try:
        arp = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        for line in (arp.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].count(".") == 3:
                macs[parts[0]] = parts[1]
    except Exception:
        pass

    names = {}
    if alive:
        from concurrent.futures import ThreadPoolExecutor as _Pool
        with _Pool(max_workers=min(16, len(alive))) as pool:
            futures = {pool.submit(_resolve_device_name, host): host for host in alive}
            for future, host in futures.items():
                try:
                    names[host] = future.result(timeout=6)
                except Exception:
                    names[host] = ""

    hosts = []
    for host in sorted(alive, key=lambda h: ipaddress.ip_address(h)):
        hosts.append({
            "ip": host,
            "mac": macs.get(host, ""),
            "name": names.get(host, ""),
            "type": "device",
        })
    return {
        "hosts": hosts,
        "subnets": [str(net) for net in nets],
        "scanned": len(targets),
        "at": time.time(),
    }


async def handle(msg: dict, client: httpx.AsyncClient) -> dict:
    action = msg.get("action")
    try:
        if action == "status":
            return _system_status()
        if action == "shell":
            return await asyncio.wait_for(asyncio.to_thread(
                _run_shell, str(msg.get("command") or ""), msg.get("cwd"),
                int(msg.get("timeout", SHELL_TIMEOUT))
            ), timeout=COMMAND_TIMEOUT + 10)
        if action == "ps5":
            return await _ps5(msg.get("payload") or {}, client)
        if action == "api":
            return await _api_action(msg.get("payload") or {}, client)
        if action == "browser":
            return await _browser_action(msg.get("payload") or {})
        if action == "ping":
            return {"ok": True, "time": time.time()}
        if action == "scan":
            return await asyncio.wait_for(asyncio.to_thread(_scan_network), timeout=90)
        return {"error": f"Unknown action: {action}"}
    except asyncio.TimeoutError:
        return {"error": f"Action '{action}' timed out"}
    except Exception as exc:
        return {"error": str(exc), "traceback": traceback.format_exc()[-2000:]}


# --- MCP self-provisioning ---------------------------------------------------
# Pairing alone does not install the Hivedeck MCP server into local AI clients
# (join.ps1 does that manually). On every agent start, register it when the
# tool ships in this repo so a connected Windows device is MCP-ready without
# extra setup. Best effort: failures are logged, never block pairing.
_MCP_CHECK_CACHE: dict[str, Any] = {"t": 0.0, "v": False}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _mcp_registered() -> bool:
    now = time.monotonic()
    if _MCP_CHECK_CACHE["v"] and now - _MCP_CHECK_CACHE["t"] < 60:
        return True
    import shutil

    found = shutil.which("hivedeck-mcp") is not None
    if not found:
        marker = _repo_root() / ".hivedeck-mcp-registered"
        found = marker.exists()
    if not found:
        # Look for our server name in common client configs.
        home = Path.home()
        candidates = [
            home / ".config" / "opencode" / "opencode.json",
            home / ".claude.json",
            home / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json",
            home / "AppData" / "Roaming" / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev" / "settings" / "cline_mcp_settings.json",
        ]
        for cfg in candidates:
            try:
                if cfg.exists() and "hivedeck-mcp" in cfg.read_text(encoding="utf-8", errors="ignore"):
                    found = True
                    break
            except Exception:
                continue
    _MCP_CHECK_CACHE.update(t=now, v=found)
    return found


def _ensure_mcp_registered() -> bool:
    """Register hivedeck-mcp into local AI clients if the tool is present."""
    tool = _repo_root() / "tools" / "hivedeck-mcp.py"
    if not tool.exists():
        log("WARN", f"MCP tool not found at {tool}; skipping registration")
        return False
    if _mcp_registered():
        return True
    try:
        result = subprocess.run(
            [sys.executable, str(tool), "--install-config"],
            capture_output=True, text=True, timeout=60,
        )
        log("INFO", f"MCP install-config exit={result.returncode}: {(result.stdout or result.stderr or '')[:300]}")
        if result.returncode == 0:
            try:
                (_repo_root() / ".hivedeck-mcp-registered").write_text("ok\n", encoding="utf-8")
            except Exception:
                pass
            _MCP_CHECK_CACHE.update(t=time.monotonic(), v=True)
            return True
    except Exception as exc:
        log("WARN", f"MCP registration failed: {exc}")
    return False


# --- main loop ---------------------------------------------------------------
async def _command_handler(ws, msg: dict, client: httpx.AsyncClient) -> None:
    command_id = msg.get("command_id")
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(handle(msg, client), timeout=COMMAND_TIMEOUT)
    except asyncio.TimeoutError:
        result = {"error": f"Command timed out after {COMMAND_TIMEOUT}s"}
    except Exception as exc:
        result = {"error": str(exc), "traceback": traceback.format_exc()[-2000:]}
    try:
        await ws.send(json.dumps({
            "type": "command_result",
            "command_id": command_id,
            "result": result,
        }))
        log("INFO", f"command {command_id} done in {time.monotonic() - started:.2f}s")
    except Exception as exc:
        log("ERROR", f"failed to send result for {command_id}: {exc}")


async def agent_loop() -> None:
    global _http
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), limits=httpx.Limits(max_connections=40)) as client:
        _http = client
        token = await pair_if_needed(client)
        # Self-provision MCP registration on every connect (idempotent).
        try:
            await asyncio.to_thread(_ensure_mcp_registered)
        except Exception as exc:
            log("WARN", f"MCP registration skipped: {exc}")
        # Self-provision Playwright for the deck Browser (background, once).
        _kick_pw_install()
        ws_url = HUB_URL.replace("https://", "wss://").replace("http://", "ws://") + f"/ws/agent?token={token}"
        backoff = RECONNECT_MIN
        while not _stop.is_set():
            try:
                async with websockets.connect(
                    ws_url, ping_interval=20, ping_timeout=20,
                    open_timeout=10, close_timeout=5, max_size=8 * 1024 * 1024,
                ) as ws:
                    backoff = RECONNECT_MIN
                    await ws.send(json.dumps({
                        "type": "hello",
                        "capabilities": CAPABILITIES + (["mcp"] if _mcp_registered() else []),
                        "name": DEVICE_NAME, "version": "2.1.0",
                    }))
                    log("INFO", f"Connected to hub at {HUB_URL}")

                    async def heartbeat() -> None:
                        while not _stop.is_set():
                            await asyncio.sleep(HEARTBEAT)
                            try:
                                await ws.send(json.dumps({"type": "heartbeat", "status": _system_status()}))
                            except Exception:
                                break

                    hb = asyncio.create_task(heartbeat())
                    try:
                        async for raw in ws:
                            if _stop.is_set():
                                break
                            try:
                                msg = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            if msg.get("type") == "command":
                                asyncio.create_task(_command_handler(ws, msg, client))
                            elif msg.get("type") == "ping":
                                await ws.send(json.dumps({"type": "pong"}))
                    finally:
                        hb.cancel()
                        try:
                            await hb
                        except asyncio.CancelledError:
                            pass
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log("WARN", f"Connection error: {exc}; retrying in {backoff:.1f}s")
                jitter = random.uniform(0, backoff * 0.3)
                try:
                    await asyncio.wait_for(_stop.wait(), timeout=backoff + jitter)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2, RECONNECT_MAX)
        log("INFO", "Agent stopped")


def _signal_handler() -> None:
    log("INFO", "Shutdown signal received")
    _stop.set()


if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            pass
    try:
        loop.run_until_complete(agent_loop())
    except KeyboardInterrupt:
        _stop.set()
    finally:
        loop.close()
