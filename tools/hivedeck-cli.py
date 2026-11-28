#!/usr/bin/env python3
"""Hivedeck CLI — control the Hivedeck deck from T3 Code / shell.

Usage:
  hivedeck status                          # overall system status
  hivedeck music state                     # what's playing
  hivedeck music search <query>            # search for songs
  hivedeck music play <url-or-query>        # add & play a song
  hivedeck music pause|next|prev|stop       # transport controls
  hivedeck music volume <0-100>            # set master volume
  hivedeck music devices                   # list audio outputs
  hivedeck music device <id>               # select audio output
  hivedeck lights on|off                   # control lights
  hivedeck ps5 status                      # PS5 status
  hivedeck ps5 home                        # go to PS5 home
  hivedeck tasks list                      # list tasks
  hivedeck services                        # list all Hivedeck services & endpoints

Environment:
  HIVEDECK_API  API base URL (default: http://127.0.0.1:8787/api)
"""
from __future__ import annotations
import json, sys, urllib.request, urllib.error, os

API = os.environ.get("HIVEDECK_API", "http://127.0.0.1:8787/api").rstrip("/")


def call(method, path, body=None):
    url = f"{API}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except: return e.code, {"error": e.reason}
    except Exception as e:
        return 0, {"error": str(e)}


def pp(obj):
    print(json.dumps(obj, indent=2, default=str))


def cmd_status():
    code, data = call("GET", "/machines")
    print("=== Hivedeck Status ===")
    for m in (data.get("machines") or []):
        print(f"  {m.get('id','?'):12s}  {m.get('name','?'):20s}  {'online' if m.get('online') else 'offline'}")
    code, data = call("GET", "/music")
    print(f"\nMusic: {data.get('status','?')}  available={data.get('available')}")
    if data.get("current"):
        print(f"  Now playing: {data['current'].get('title','?')}")
    code, data = call("GET", "/ps5")
    print(f"\nPS5: {data.get('state','?')}  reachable={data.get('reachable')}  paired={data.get('account_paired')}")


def cmd_music(args):
    if not args or args[0] == "state":
        code, data = call("GET", "/music")
        if not data.get("available"):
            print("Music server unavailable")
            return
        print(f"Status: {data.get('status')}")
        if data.get("current"):
            c = data["current"]
            print(f"Playing: {c.get('title','?')} ({c.get('duration',0)}s, pos={c.get('pos',0):.0f}s)")
        print(f"Queue: {len(data.get('queue',[]))} tracks")
        print(f"Master volume: {data.get('master',0)}%")
        if data.get("error"):
            print(f"Error: {data['error']}")
        return
    sub = args[0]
    if sub == "search":
        q = " ".join(args[1:])
        code, data = call("GET", f"/music/search?q={urllib.parse.quote(q)}" if False else f"/music/search?q={q.replace(' ', '+')}")
        if code != 200:
            print(f"Search failed: {data}"); return
        results = data.get("results", data.get("items", []))
        for r in (results or [])[:10]:
            print(f"  {r.get('title','?')}  —  {r.get('url','')}")
        return
    if sub == "play":
        url = " ".join(args[1:])
        # If not a URL, search first
        if not url.startswith("http"):
            code, data = call("GET", f"/music/search?q={url.replace(' ', '+')}")
            results = data.get("results", data.get("items", [])) if code == 200 else []
            if not results:
                print(f"No results for: {url}"); return
            url = results[0].get("url", "")
            print(f"Found: {results[0].get('title','?')}")
        code, data = call("POST", "/music", {"op": "add", "url": url})
        print(f"Added: {data.get('title', url)}" if code == 200 else f"Failed: {data}")
        code, data = call("POST", "/music", {"op": "play"})
        return
    if sub == "pause":
        code, data = call("POST", "/music", {"op": "pause"})
        print("Paused" if code == 200 else f"Failed: {data}")
        return
    if sub == "next":
        code, data = call("POST", "/music", {"op": "next"})
        print("Next track" if code == 200 else f"Failed: {data}")
        return
    if sub == "prev":
        code, data = call("POST", "/music", {"op": "prev"})
        print("Previous track" if code == 200 else f"Failed: {data}")
        return
    if sub == "stop":
        code, data = call("POST", "/music", {"op": "stop"})
        print("Stopped" if code == 200 else f"Failed: {data}")
        return
    if sub == "volume":
        vol = int(args[1])
        code, data = call("POST", "/music", {"op": "master", "value": vol})
        print(f"Volume set to {vol}%" if code == 200 else f"Failed: {data}")
        return
    if sub == "devices":
        code, data = call("GET", "/music/devices")
        for d in (data.get("devices", []) if isinstance(data, dict) else []):
            print(f"  {d.get('id','?'):40s}  {d.get('name','?')}")
        return
    if sub == "device":
        code, data = call("POST", "/music/device", {"device": args[1]})
        print(f"Device set: {args[1]}" if code == 200 else f"Failed: {data}")
        return
    print(f"Unknown music command: {sub}")
    print("Usage: hivedeck music [state|search|play|pause|next|prev|stop|volume|devices|device]")


def cmd_lights(args):
    if not args or args[0] == "state":
        code, data = call("GET", "/lights")
        pp(data); return
    action = args[0]
    if action in ("on", "off"):
        code, data = call("POST", "/lights", {"on": action == "on"})
        print(f"Lights {'on' if action == 'on' else 'off'}" if code == 200 else f"Failed: {data}")
        return
    print("Usage: hivedeck lights [state|on|off]")


def cmd_ps5(args):
    if not args or args[0] == "status":
        code, data = call("GET", "/ps5")
        pp(data); return
    sub = args[0]
    ops = {"home": "go_home", "refresh": "refresh", "close": "close_game"}
    if sub in ops:
        code, data = call("POST", "/ps5/action", {"op": ops[sub]})
        print(f"PS5 {sub}: {data.get('result', data)}" if code == 200 else f"Failed: {data}")
        return
    print("Usage: hivedeck ps5 [status|home|refresh|close]")


def cmd_tasks(args):
    code, data = call("GET", "/tasks")
    tasks = data if isinstance(data, list) else data.get("tasks", [])
    for t in tasks[:20]:
        print(f"  {t.get('id','?')[:8]}  {t.get('status','?'):12s}  {(t.get('prompt','') or '')[:60]}")
    if not tasks:
        print("No tasks")


def cmd_services():
    code, data = call("GET", "/system/services")
    for s in data.get("services", []):
        print(f"\n=== {s['name']} ({s['tab']}) ===")
        print(f"  {s['answers']}")
        for k, v in s.get("endpoints", {}).items():
            print(f"    {k}: {v}")
    print(f"\nHint: {data.get('hint','')}")


def cmd_help():
    print(__doc__)


def main():
    if len(sys.argv) < 2:
        cmd_help(); return
    cmd = sys.argv[1]
    args = sys.argv[2:]
    if cmd == "status":
        cmd_status()
    elif cmd == "music":
        cmd_music(args)
    elif cmd == "lights":
        cmd_lights(args)
    elif cmd == "ps5":
        cmd_ps5(args)
    elif cmd == "tasks":
        cmd_tasks(args)
    elif cmd == "services":
        cmd_services()
    elif cmd in ("help", "--help", "-h"):
        cmd_help()
    else:
        print(f"Unknown command: {cmd}")
        cmd_help()


if __name__ == "__main__":
    import urllib.parse
    main()
