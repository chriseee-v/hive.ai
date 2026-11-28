"""T3 framing proxy — strips anti-iframe headers so EC2's T3 Code can be embedded.

Served on its own Tailscale HTTPS port (3776). Because it is the root of that
origin, T3's root-relative asset paths (/assets/...) work without rewriting.
"""
from __future__ import annotations

import os
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

UPSTREAM = os.getenv("T3_UPSTREAM", "http://127.0.0.1:3773").rstrip("/")
client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=False)

# Strip framing headers and hop-by-hop encoding headers; the body from httpx
# is already decompressed, so forwarding an encoding header would corrupt it.
STRIP = {
    "content-security-policy", "content-security-policy-report-only",
    "x-frame-options", "content-encoding", "content-length", "transfer-encoding",
    "connection", "keep-alive",
}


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


routes = [Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])]
app = Starlette(routes=routes)
