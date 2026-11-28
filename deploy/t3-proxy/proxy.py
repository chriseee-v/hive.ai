"""T3 framing proxy — strips anti-iframe headers so EC2's T3 Code can be embedded.

Served on its own Tailscale HTTPS port (3776). Because it is the root of that
origin, T3's root-relative asset paths (/assets/...) work without rewriting.

Also exposes GET /__pairing-url which mints a fresh long-lived T3 pairing URL
for the deck iframe, so the Chat tab auto-authenticates instead of showing the
token prompt.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.routing import Route

UPSTREAM = os.getenv("T3_UPSTREAM", "http://127.0.0.1:3773").rstrip("/")
T3_BASE_DIR = os.getenv("T3_BASE_DIR", "/home/ubuntu/.t3-data")
PUBLIC_ORIGIN = os.getenv("T3_PUBLIC_ORIGIN", "https://hivedeck.perch-kingsnake.ts.net:3776")
client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=False)

STRIP = {
    "content-security-policy", "content-security-policy-report-only",
    "x-frame-options", "content-encoding", "content-length", "transfer-encoding",
    "connection", "keep-alive",
}

_pair_cache = {"t": 0.0, "url": ""}


async def pairing_url(request: Request) -> Response:
    now = time.monotonic()
    if _pair_cache["url"] and now - _pair_cache["t"] < 300:
        return JSONResponse({"pairing_url": _pair_cache["url"]})
    try:
        proc = await asyncio.create_subprocess_exec(
            "t3", "auth", "pairing", "create",
            "--base-dir", T3_BASE_DIR,
            "--ttl", "30d",
            "--label", "hivedeck-deck",
            "--base-url", PUBLIC_ORIGIN,
            "--json",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=20)
        data = json.loads(out.decode("utf-8", "ignore"))
        url = data.get("pairUrl") or ""
        if url:
            _pair_cache.update(t=now, url=url)
            return JSONResponse({"pairing_url": url})
        return JSONResponse({"error": "no pairUrl in t3 output", "detail": err.decode("utf-8", "ignore")[-500:]}, status_code=502)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def proxy(request: Request) -> Response:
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
        return Response(f"T3 upstream unavailable: {exc}", status_code=502)

    response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in STRIP}
    return Response(upstream.content, status_code=upstream.status_code, headers=response_headers)


routes = [
    Route("/__pairing-url", pairing_url, methods=["GET"]),
    Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
]
app = Starlette(routes=routes)
