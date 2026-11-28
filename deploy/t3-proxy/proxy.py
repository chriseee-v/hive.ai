"""T3 framing proxy — strips anti-iframe headers so T3 Code can be embedded in the deck.

Runs on EC2. Fetches the real T3 UI from the Windows agent (over Tailscale) and
forwards it without Content-Security-Policy / X-Frame-Options, which otherwise
block the Chat tab iframe. Rewrites absolute URLs to stay on the proxy origin.
"""
from __future__ import annotations

import os
import re
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

UPSTREAM = os.getenv("T3_UPSTREAM", "https://chris.perch-kingsnake.ts.net:3774").rstrip("/")
client = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10), follow_redirects=False, verify=False)

STRIP = {"content-security-policy", "content-security-policy-report-only", "x-frame-options"}


async def proxy(request: Request) -> Response:
    path = request.path_params.get("path", "")
    if not path.startswith("/"):
        path = "/" + path
    url = f"{UPSTREAM}{path}"
    if request.url.query:
        url += "?" + request.url.query

    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in {"host", "content-length", "accept-encoding", "sec-fetch-site",
                                    "sec-fetch-mode", "sec-fetch-dest", "origin", "referer"}}

    try:
        upstream = await client.request(request.method, url, headers=headers,
                                        content=request.body() if request.method in {"POST", "PUT", "PATCH"} else None)
    except Exception as exc:
        return Response(f"T3 upstream unavailable: {exc}", status_code=502)

    response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in STRIP}

    content = upstream.content
    ctype = upstream.headers.get("content-type", "")
    if "text/html" in ctype and content:
        text = content.decode("utf-8", errors="ignore")
        # Remove meta CSP too, if any
        text = re.sub(r'<meta\s+http-equiv=["\']Content-Security-Policy["\'][^>]*>', "", text, flags=re.I)
        # Rewrite absolute upstream URLs to the proxy origin (same host)
        text = text.replace(UPSTREAM, "")
        content = text.encode("utf-8")
        response_headers["content-type"] = "text/html; charset=utf-8"

    return Response(content, status_code=upstream.status_code, headers=response_headers)


routes = [Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])]
app = Starlette(routes=routes)
