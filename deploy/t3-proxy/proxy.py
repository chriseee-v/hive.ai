"""T3 proxy for Hivedeck deck — hybrid auth: server-side session + transparent forwarding.

Served on its own Tailscale HTTPS port (3776). Strips anti-iframe headers,
forwards WebSockets, mints pairing tokens, and ensures a server-side T3 session
so the upstream always gets a valid cookie. The browser's own cookie (if present)
takes precedence; Set-Cookie is forwarded so the browser can also authenticate.
"""
from __future__ import annotations

import asyncio
import json
import os
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket
import websockets

UPSTREAM = os.getenv("T3_UPSTREAM", "http://127.0.0.1:3773").rstrip("/")
WS_UPSTREAM = UPSTREAM.replace("http://", "ws://").replace("https://", "wss://")
PUBLIC_ORIGIN = os.getenv("T3_PUBLIC_ORIGIN", "https://hivedeck.perch-kingsnake.ts.net:3776")
client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=False)

STRIP = {
    "content-security-policy", "content-security-policy-report-only",
    "x-frame-options", "content-encoding", "content-length", "transfer-encoding",
    "connection", "keep-alive",
}

_session_cookie: str = ""
_auth_lock = asyncio.Lock()


async def ensure_session() -> str:
    global _session_cookie
    if _session_cookie:
        return _session_cookie
    async with _auth_lock:
        if _session_cookie:
            return _session_cookie
        proc = await asyncio.create_subprocess_exec(
            "t3", "auth", "pairing", "create", "--ttl", "30d",
            "--label", "hivedeck-proxy", "--base-url", PUBLIC_ORIGIN, "--json",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
        data = json.loads(out.decode("utf-8", "ignore"))
        url = data.get("pairUrl") or ""
        if not url:
            return ""
        token = url.split("#token=")[-1].split("&")[0]
        async with httpx.AsyncClient(verify=False, timeout=20) as c:
            r = await c.post(f"{UPSTREAM}/api/auth/browser-session",
                            json={"token": token, "credential": token})
            sc = r.headers.get("set-cookie", "")
            if sc:
                _session_cookie = sc.split(";")[0]
        return _session_cookie


async def pairing_url(request: Request) -> Response:
    try:
        proc = await asyncio.create_subprocess_exec(
            "t3", "auth", "pairing", "create", "--ttl", "30d",
            "--label", "hivedeck-deck", "--base-url", PUBLIC_ORIGIN, "--json",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=20)
        data = json.loads(out.decode("utf-8", "ignore"))
        url = data.get("pairUrl") or ""
        if url:
            await ensure_session()
            return Response(json.dumps({"pairing_url": url}), media_type="application/json",
                           headers={"Access-Control-Allow-Origin": "*"})
        return Response(json.dumps({"error": "no pairUrl"}), status_code=502, media_type="application/json",
                       headers={"Access-Control-Allow-Origin": "*"})
    except Exception as exc:
        return Response(json.dumps({"error": str(exc)}), status_code=502, media_type="application/json",
                       headers={"Access-Control-Allow-Origin": "*"})


async def proxy(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response(status_code=204, headers={"Access-Control-Allow-Origin": "*"})
    path = request.path_params.get("path", "")
    if not path.startswith("/"):
        path = "/" + path
    url = f"{UPSTREAM}{path}"
    if request.url.query:
        url += "?" + request.url.query

    # Prefer browser's cookie, fall back to server-side session
    browser_cookie = ""
    for key, value in request.headers.items():
        if key.lower() == "cookie":
            browser_cookie = value
    cookie = browser_cookie if browser_cookie else await ensure_session()

    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in {"host", "content-length", "accept-encoding", "cookie"}}
    if cookie:
        headers["Cookie"] = cookie

    try:
        upstream = await client.request(
            request.method, url, headers=headers,
            content=await request.body() if request.method in {"POST", "PUT", "PATCH"} else None,
        )
    except Exception as exc:
        return Response(f"T3 upstream unavailable: {exc}", status_code=502)

    response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in STRIP}
    # Forward Set-Cookie to browser
    if "set-cookie" in upstream.headers:
        response_headers["Set-Cookie"] = upstream.headers["set-cookie"]
    response_headers["Access-Control-Allow-Origin"] = "*"
    return Response(upstream.content, status_code=upstream.status_code, headers=response_headers)


async def ws_proxy(ws: WebSocket) -> None:
    path = ws.scope.get("path", "")
    query = ws.scope.get("query_string", b"").decode("utf-8", "ignore")
    cookie = await ensure_session()
    # Prefer browser cookie
    browser_cookie = ""
    for key, value in ws.scope.get("headers", []):
        if key.decode("latin-1").lower() == "cookie":
            browser_cookie = value.decode("latin-1")
    if browser_cookie:
        cookie = browser_cookie

    # Mint wsTicket if not present
    ticket = ""
    if "wsTicket=" not in query and cookie:
        try:
            async with httpx.AsyncClient(verify=False, timeout=20, headers={"Cookie": cookie}) as c:
                r = await c.post(f"{UPSTREAM}/api/auth/websocket-ticket", json={})
                if r.status_code == 200:
                    ticket = r.json().get("ticket", "")
        except Exception:
            pass
    if ticket:
        query += ("&" if query else "") + "wsTicket=" + quote(ticket, safe="")
    upstream_url = f"{WS_UPSTREAM}{path}" + (f"?{query}" if query else "")

    headers = {}
    for key, value in ws.scope.get("headers", []):
        name = key.decode("latin-1").lower()
        if name in {"authorization", "user-agent"}:
            headers[name] = value.decode("latin-1")
    if cookie:
        headers["Cookie"] = cookie

    try:
        async with websockets.connect(upstream_url, max_size=None, additional_headers=headers) as upstream:
            await ws.accept()

            async def from_client():
                while True:
                    msg = await ws.receive_text()
                    await upstream.send(msg)

            async def from_upstream():
                while True:
                    msg = await upstream.recv()
                    await ws.send_text(msg)

            done, pending = await asyncio.wait(
                [asyncio.create_task(from_client()), asyncio.create_task(from_upstream())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except Exception:
        pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass


from urllib.parse import quote
import asyncio
import json
import websockets
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

routes = [
    Route("/__pairing-url", pairing_url, methods=["GET", "OPTIONS"]),
    WebSocketRoute("/ws", ws_proxy),
    Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
]
app = Starlette(routes=routes)
