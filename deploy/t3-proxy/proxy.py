"""T3 proxy for Hivedeck deck — fully EC2-local.

- Strips T3's anti-iframe headers so it can be embedded on port 3776.
- Adds CORS so the deck (port 443) can fetch the pairing URL.
- Proxies WebSockets so T3's real-time orchestration works.
- Mints fresh one-time pairing tokens via /__pairing-url.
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
from starlette.websockets import WebSocket, WebSocketDisconnect

UPSTREAM = os.getenv("T3_UPSTREAM", "http://127.0.0.1:3773").rstrip("/")
WS_UPSTREAM = UPSTREAM.replace("http://", "ws://").replace("https://", "wss://")
PUBLIC_ORIGIN = os.getenv("T3_PUBLIC_ORIGIN", "https://hivedeck.perch-kingsnake.ts.net:3776")
client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=False)

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "*",
    "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
}
STRIP = {
    "content-security-policy", "content-security-policy-report-only",
    "x-frame-options", "content-encoding", "content-length", "transfer-encoding",
    "connection", "keep-alive",
}


def with_cors(headers: dict) -> dict:
    headers.update(CORS)
    return headers


async def pairing_url(request: Request) -> Response:
    try:
        proc = await asyncio.create_subprocess_exec(
            "t3", "auth", "pairing", "create",
            "--ttl", "30d", "--label", "hivedeck-deck",
            "--base-url", PUBLIC_ORIGIN, "--json",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=20)
        data = json.loads(out.decode("utf-8", "ignore"))
        url = data.get("pairUrl") or ""
        if url:
            return JSONResponse({"pairing_url": url}, headers=CORS)
        return JSONResponse({"error": "no pairUrl", "detail": err.decode("utf-8", "ignore")[-300:]}, status_code=502, headers=CORS)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502, headers=CORS)


async def proxy(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=CORS)
    path = request.path_params.get("path", "")
    if not path.startswith("/"):
        path = "/" + path
    url = f"{UPSTREAM}{path}"
    if request.url.query:
        url += "?" + request.url.query

    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in {"host", "content-length", "accept-encoding",
                                    "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest"}}
    try:
        upstream = await client.request(
            request.method, url, headers=headers,
            content=await request.body() if request.method in {"POST", "PUT", "PATCH"} else None,
        )
    except Exception as exc:
        return Response(f"T3 upstream unavailable: {exc}", status_code=502, headers=CORS)

    response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in STRIP}
    return Response(upstream.content, status_code=upstream.status_code, headers=with_cors(response_headers))


async def ws_proxy(ws: WebSocket) -> None:
    await ws.accept()
    path = ws.scope.get("path", "")
    query = ws.scope.get("query_string", b"").decode("utf-8", "ignore")
    upstream_url = f"{WS_UPSTREAM}{path}" + (f"?{query}" if query else "")
    try:
        async with websockets.connect(upstream_url, max_size=None) as upstream:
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


import websockets

routes = [
    Route("/__pairing-url", pairing_url, methods=["GET"]),
    WebSocketRoute("/ws", ws_proxy),
    Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
]
app = Starlette(routes=routes)
