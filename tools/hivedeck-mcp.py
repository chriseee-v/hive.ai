#!/usr/bin/env python3
"""Hivedeck MCP server - zero dependencies, Python 3.8+ stdlib only.

Exposes every Hivedeck capability as an MCP tool so any AI client
(T3 Code, Claude Desktop, Cursor, Windsurf, ...) can drive the whole fleet.

The server is *fast*: no third-party imports, ~40 ms startup, one file.

Transport: stdio (newline-delimited JSON-RPC 2.0).

Environment
-----------
HIVEDECK_API        API base (default http://127.0.0.1:8787/api, auto-falls
                    back to https://hivedeck.perch-kingsnake.ts.net/api)
HIVEDECK_TOKEN      Static admin JWT (optional)
HIVEDECK_USER       Hub username for auto-login (default: admin)
HIVEDECK_PASSWORD   Hub password for auto-login
HIVEDECK_MACHINE    Default target machine (default: primary online agent)
HIVEDECK_TIMEOUT    Default request timeout in seconds (default 120)

CLI
---
  hivedeck-mcp               run the MCP stdio server
  hivedeck-mcp --selftest    print connectivity + machine list
  hivedeck-mcp --install-config
                             register this server in every MCP client found
                             on this machine (Claude Desktop, Cursor, opencode)
"""

from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "3.0.0"

PRIMARY_API = os.environ.get("HIVEDECK_API", "").strip().rstrip("/")
FALLBACK_API = "https://hivedeck.perch-kingsnake.ts.net/api"
DEFAULT_API = "http://127.0.0.1:8787/api"

USER = os.environ.get("HIVEDECK_USER", "admin").strip()
PASSWORD = os.environ.get("HIVEDECK_PASSWORD", "").strip()
STATIC_TOKEN = os.environ.get("HIVEDECK_TOKEN", "").strip()
DEFAULT_MACHINE = os.environ.get("HIVEDECK_MACHINE", "").strip()
TIMEOUT = float(os.environ.get("HIVEDECK_TIMEOUT", "120"))

HOME = os.path.expanduser("~")
STATE_DIR = os.path.join(HOME, ".hivedeck")
TOKEN_FILE = os.path.join(STATE_DIR, "token.json")
IS_WIN = os.name == "nt"

_API = PRIMARY_API or DEFAULT_API
_TOKEN = ""
_TOKEN_EXP = 0.0
_DEVICES = {"at": 0.0, "v": None}


# --------------------------------------------------------------------------
# logging (stderr only - stdout is the protocol channel)
# --------------------------------------------------------------------------
def log(*parts) -> None:
    try:
        sys.stderr.write("[hivedeck-mcp] " + " ".join(str(p) for p in parts) + "\n")
        sys.stderr.flush()
    except Exception:
        pass


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status, detail):
        self.status = status
        self.detail = detail
        super().__init__("HTTP %s: %s" % (status, detail))


def _parse(raw):
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        return {"text": raw.decode("utf-8", errors="replace")[:4000]}


def _jwt_exp(token):
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return float(json.loads(base64.urlsafe_b64decode(part)).get("exp", 0))
    except Exception:
        return 0.0


def _load_token():
    global _TOKEN, _TOKEN_EXP
    if STATIC_TOKEN:
        _TOKEN, _TOKEN_EXP = STATIC_TOKEN, _jwt_exp(STATIC_TOKEN) or (time.time() + 3600)
        return _TOKEN
    try:
        with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("api") == _API and float(data.get("exp", 0)) > time.time() + 120:
            _TOKEN = data.get("token", "")
            _TOKEN_EXP = float(data["exp"])
    except Exception:
        pass
    return _TOKEN


def _save_token(token):
    global _TOKEN, _TOKEN_EXP
    _TOKEN = token
    _TOKEN_EXP = _jwt_exp(token) or (time.time() + 3600)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(TOKEN_FILE, "w", encoding="utf-8") as fh:
            json.dump({"api": _API, "token": token, "exp": _TOKEN_EXP}, fh)
        try:
            os.chmod(TOKEN_FILE, 0o600)
        except Exception:
            pass
    except Exception as exc:
        log("token cache write failed:", exc)


def _request(method, path, body=None, auth=True, timeout=None, base=None):
    url = (base or _API) + path
    data = None
    headers = {"Accept": "application/json", "User-Agent": "hivedeck-mcp/" + VERSION}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if auth:
        token = _TOKEN or _load_token()
        if token:
            headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as resp:
            return resp.status, _parse(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, _parse(exc.read())
    except urllib.error.URLError as exc:
        if base is None and _API != FALLBACK_API:
            # localhost not reachable (e.g. laptop off the hub box) -> tailnet
            try:
                _switch_api(FALLBACK_API)
                return _request(method, path, body, auth, timeout, base=FALLBACK_API)
            except Exception:
                pass
        raise ApiError(0, str(getattr(exc, "reason", exc)))
    except Exception as exc:
        raise ApiError(0, str(exc))


def _switch_api(new_base):
    global _API, _DEVICES
    if new_base != _API:
        log("switching API base to", new_base)
        _API = new_base
        _DEVICES = {"at": 0.0, "v": None}
        _load_token()


def _prefer_local():
    """If this host runs its own hub, talk to it directly instead of the tailnet."""
    global _API
    if _API == DEFAULT_API:
        return
    try:
        status, _ = _request("GET", "/devices", base=DEFAULT_API, timeout=1.5)
    except Exception:
        return
    if status in (200, 401, 403):
        _switch_api(DEFAULT_API)


def _login():
    if not PASSWORD:
        raise ApiError(401, "no credentials: set HIVEDECK_PASSWORD (or HIVEDECK_TOKEN)")
    status, data = _request("POST", "/auth/login",
                            {"username": USER, "password": PASSWORD},
                            auth=False, timeout=20)
    token = (data or {}).get("access_token")
    if status != 200 or not token:
        raise ApiError(status, data)
    _save_token(token)
    log("logged in as", USER)
    return token


def api(method, path, body=None, timeout=None, _retry=True):
    try:
        status, data = _request(method, path, body, timeout=timeout)
    except ApiError:
        raise
    if status == 401 and _retry and (PASSWORD or STATIC_TOKEN):
        _login()
        return api(method, path, body, timeout, _retry=False)
    if status >= 400:
        raise ApiError(status, data)
    return data


# --------------------------------------------------------------------------
# machines
# --------------------------------------------------------------------------
def devices(force=False):
    now = time.time()
    if not force and _DEVICES["v"] is not None and now - _DEVICES["at"] < 20:
        return _DEVICES["v"]
    data = api("GET", "/devices", timeout=15)
    rows = data.get("devices", []) if isinstance(data, dict) else []
    _DEVICES["v"] = rows
    _DEVICES["at"] = now
    return rows


def _primary():
    pref = os.environ.get("HIVEDECK_PRIMARY_DEVICE", "").strip()
    rows = devices()
    live = [d for d in rows if d.get("is_online") and d.get("is_enabled", True)]
    if pref:
        for d in live:
            if str(d.get("id")) == pref:
                return d
    for d in live:
        if "shell" in (d.get("capabilities") or []):
            return d
    if live:
        return live[0]
    raise ApiError(503, "no Hivedeck agent is online")


def resolve(machine):
    """Map a friendly machine name to a device row. 'local' means this host."""
    name = (machine or DEFAULT_MACHINE or "").strip()
    low = name.lower()
    if low in ("local", "here", "self", "localhost", "this-host", "this_host"):
        return {"id": "local", "name": platform.node() or "local", "os": platform.system(),
                "is_online": True, "is_enabled": True, "capabilities": ["shell"], "_local": True}
    if not name or low in ("auto", "default", "primary", "any", "this", "this-pc", "pc", "windows"):
        return _primary()
    rows = devices()
    if low.startswith("hive-") and low[5:].isdigit():
        for d in rows:
            if int(d.get("id", -1)) == int(low[5:]):
                return d
    if low.isdigit():
        for d in rows:
            if int(d.get("id", -1)) == int(low):
                return d
    for d in rows:
        if str(d.get("name", "")).lower() == low:
            return d
    for d in rows:
        if low in str(d.get("name", "")).lower():
            return d
    known = ", ".join("%s(%s)" % (d.get("name"), d.get("id")) for d in rows) or "none"
    raise ApiError(404, "unknown machine %r; known: %s" % (machine, known))


_OS_CACHE = {}


def _is_windows(dev):
    if dev.get("_local"):
        return IS_WIN
    did = dev.get("id")
    if did in _OS_CACHE:
        return _OS_CACHE[did]
    osname = str(dev.get("os") or "").lower()
    if "win" in osname:
        _OS_CACHE[did] = True
        return True
    if any(k in osname for k in ("linux", "darwin", "mac")):
        _OS_CACHE[did] = False
        return False
    res = run_shell(dev, "$env:OS", timeout=20)
    win = "Windows_NT" in ((res.get("stdout") or "") + (res.get("stderr") or ""))
    _OS_CACHE[did] = win
    return win


def run_shell(dev, command, timeout=120, cwd=None):
    if dev.get("_local"):
        if IS_WIN:
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-Command", command]
        else:
            argv = ["bash", "-lc", command]
        try:
            proc = subprocess.run(argv, cwd=cwd or None, capture_output=True,
                                  text=True, timeout=max(1, min(int(timeout), 600)),
                                  stdin=subprocess.DEVNULL)
            return {"exit_code": proc.returncode, "stdout": proc.stdout[-20000:],
                    "stderr": proc.stderr[-20000:], "timed_out": False}
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode(errors="replace")
            err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode(errors="replace")
            return {"exit_code": None, "stdout": out[-20000:],
                    "stderr": (err + "\n[TIMED OUT]")[-20000:], "timed_out": True}
    body = {"command": command, "timeout": max(1, min(int(timeout), 600))}
    if cwd:
        body["cwd"] = cwd
    return api("POST", "/devices/%s/shell" % dev["id"], body, timeout=int(timeout) + 25)


def push_bytes(dev, name, content):
    """Copy bytes to the remote temp directory over the shell channel.

    Returns the temp path expression the remote shell understands.
    """
    payload = base64.b64encode(content).decode("ascii")
    chunks = [payload[i:i + 7000] for i in range(0, len(payload), 7000)]
    win = _is_windows(dev)
    if win:
        b64 = "(Join-Path $env:TEMP '%s.b64')" % name
        out = "(Join-Path $env:TEMP '%s')" % name
        res = run_shell(dev, "[IO.File]::WriteAllText(%s,'')" % b64, timeout=60)
        for chunk in chunks:
            res = run_shell(dev, "[IO.File]::AppendAllText(%s,'%s')" % (b64, chunk), timeout=60)
        res = run_shell(dev, "[IO.File]::WriteAllBytes(%s,[Convert]::FromBase64String("
                             "[IO.File]::ReadAllText(%s))); Remove-Item %s -Force"
                             % (out, b64, b64), timeout=60)
        remote = "$env:TEMP\\" + name
    else:
        tmp = "/tmp/%s.b64" % name
        dest = "/tmp/%s" % name
        res = run_shell(dev, ": > '%s'" % tmp, timeout=60)
        for chunk in chunks:
            res = run_shell(dev, "printf '%%s' '%s' >> '%s'" % (chunk, tmp), timeout=60)
        res = run_shell(dev, "base64 -d '%s' > '%s' && rm -f '%s'" % (tmp, dest, tmp), timeout=60)
        remote = dest
    if res.get("exit_code") not in (0, None):
        raise ApiError(500, "file transfer failed: %s" % (res.get("stderr") or res))
    return remote


def _python_on(dev):
    for cand in ("python3", "python", "py"):
        res = run_shell(dev, "%s --version" % cand, timeout=25)
        if res.get("exit_code") == 0 and "Python 3" in ((res.get("stdout") or "") + (res.get("stderr") or "")):
            return cand
    return None


# --------------------------------------------------------------------------
# formatting helpers
# --------------------------------------------------------------------------
def fmt_shell(res):
    rc = res.get("exit_code")
    out = (res.get("stdout") or "").rstrip()
    err = (res.get("stderr") or "").rstrip()
    lines = ["exit_code: %s" % ("?" if rc is None else rc)]
    if out:
        lines.append("stdout:\n" + out)
    if err:
        lines.append("stderr:\n" + err)
    if res.get("timed_out"):
        lines.append("[TIMED OUT]")
    return "\n".join(lines)


def fmt_machines(rows):
    if not rows:
        return "No machines registered."
    lines = ["ID   NAME                      STATUS   CAPABILITIES"]
    for d in rows:
        lines.append("%-4s %-25s %-8s %s" % (
            d.get("id", "?"),
            str(d.get("name", "?"))[:25],
            "online" if d.get("is_online") else "offline",
            ",".join(d.get("capabilities") or []),
        ))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# tool implementations
# --------------------------------------------------------------------------
def t_machines(args):
    rows = devices(force=True)
    return fmt_machines(rows)


def t_shell(args):
    dev = resolve(args.get("machine", ""))
    command = args.get("command") or ""
    if not command.strip():
        raise ApiError(400, "command is required")
    timeout = int(args.get("timeout") or 120)
    res = run_shell(dev, command, timeout=timeout, cwd=args.get("cwd"))
    return "machine: %s (%s)\n%s" % (dev.get("name"), dev.get("id"), fmt_shell(res))


def t_status(args):
    dev = resolve(args.get("machine", ""))
    out = ["=== Hivedeck ===", fmt_machines(devices())]
    try:
        music = api("GET", "/music", timeout=15)
        now = (music.get("current") or {}).get("title")
        out.append("\nMusic: %s%s" % (music.get("status", "?"),
                                      (" - " + now) if now else ""))
    except ApiError as exc:
        out.append("\nMusic: unavailable (%s)" % exc)
    try:
        ps5 = api("GET", "/ps5", timeout=25)
        out.append("PS5: %s reachable=%s paired=%s" % (
            ps5.get("state", "?"), ps5.get("reachable"), ps5.get("account_paired")))
    except ApiError as exc:
        out.append("PS5: unavailable (%s)" % exc)
    if dev.get("_local"):
        out.append("\nTarget: this host (%s)" % platform.node())
    else:
        try:
            st = api("GET", "/devices/%s/status" % dev["id"], timeout=30)
            mem = (st.get("memory") or {}).get("percent")
            out.append("\nTarget %s: cpu=%s%% mem=%s%%" % (
                dev.get("name"), st.get("cpu_percent"), mem))
        except ApiError as exc:
            out.append("\nTarget %s: status unavailable (%s)" % (dev.get("name"), exc))
    return "\n".join(out)


def t_api(args):
    method = (args.get("method") or "GET").upper()
    path = args.get("path") or "/"
    if not path.startswith("/"):
        path = "/" + path
    body = args.get("body")
    if isinstance(body, str) and body.strip():
        try:
            body = json.loads(body)
        except Exception:
            pass
    data = api(method, path, body, timeout=int(args.get("timeout") or 120))
    return json.dumps(data, indent=2, ensure_ascii=False)[:20000]


def t_music_state(args):
    data = api("GET", "/music", timeout=20)
    if not data.get("available"):
        return "Music server unavailable" + (" (%s)" % data["error"] if data.get("error") else "")
    lines = ["Status: %s" % data.get("status")]
    cur = data.get("current")
    if cur:
        lines.append("Now playing: %s  [%ss, pos %ss]" % (
            cur.get("title", "?"), cur.get("duration", 0), round(cur.get("pos", 0))))
    lines.append("Queue: %d track(s)" % len(data.get("queue") or []))
    lines.append("Master volume: %s%%" % data.get("master"))
    if data.get("error"):
        lines.append("Error: %s" % data["error"])
    return "\n".join(lines)


def t_music_play(args):
    query = (args.get("query") or "").strip()
    if not query:
        raise ApiError(400, "query is required")
    if query.startswith("http"):
        url, title = query, query
    else:
        found = api("GET", "/music/search?q=" + urllib.parse.quote(query), timeout=40)
        results = found.get("results") or found.get("items") or []
        if not results:
            return "No results for: %s" % query
        url = results[0].get("url") or ""
        title = results[0].get("title") or query
        if not url:
            return "Search result had no URL for: %s" % query
    api("POST", "/music", {"op": "add", "url": url}, timeout=60)
    api("POST", "/music", {"op": "play"}, timeout=30)
    return "Queued and playing: %s\n%s" % (title, url)


def _music_op(op, extra=None):
    body = {"op": op}
    if extra:
        body.update(extra)
    api("POST", "/music", body, timeout=30)
    return op


def t_music_pause(args):
    _music_op("pause")
    return "Paused"


def t_music_next(args):
    _music_op("next")
    return "Skipped to next track"


def t_music_prev(args):
    _music_op("prev")
    return "Previous track"


def t_music_stop(args):
    _music_op("stop")
    return "Stopped"


def t_music_volume(args):
    vol = int(args.get("volume", 50))
    _music_op("master", {"value": max(0, min(100, vol))})
    return "Volume set to %d%%" % vol


def t_music_search(args):
    query = (args.get("query") or "").strip()
    data = api("GET", "/music/search?q=" + urllib.parse.quote(query), timeout=40)
    results = data.get("results") or data.get("items") or []
    if not results:
        return "No results for: %s" % query
    lines = ["%d. %s\n   %s" % (i + 1, r.get("title", "?"), r.get("url", ""))
             for i, r in enumerate(results[:10])]
    return "\n".join(lines)


def t_music_devices(args):
    data = api("GET", "/music/devices", timeout=20)
    rows = data.get("devices") or [] if isinstance(data, dict) else []
    if not rows:
        return "No audio devices"
    return "\n".join("%-40s %s" % (d.get("id", "?"), d.get("name", "?")) for d in rows)


def t_lights(args):
    on = bool(args.get("on", True))
    api("POST", "/lights", {"op": "on" if on else "off"}, timeout=25)
    return "Lights on" if on else "Lights off"


def t_ps5_status(args):
    data = api("GET", "/ps5", timeout=30)
    return json.dumps(data, indent=2, ensure_ascii=False)[:8000]


def t_ps5_action(args):
    op = args.get("op") or "go_home"
    api("POST", "/ps5/action", {"op": op}, timeout=180)
    return "PS5: %s" % op


def t_tasks(args):
    data = api("GET", "/tasks", timeout=25)
    rows = data if isinstance(data, list) else data.get("tasks", [])
    if not rows:
        return "No tasks"
    return "\n".join("%-8s %-12s %s" % (
        str(t.get("id", "?"))[:8], t.get("status", "?"),
        (t.get("prompt") or "")[:70]) for t in rows[:25])


def t_services(args):
    data = api("GET", "/system/services", timeout=25)
    out = []
    for svc in data.get("services", []):
        out.append("\n=== %s (%s) ===\n  %s" % (
            svc.get("name"), svc.get("tab"), svc.get("answers")))
        for key, val in (svc.get("endpoints") or {}).items():
            out.append("    %-18s %s" % (key + ":", val))
    if data.get("hint"):
        out.append("\nHint: %s" % data["hint"])
    return "\n".join(out) or "No services"


def t_fan_status(args):
    data = api("GET", "/fan/status", timeout=60)
    lines = ["=== Fan / Thermal ===",
             "CPU load: %s%%" % data.get("cpu_load_percent"),
             "CPU temp: %s" % (("%s C" % data["cpu_temp_c"]) if data.get("cpu_temp_c") is not None else "unavailable"),
             "Power plan: %s" % data.get("power_plan"),
             "GPU: %s" % data.get("gpu", "unavailable")]
    procs = data.get("top_processes_by_cpu_time") or []
    if procs:
        lines.append("\nTop processes by total CPU time:")
        lines += ["  %-20s %s s" % (p.get("name"), p.get("cpu_seconds")) for p in procs]
    if data.get("note"):
        lines.append("\n" + data["note"])
    return "\n".join(lines)


def t_fan_hogs(args):
    data = api("GET", "/fan/hogs", timeout=60)
    hogs = data.get("hogs") or []
    if not hogs:
        return "No known CPU-heavy processes detected"
    return "\n".join("%-18s %6s%% of one core (machine has %s logical cores)" %
                     (h["process"], h["cpu_percent"], data.get("cpu_cores")) for h in hogs)


def t_fan_power(args):
    plan = (args.get("plan") or "").strip()
    if not plan:
        raise ApiError(400, "plan is required: balanced, power-saver, high-performance, ultimate")
    data = api("POST", "/fan/power-plan", {"plan": plan}, timeout=40)
    return "Power plan set to %s\n%s" % (data.get("plan"), data.get("active", ""))


def t_fan_boost(args):
    data = api("POST", "/fan/cooler-boost", {}, timeout=40)
    return "Cooler Boost toggle: %s\n%s" % (data.get("action"), data.get("note", ""))


def t_fan_folding(args):
    enable = bool(args.get("enable", False))
    data = api("POST", "/fan/folding", {"enable": enable}, timeout=60)
    return "%s\n%s" % (data.get("action"), data.get("note", ""))


def t_install_mcp(args):
    dev = resolve(args.get("machine", ""))
    if dev.get("_local"):
        return ("This machine is the MCP host; it is already installed here.\n"
                "Run: hivedeck-mcp --install-config")
    win = _is_windows(dev)
    with open(os.path.abspath(__file__), "rb") as fh:
        content = fh.read()
    py = _python_on(dev)
    if not py:
        return "Python 3 was not found on %s; install Python first." % dev.get("name")

    tmp = push_bytes(dev, "hivedeck-mcp.py", content)
    # a remote machine cannot reach this host's loopback, so hand it the tailnet URL
    if "127.0.0.1" in _API or "localhost" in _API:
        remote_api = FALLBACK_API
    else:
        remote_api = _API
    env_prefix = ("$env:HIVEDECK_API='%s'; $env:HIVEDECK_USER='%s'; $env:HIVEDECK_PASSWORD='%s'; "
                  % (remote_api, USER, PASSWORD)) if win else \
                 ("HIVEDECK_API='%s' HIVEDECK_USER='%s' HIVEDECK_PASSWORD='%s' "
                  % (remote_api, USER, PASSWORD))

    if win:
        res = run_shell(dev, "New-Item -ItemType Directory -Force -Path \"$env:USERPROFILE\\.hivedeck\" | Out-Null; "
                             "Move-Item -Force (Join-Path $env:TEMP 'hivedeck-mcp.py') \"$env:USERPROFILE\\.hivedeck\\hivedeck-mcp.py\"; "
                             "%s& '%s' \"$env:USERPROFILE\\.hivedeck\\hivedeck-mcp.py\" --install-config"
                             % (env_prefix, py), timeout=180)
    else:
        res = run_shell(dev, "mkdir -p \"$HOME/.hivedeck\" && mv -f '%s' \"$HOME/.hivedeck/hivedeck-mcp.py\" "
                             "&& chmod +x \"$HOME/.hivedeck/hivedeck-mcp.py\" && "
                             "%s'%s' \"$HOME/.hivedeck/hivedeck-mcp.py\" --install-config"
                             % (tmp, env_prefix, py), timeout=180)
    return "Installed hivedeck-mcp on %s.\n\n%s" % (dev.get("name"), fmt_shell(res))



# --------------------------------------------------------------------------
# Second Brain as on-demand MCP tools (no prompt dumping)
# --------------------------------------------------------------------------
def t_brain_recall(args):
    query = str(args.get("query") or "").strip()
    if not query:
        return "query is required"
    data = api("POST", "/mcp/brain/recall", {"query": query, "limit": args.get("limit", 3)}, timeout=60)
    return str(data.get("context") or "No matching prior work.")[:8000]


def t_brain_search(args):
    query = str(args.get("query") or "").strip()
    if not query:
        return "query is required"
    data = api("POST", "/mcp/brain/search", {"query": query, "limit": args.get("limit", 5)}, timeout=60)
    rows = data.get("results") or []
    if not rows:
        return "No matching task outcomes."
    return "\n".join("[%s] %s\n  %s" % (
        r.get("score", "?"), str(r.get("prompt", ""))[:200],
        str(r.get("result_preview", ""))[:400]) for r in rows[:10])


def t_brain_facts(args):
    data = api("POST", "/mcp/brain/facts", {"q": args.get("q", ""), "limit": args.get("limit", 10)}, timeout=30)
    rows = data.get("facts") or []
    if not rows:
        return "No matching facts."
    return "\n".join("- [%s] %s" % (r.get("kind", "fact"), str(r.get("text", ""))[:400]) for r in rows[:50])


def t_brain_notes(args):
    data = api("POST", "/mcp/brain/notes", {
        "area": args.get("area", "sources"), "q": args.get("q", ""),
        "limit": args.get("limit", 10)}, timeout=30)
    rows = data.get("notes") or []
    if not rows:
        return "No matching notes."
    return "\n".join("- [%s] %s: %s" % (
        r.get("area", "?"), r.get("title", "?"), r.get("snippet", "")) for r in rows[:50])


def t_brain_read_note(args):
    note_id = str(args.get("note_id") or "").strip()
    if not note_id:
        return "note_id is required"
    data = api("POST", "/mcp/brain/read", {
        "area": args.get("area", "sources"), "note_id": note_id}, timeout=30)
    return "# %s\n\n%s" % (data.get("title", note_id), str(data.get("content", ""))[:12000])


def t_brain_remember(args):
    text = str(args.get("text") or "").strip()
    if not text:
        return "text is required"
    tags = args.get("tags") or []
    data = api("POST", "/mcp/brain/remember", {
        "text": text, "kind": args.get("kind", "fact"),
        "tags": tags if isinstance(tags, list) else []}, timeout=30)
    return "Remembered: %s (id %s)" % (text[:200], data.get("id", "?"))


def t_brain_agents(args):
    data = api("POST", "/mcp/brain/agents", {
        "q": args.get("q", ""), "limit": args.get("limit", 10)}, timeout=30)
    rows = data.get("agents") or []
    if not rows:
        return "No matching agents."
    return "\n".join("- %s [id=%s] %s%s" % (
        r.get("name", "?"), r.get("id", "?"), str(r.get("description", ""))[:220],
        "" if r.get("enabled") else " (disabled)") for r in rows[:25])



def t_brain_schema(args):
    data = api("GET", "/mcp/brain/schema", timeout=20)
    return json.dumps(data, ensure_ascii=False, indent=2)[:6000]


def t_brain_query(args):
    query = str(args.get("query") or "").strip()
    if not query:
        return "query is required"
    body = {"query": query, "limit": args.get("limit", 8)}
    if isinstance(args.get("kinds"), list):
        body["kinds"] = args["kinds"]
    data = api("POST", "/mcp/brain/query", body, timeout=60)
    items = data.get("items") or []
    if not items:
        return "No brain matches for: %s" % query
    lines = ["%s (%s)" % (str(i.get("summary", ""))[:280], i.get("type", "?")) +
             "  [id=%s]" % i.get("id", "?") for i in items[:20]]
    lines.append("Fetch detail with hivedeck_brain_fetch(type,id) only when needed.")
    return "\n".join(lines)


def t_brain_fetch(args):
    record_type = str(args.get("type") or "").strip()
    record_id = str(args.get("id") or "").strip()
    if not record_type or not record_id:
        return "type and id are required"
    data = api("POST", "/mcp/brain/fetch", {
        "type": record_type, "id": record_id,
        "area": args.get("area", "sources")}, timeout=30)
    text = data.get("text") or data.get("result") or data.get("content") or ""
    if isinstance(text, (dict, list)):
        text = json.dumps(text, ensure_ascii=False)
    return "# %s (%s)\n\n%s" % (data.get("title") or data.get("prompt") or record_id,
                                  record_type, str(text)[:12000])


# --------------------------------------------------------------------------
# tool schemas
# --------------------------------------------------------------------------
MACHINE_DESC = ("Target machine: a device id (e.g. 2), a device name, 'hive-2', "
                "'local' for the machine running this server, or omit for the primary online agent.")


def _obj(props=None, required=None):
    schema = {"type": "object", "properties": props or {}}
    if required:
        schema["required"] = required
    return schema


TOOLS = [
    {
        "name": "hivedeck_machines",
        "description": "List every machine connected to Hivedeck with online status and capabilities.",
        "inputSchema": _obj(),
        "_fn": t_machines,
    },
    {
        "name": "hivedeck_shell",
        "description": ("Run a shell command on any connected machine and return stdout, stderr and exit code. "
                        "Windows targets use PowerShell; Linux/macOS targets use bash. This is the main tool for "
                        "controlling a machine from chat."),
        "inputSchema": _obj({
            "command": {"type": "string", "description": "Command to run."},
            "machine": {"type": "string", "description": MACHINE_DESC},
            "cwd": {"type": "string", "description": "Working directory (optional)."},
            "timeout": {"type": "integer", "description": "Seconds before the command is killed (default 120, max 600)."},
        }, ["command"]),
        "_fn": t_shell,
    },
    {
        "name": "hivedeck_status",
        "description": "Overall system status: machines, music, PS5 and target machine CPU/memory.",
        "inputSchema": _obj({"machine": {"type": "string", "description": MACHINE_DESC}}),
        "_fn": t_status,
    },
    {
        "name": "hivedeck_api",
        "description": ("Call any Hivedeck REST endpoint directly (full access). Paths are relative to /api, "
                        "e.g. '/machines', '/music', '/ps5', '/tasks', '/windows/2'."),
        "inputSchema": _obj({
            "path": {"type": "string", "description": "API path starting with / (relative to /api)."},
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
            "body": {"type": "object", "description": "JSON body for POST/PUT/PATCH."},
            "timeout": {"type": "integer"},
        }, ["path"]),
        "_fn": t_api,
    },
    {
        "name": "hivedeck_music_state",
        "description": "What is playing, the queue, and the master volume.",
        "inputSchema": _obj(),
        "_fn": t_music_state,
    },
    {
        "name": "hivedeck_music_play",
        "description": "Search for a song by name (or pass a direct URL) and start playing it.",
        "inputSchema": _obj({"query": {"type": "string", "description": "Song name or media URL."}}, ["query"]),
        "_fn": t_music_play,
    },
    {
        "name": "hivedeck_music_pause",
        "description": "Pause playback.",
        "inputSchema": _obj(),
        "_fn": t_music_pause,
    },
    {
        "name": "hivedeck_music_next",
        "description": "Skip to the next track.",
        "inputSchema": _obj(),
        "_fn": t_music_next,
    },
    {
        "name": "hivedeck_music_prev",
        "description": "Go back to the previous track.",
        "inputSchema": _obj(),
        "_fn": t_music_prev,
    },
    {
        "name": "hivedeck_music_stop",
        "description": "Stop playback.",
        "inputSchema": _obj(),
        "_fn": t_music_stop,
    },
    {
        "name": "hivedeck_music_volume",
        "description": "Set the master volume (0-100).",
        "inputSchema": _obj({"volume": {"type": "integer", "description": "Volume 0-100."}}, ["volume"]),
        "_fn": t_music_volume,
    },
    {
        "name": "hivedeck_music_search",
        "description": "Search for songs without playing them.",
        "inputSchema": _obj({"query": {"type": "string"}}, ["query"]),
        "_fn": t_music_search,
    },
    {
        "name": "hivedeck_music_devices",
        "description": "List audio output devices (snapcast clients).",
        "inputSchema": _obj(),
        "_fn": t_music_devices,
    },
    {
        "name": "hivedeck_lights",
        "description": "Turn the lights on or off.",
        "inputSchema": _obj({"on": {"type": "boolean", "description": "true = on, false = off."}}, ["on"]),
        "_fn": t_lights,
    },
    {
        "name": "hivedeck_ps5_status",
        "description": "PlayStation 5 status: power state, reachability, account pairing.",
        "inputSchema": _obj(),
        "_fn": t_ps5_status,
    },
    {
        "name": "hivedeck_ps5_action",
        "description": ("Send a PS5 action: go_home, launch, play_selected, play_library_game, "
                        "close_game, close_selected, refresh."),
        "inputSchema": _obj({"op": {"type": "string", "description": "Action name."}}, ["op"]),
        "_fn": t_ps5_action,
    },
    {
        "name": "hivedeck_tasks_list",
        "description": "List recent Hivedeck tasks and their status.",
        "inputSchema": _obj(),
        "_fn": t_tasks,
    },
    {
        "name": "hivedeck_services",
        "description": "Full catalog of Hivedeck services and their API endpoints.",
        "inputSchema": _obj(),
        "_fn": t_services,
    },
    {
        "name": "hivedeck_fan_status",
        "description": "Windows fan/thermal status: CPU load, temperature, power plan, GPU and top CPU consumers. Explains why the fan is loud.",
        "inputSchema": _obj(),
        "_fn": t_fan_status,
    },
    {
        "name": "hivedeck_fan_hogs",
        "description": "Sample per-process CPU usage to find what is actually loading the CPU and spinning the fan.",
        "inputSchema": _obj(),
        "_fn": t_fan_hogs,
    },
    {
        "name": "hivedeck_fan_power_plan",
        "description": "Set the Windows power plan to influence heat/fan: balanced, power-saver, high-performance, ultimate.",
        "inputSchema": _obj({"plan": {"type": "string", "description": "Power plan name."}}, ["plan"]),
        "_fn": t_fan_power,
    },
    {
        "name": "hivedeck_fan_cooler_boost",
        "description": "Toggle MSI Cooler Boost (Fn+F7) to force maximum fan on MSI laptops.",
        "inputSchema": _obj(),
        "_fn": t_fan_boost,
    },
    {
        "name": "hivedeck_fan_folding",
        "description": "Stop or start the WinZip Folding@Home CPU worker — a common cause of an always-running fan.",
        "inputSchema": _obj({"enable": {"type": "boolean", "description": "true = start it, false = stop it."}}, ["enable"]),
        "_fn": t_fan_folding,
    },
    {
        "name": "hivedeck_install_mcp",
        "description": ("Install this MCP server on another machine connected to Hivedeck and register it in that "
                        "machine's MCP clients (Claude Desktop, Cursor, opencode)."),
        "inputSchema": _obj({"machine": {"type": "string", "description": MACHINE_DESC}}, ["machine"]),
        "_fn": t_install_mcp,
    },
    {
        "name": "hivedeck_brain_recall",
        "description": ("Recall relevant past task outcomes from the Second Brain. "
                        "Call only when prior work could help; nothing is injected automatically."),
        "inputSchema": _obj({
            "query": {"type": "string", "description": "What to recall."},
            "limit": {"type": "integer", "description": "Max results (1-10, default 3)."},
        }, ["query"]),
        "_fn": t_brain_recall,
    },
    {
        "name": "hivedeck_brain_search",
        "description": "Semantic/lexical search over stored task outcomes with scores and result previews.",
        "inputSchema": _obj({
            "query": {"type": "string", "description": "Search query."},
            "limit": {"type": "integer", "description": "Max results (1-10, default 5)."},
        }, ["query"]),
        "_fn": t_brain_search,
    },
    {
        "name": "hivedeck_brain_facts",
        "description": "List or filter stored Second Brain facts/memory entries.",
        "inputSchema": _obj({
            "q": {"type": "string", "description": "Optional text filter."},
            "limit": {"type": "integer", "description": "Max results (1-50, default 10)."},
        }),
        "_fn": t_brain_facts,
    },
    {
        "name": "hivedeck_brain_notes",
        "description": "List or filter Second Brain notes (sources or wiki).",
        "inputSchema": _obj({
            "area": {"type": "string", "description": "sources or wiki (default sources)."},
            "q": {"type": "string", "description": "Optional text filter."},
            "limit": {"type": "integer", "description": "Max results (1-50, default 10)."},
        }),
        "_fn": t_brain_notes,
    },
    {
        "name": "hivedeck_brain_read_note",
        "description": "Read one Second Brain note by id (get ids from hivedeck_brain_notes).",
        "inputSchema": _obj({
            "area": {"type": "string", "description": "sources or wiki."},
            "note_id": {"type": "string", "description": "Note id."},
        }, ["note_id"]),
        "_fn": t_brain_read_note,
    },
    {
        "name": "hivedeck_brain_remember",
        "description": "Save a durable fact to the Second Brain.",
        "inputSchema": _obj({
            "text": {"type": "string", "description": "Fact to store."},
            "kind": {"type": "string", "description": "fact, source, task, etc. (default fact)."},
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Optional tags."},
        }, ["text"]),
        "_fn": t_brain_remember,
    },
    {
        "name": "hivedeck_agents",
        "description": "Find registered swarm agents by name/description. Use instead of a giant agent roster injected into every prompt.",
        "inputSchema": _obj({
            "q": {"type": "string", "description": "Optional search term."},
            "limit": {"type": "integer", "description": "Max results (1-25, default 10)."},
        }),
        "_fn": t_brain_agents,
    },
    {
        "name": "hivedeck_brain_schema",
        "description": "Read the compact record schema and usage rules for the Second Brain. Call first if unsure.",
        "inputSchema": _obj(),
        "_fn": t_brain_schema,
    },
    {
        "name": "hivedeck_brain_query",
        "description": ("Single entry point: one compact search across facts, past task outcomes and notes. "
                        "Returns short summaries with id+type; use hivedeck_brain_fetch only for needed detail."),
        "inputSchema": _obj({
            "query": {"type": "string", "description": "Short natural-language query."},
            "kinds": {"type": "array", "items": {"type": "string"}, "description": "fact, outcome, note (default all)."},
            "limit": {"type": "integer", "description": "Max results (1-20, default 8)."},
        }, ["query"]),
        "_fn": t_brain_query,
    },
    {
        "name": "hivedeck_brain_fetch",
        "description": "Fetch full detail for one brain record by type and id from hivedeck_brain_query.",
        "inputSchema": _obj({
            "type": {"type": "string", "description": "fact, outcome or note."},
            "id": {"type": "string", "description": "Record id returned by query."},
            "area": {"type": "string", "description": "sources or wiki (notes only)."},
        }, ["type", "id"]),
        "_fn": t_brain_fetch,
    },
]
TOOL_MAP = {t["name"]: t for t in TOOLS}
# Legacy brain tools stay callable but are not advertised: agents use the
# unified hivedeck_brain_query / hivedeck_brain_fetch tools instead.
HIDDEN_TOOLS = {
    "hivedeck_brain_recall", "hivedeck_brain_search", "hivedeck_brain_facts",
    "hivedeck_brain_notes", "hivedeck_brain_read_note",
}
PUBLIC_TOOLS = [{k: v for k, v in t.items() if not k.startswith("_")}
                for t in TOOLS if t["name"] not in HIDDEN_TOOLS]


# --------------------------------------------------------------------------
# MCP protocol
# --------------------------------------------------------------------------
class McpError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def call_tool(name, args):
    tool = TOOL_MAP.get(name)
    if not tool:
        return {"content": [{"type": "text", "text": "Unknown tool: %s" % name}], "isError": True}
    try:
        text = tool["_fn"](args or {})
        return {"content": [{"type": "text", "text": str(text)}], "isError": False}
    except ApiError as exc:
        return {"content": [{"type": "text", "text": "Hivedeck error: %s" % exc}], "isError": True}
    except Exception as exc:
        log("tool %s failed:" % name, exc)
        return {"content": [{"type": "text", "text": "%s: %s" % (type(exc).__name__, exc)}], "isError": True}


def _write(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve():
    log("starting v%s, api=%s" % (VERSION, _API))
    _prefer_local()
    for raw in sys.stdin.buffer:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8", errors="replace"))
        except Exception:
            continue
        if not isinstance(msg, dict):
            continue
        method = msg.get("method")
        if not method:
            continue
        mid = msg.get("id")
        if mid is None:
            continue  # notification
        try:
            if method == "initialize":
                params = msg.get("params") or {}
                proto = params.get("protocolVersion") or "2024-11-05"
                result = {
                    "protocolVersion": proto,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "hivedeck", "version": VERSION},
                }
            elif method == "tools/list":
                result = {"tools": PUBLIC_TOOLS}
            elif method == "tools/call":
                params = msg.get("params") or {}
                result = call_tool(params.get("name"), params.get("arguments") or {})
            elif method == "ping":
                result = {}
            elif method == "resources/list":
                result = {"resources": []}
            elif method == "prompts/list":
                result = {"prompts": []}
            elif method in ("shutdown", "exit"):
                result = {}
            else:
                raise McpError(-32601, "Method not found: %s" % method)
            _write({"jsonrpc": "2.0", "id": mid, "result": result})
        except McpError as exc:
            _write({"jsonrpc": "2.0", "id": mid, "error": {"code": exc.code, "message": exc.message}})
        except Exception as exc:
            _write({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}})


# --------------------------------------------------------------------------
# self test
# --------------------------------------------------------------------------
def selftest():
    print("hivedeck-mcp %s" % VERSION)
    _prefer_local()
    print("api: %s" % _API)
    print("python: %s (%s)" % (platform.python_version(), sys.executable))
    try:
        if not _TOKEN and (PASSWORD or STATIC_TOKEN):
            _login()
        rows = devices(force=True)
        print("\nmachines:")
        print(fmt_machines(rows))
    except Exception as exc:
        print("\nmachines: FAILED - %s" % exc)
        return 1
    return 0


# --------------------------------------------------------------------------
# config installer
# --------------------------------------------------------------------------
def _strip_jsonc(text):
    out = []
    i, n = 0, len(text)
    in_str = False
    esc = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _merge_mcp_config(path, entry, style):
    """style 'mcpServers' (Claude/Cursor) or 'opencode'."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        if path.endswith(".jsonc"):
            text = _strip_jsonc(text)
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            data = {}
    except FileNotFoundError:
        data = {}
    except Exception:
        return "skipped (unreadable JSON): %s" % path
    if style == "opencode":
        mcp = data.setdefault("mcp", {})
        mcp["hivedeck"] = {
            "type": "local",
            "command": [entry["command"]],
            "enabled": True,
            "environment": entry.get("env", {}),
        }
    else:
        servers = data.setdefault("mcpServers", {})
        servers["hivedeck"] = {
            "command": entry["command"],
            "args": [],
            "env": entry.get("env", {}),
        }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return "updated: %s" % path


def install_config():
    here = os.path.abspath(__file__)
    py = sys.executable or ("python" if IS_WIN else "python3")
    if IS_WIN:
        wrapper = os.path.join(STATE_DIR, "hivedeck-mcp.cmd")
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(wrapper, "w", encoding="ascii") as fh:
            fh.write('@echo off\r\n"%s" "%s" %%*\r\n' % (py, here))
        command = wrapper
    else:
        wrapper = os.path.join(STATE_DIR, "hivedeck-mcp")
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(wrapper, "w", encoding="utf-8") as fh:
            fh.write('#!/usr/bin/env bash\nexec "%s" "%s" "$@"\n' % (py, here))
        os.chmod(wrapper, 0o755)
        command = wrapper

    env = {}
    if PRIMARY_API:
        env["HIVEDECK_API"] = PRIMARY_API
    if PASSWORD:
        env["HIVEDECK_PASSWORD"] = PASSWORD
    if USER:
        env["HIVEDECK_USER"] = USER

    entry = {"command": command, "env": env}
    results = []

    def _opencode_cfg(root):
        # opencode reads opencode.json; the .jsonc variant is not picked up for MCP
        return os.path.join(root, "opencode", "opencode.json")

    if IS_WIN:
        appdata = os.environ.get("APPDATA", "")
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
        candidates = [
            (os.path.join(appdata, "Claude", "claude_desktop_config.json"), "mcpServers"),
            (os.path.join(HOME, ".cursor", "mcp.json"), "mcpServers"),
            (_opencode_cfg(xdg), "opencode"),
        ]
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
        candidates = [
            (os.path.join(xdg, "Claude", "claude_desktop_config.json"), "mcpServers"),
            (os.path.join(HOME, ".cursor", "mcp.json"), "mcpServers"),
            (_opencode_cfg(xdg), "opencode"),
        ]
    for path, style in candidates:
        parent = os.path.dirname(path)
        exists = os.path.exists(path)
        if not exists and not os.path.isdir(parent):
            continue
        results.append(_merge_mcp_config(path, entry, style))

    print("hivedeck-mcp wrapper: %s" % command)
    for line in results:
        print("  " + line)
    if not results:
        print("  no MCP client config directories found; add this manually:")
        print(json.dumps({"mcpServers": {"hivedeck": entry}}, indent=2))
    print("\nRestart the MCP client to pick up the server.")
    return 0


def main():
    argv = sys.argv[1:]
    if "--selftest" in argv:
        sys.exit(selftest())
    if "--install-config" in argv:
        sys.exit(install_config())
    if "--version" in argv:
        print(VERSION)
        return
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return
    try:
        if (PASSWORD or STATIC_TOKEN) and not _TOKEN:
            _load_token()
    except Exception:
        pass
    serve()


if __name__ == "__main__":
    main()
