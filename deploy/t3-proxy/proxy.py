"""T3 proxy for Hivedeck deck — transparent passthrough with header stripping.

Served on its own Tailscale HTTPS port (3776). It forwards everything to T3
Code on localhost:3773, stripping only the anti-iframe headers (CSP, X-Frame-Options)
so T3 can be embedded in the deck. Cookies are forwarded both ways so the
browser establishes its own T3 session (via the pairing token in the URL).
"""
from __future__ import annotations

import os
import asyncio
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket
import websockets

UPSTREAM = os.getenv("T3_UPSTREAM", "http://127.0.0.1:3773").rstrip("/")
WS_UPSTREAM = UPSTREAM.replace("http://", "ws://").replace("https://", "wss://")
client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=False)

STRIP = {
    "content-security-policy", "content-security-policy-report-only",
    "x-frame-options", "content-encoding", "content-length", "transfer-encoding",
    "connection", "keep-alive",
}


async def proxy(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response(status_code=204)
    path = request.path_params.get("path", "")
    if not path.startswith("/"):
        path = "/" + path
    url = f"{UPSTREAM}{path}"
    if request.url.query:
        url += "?" + request.url.query

    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in {"host", "content-length", "accept-encoding"}}

    try:
        upstream = await client.request(
            request.method, url, headers=headers,
            content=await request.body() if request.method in {"POST", "PUT", "PATCH"} else None,
        )
    except Exception as exc:
        return Response(f"T3 upstream unavailable: {exc}", status_code=502)

    response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in STRIP}
    return Response(upstream.content, status_code=upstream.status_code, headers=response_headers)


async def ws_proxy(ws: WebSocket) -> None:
    path = ws.scope.get("path", "")
    query = ws.scope.get("query_string", b"").decode("utf-8", "ignore")
    upstream_url = f"{WS_UPSTREAM}{path}" + (f"?{query}" if query else "")

    headers = {}
    for key, value in ws.scope.get("headers", []):
        name = key.decode("latin-1").lower()
        if name in {"cookie", "authorization", "user-agent", "origin"}:
            headers[name] = value.decode("latin-1")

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


# Pairing URL endpoint — mints a fresh token and returns the pairing URL
async def pairing_url(request: Request) -> Response:
    try:
        proc = await asyncio.create_subprocess_exec(
            "t3", "auth", "pairing", "create", "--ttl", "30d",
            "--label", "hivedeck-deck",
            "--base-url", "https://hivedeck.perch-kingsnake.ts.net:3776",
            "--json",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=20)
        data = json.loads(out.decode("utf-8", "ignore"))
        url = data.get("pairUrl") or ""
        if url:
            return Response(json.dumps({"pairing_url": url}), media_type="application/json",
                           headers={"Access-Control-Allow-Origin": "*"})
        return Response(json.dumps({"error": "no pairUrl"}), status_code=502, media_type="application/json",
                       headers={"Access-Control-Allow-Origin": "*"})
    except Exception as exc:
        return Response(json.dumps({"error": str(exc)}), status_code=502, media_type="application/json",
                       headers={"Access-Control-Allow-Origin": "*"})


import json

routes = [
    Route("/__pairing-url", pairing_url, methods=["GET", "OPTIONS"]),
    WebSocketRoute("/ws", ws_proxy),
    Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
]
app = Starlette(routes=routes)
