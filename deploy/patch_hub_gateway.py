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
    for key in ("x-hivedeck-user-email", "x-hivedeck-user-role"):
        value = request.headers.get(key)
        if value:
            headers[key] = value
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


OWNER_EMAIL = os.getenv("HIVEDECK_OWNER_EMAIL", os.getenv("PUBLIC_DECK_OWNER_EMAIL", "thechris241103@gmail.com")).strip().lower()
_OWNER_ONLY_PREFIXES = (
    "/api/ps5", "/api/lights", "/api/music",
    "/api/t3/pairing", "/api/t3/local-pairing", "/api/t3/telemetry",
    "/api/repos", "/api/logs", "/api/audit",
)
# Anonymous bootstrap only. Everything else under /api requires identity
# (default deny) -- see security_best_practices_report.md F-01/F-02.
_PUBLIC_API_PATHS = ("/api/account/login", "/api/account/signup", "/api/mail/callback")

def _owner_allowed(request: Request, api_path: str) -> bool:
    email = (request.headers.get("x-hivedeck-user-email") or "").strip().lower()
    role = (request.headers.get("x-hivedeck-user-role") or "").strip().lower()
    is_owner = role == "owner" or (email and email == OWNER_EMAIL)
    is_local = (request.client.host if request.client else "") in {"127.0.0.1", "::1", "localhost"}
    if api_path in _PUBLIC_API_PATHS or (api_path.startswith("/api/invite/") and api_path != "/api/invite/create"):
        return True
    if any(api_path.startswith(p) or api_path == p.rstrip("/") for p in _OWNER_ONLY_PREFIXES):
        return bool(is_owner or is_local)
    return bool(email or role or is_local)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def api_gateway(path: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Deck API gateway: hardware to Windows agent, everything else to EC2 backend."""
    api_path = "/api/" + path
    if not _owner_allowed(request, api_path):
        raise HTTPException(status_code=403, detail="Owner access required for this device/control feature.")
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

    requester_email = (request.headers.get("x-hivedeck-user-email") or "").strip().lower()
    requester_role = (request.headers.get("x-hivedeck-user-role") or "").strip().lower()
    is_owner = requester_role == "owner" or (requester_email and requester_email == OWNER_EMAIL)
    result = await db.execute(select(Device).where(Device.is_enabled == True))
    devices = result.scalars().all()
    if not is_owner:
        devices = [d for d in devices if str(getattr(d, "owner_email", "") or "").strip().lower() == requester_email]
    online = [d for d in devices if d.id in AGENTS]
    preferred = os.getenv("COMMAND_CENTRE_PRIMARY_DEVICE_ID", "").strip()
    chosen = next((d for d in online if str(d.id) == preferred), None) or (online[0] if online else None)
    if not chosen:
        raise HTTPException(status_code=503, detail="No hive agent is online for your account")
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
    if "_local_backend_call" in block and "hive-" in block and "/api/network/scan" in block and "_PUBLIC_API_PATHS" in block:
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
