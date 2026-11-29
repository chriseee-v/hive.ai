#!/usr/bin/env python3
"""Idempotently patch the EC2 hub gateway so only hardware paths go to Windows.

- Hardware: /api/machines/*, /api/windows/*, /api/ps5*, /api/lights,
            /api/devices/action, /api/hardware/status, /api/handy/*
- Everything else: local EC2 backend at COMMAND_CENTRE_LOCAL_BACKEND (127.0.0.1:8001)

This replaces the gateway block in /home/ubuntu/hivedeck-hub-src/hub/app.py.
"""
from pathlib import Path

HUB = Path("/home/ubuntu/hivedeck-hub-src/hub/app.py")
BACKUP = HUB.with_suffix(".py.pre-split-backup")

NEW_GATEWAY = '''LOCAL_BACKEND = os.getenv("COMMAND_CENTRE_LOCAL_BACKEND", "http://127.0.0.1:8001").rstrip("/")

# These endpoints touch real hardware (Windows desktop, PS5, lights, audio).
# Everything else is served by the backend running on this EC2 instance.
_HARDWARE_PREFIXES = (
    "/api/machines/",
    "/api/windows/",
    "/api/ps5",
    "/api/lights",
    "/api/devices/action",
    "/api/hardware/status",
    "/api/handy/",
    "/api/network/scan",
)


def _is_hardware(api_path: str) -> bool:
    """True if the API path must be executed on the Windows agent."""
    return any(api_path.startswith(prefix) or api_path == prefix.rstrip("/")
               for prefix in _HARDWARE_PREFIXES)


async def _local_backend_call(method: str, api_path: str, request: Request, body):
    """Forward a non-hardware call to the EC2 backend at LOCAL_BACKEND."""
    import httpx
    url = LOCAL_BACKEND + api_path
    headers = {}
    auth = request.headers.get("authorization")
    if auth:
        headers["Authorization"] = auth
    async with httpx.AsyncClient(timeout=httpx.Timeout(150, connect=10)) as client:
        try:
            resp = await client.request(
                method, url, params=dict(request.query_params),
                json=body if method in {"POST", "PUT", "PATCH"} else None,
                headers=headers,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Local backend unavailable: {exc}")
    content_type = resp.headers.get("content-type", "application/json")
    return Response(content=resp.content, status_code=resp.status_code,
                    media_type=content_type,
                    headers={"Cache-Control": "no-store, max-age=0"})


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def api_gateway(path: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Deck API gateway: hardware to Windows agent, everything else to EC2 backend."""
    api_path = "/api/" + path
    body = None
    if request.method in {"POST", "PUT", "PATCH"} and request.headers.get("content-type", "").startswith("application/json"):
        raw = await request.body()
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                body = raw.decode("utf-8", errors="replace")

    if not _is_hardware(api_path):
        return await _local_backend_call(request.method, api_path, request, body)

    preferred = os.getenv("COMMAND_CENTRE_PRIMARY_DEVICE_ID", "").strip()
    result = await db.execute(select(Device).where(Device.is_enabled == True))
    devices = result.scalars().all()
    online = [d for d in devices if d.id in AGENTS]
    chosen = next((d for d in online if str(d.id) == preferred), None) or (online[0] if online else None)
    if not chosen:
        raise HTTPException(status_code=503, detail="No hive agent is online")
    # LAN device discovery runs on the Windows agent itself (EC2 cannot see the WiFi).
    if api_path == "/api/network/scan":
        return JSONResponse(await _send_command(chosen.id, {"action": "scan"}, timeout=100))
    # Deck labels the primary agent as hive-<id>; on the agent it is "local".
    api_path = api_path.replace(f"/api/machines/hive-{chosen.id}/", "/api/machines/local/", 1)
    if api_path == f"/api/machines/hive-{chosen.id}":
        api_path = "/api/machines/local"
    outcome = await _send_command(
        chosen.id,
        {"action": "api", "payload": {"method": request.method, "path": api_path,
                                       "query": dict(request.query_params), "body": body}},
        timeout=150,
    )
    status = int(outcome.get("status") or 200)
    payload = outcome.get("body")
    if isinstance(payload, (dict, list)):
        return JSONResponse(payload, status_code=status)
    return Response(str(payload), status_code=status)
'''


def main():
    src = HUB.read_text(encoding="utf-8")

    # ensure Response is imported
    if "from fastapi.responses import HTMLResponse, JSONResponse, Response" not in src:
        src = src.replace(
            "from fastapi.responses import HTMLResponse, JSONResponse",
            "from fastapi.responses import HTMLResponse, JSONResponse, Response",
            1,
        )

    start = src.find('@app.api_route("/api/{path:path}"')
    if start < 0:
        raise SystemExit("gateway route not found")
    end = src.find('\n@app.websocket("/ws/agent")', start)
    if end < 0:
        raise SystemExit("gateway end marker not found")

    block = src[start:end]
    if "_local_backend_call" in block and "hive-" in block and "/api/network/scan" in block:
        print("already patched")
        return

    if not BACKUP.exists():
        BACKUP.write_text(src, encoding="utf-8")
        print("backup written:", BACKUP)
    patched = src[:start] + NEW_GATEWAY + "\n" + src[end:]
    HUB.write_text(patched, encoding="utf-8")
    print("patched:", HUB)


if __name__ == "__main__":
    main()
