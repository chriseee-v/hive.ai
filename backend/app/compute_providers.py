"""External compute providers: Kaggle, Colab (ephemeral connector), Fly.io/Railway templates.

This is a lightweight integration layer. Secrets are stored locally in .run/compute-providers.json
with best-effort file permissions. No secrets are logged.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

import httpx

_lock = threading.Lock()
_COLAB_SESSIONS: dict[str, dict[str, Any]] = {}
_COLAB_JOBS: dict[str, dict[str, Any]] = {}


def _path() -> Path:
    p = Path(os.getenv("COMMAND_CENTRE_COMPUTE_FILE", "").strip() or (Path(__file__).resolve().parents[2] / ".run" / "compute-providers.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save(data: dict[str, Any]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(p)
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def _mask(value: str) -> str:
    v = str(value or "")
    if len(v) <= 8:
        return "*" * len(v)
    return v[:4] + "*" * (len(v) - 8) + v[-4:]


def status() -> dict[str, Any]:
    with _lock:
        data = _load()
    kaggle = data.get("kaggle") or {}
    fly = data.get("fly") or {}
    railway = data.get("railway") or {}
    now = int(time.time())
    colab = [s for s in _COLAB_SESSIONS.values() if int(s.get("expires_at", 0)) > now]
    return {
        "kaggle": {
            "configured": bool(kaggle.get("username") and kaggle.get("key")),
            "username": kaggle.get("username", ""),
            "key_masked": _mask(kaggle.get("key", "")) if kaggle.get("key") else "",
        },
        "colab": {
            "active_sessions": len(colab),
            "sessions": [{"id": s["id"], "label": s.get("label", ""), "last_seen": s.get("last_seen"), "expires_at": s.get("expires_at")} for s in colab],
        },
        "fly": {"configured": bool(fly.get("token")), "token_masked": _mask(fly.get("token", "")) if fly.get("token") else ""},
        "railway": {"configured": bool(railway.get("token")), "token_masked": _mask(railway.get("token", "")) if railway.get("token") else ""},
    }


def save_provider(provider: str, payload: dict[str, Any]) -> dict[str, Any]:
    provider = provider.strip().lower()
    if provider not in {"kaggle", "fly", "railway"}:
        raise ValueError("Unknown provider")
    with _lock:
        data = _load()
        cur = data.get(provider) or {}
        if provider == "kaggle":
            if "username" in payload:
                cur["username"] = str(payload.get("username") or "").strip()
            if "key" in payload:
                cur["key"] = str(payload.get("key") or "").strip()
        else:
            if "token" in payload:
                cur["token"] = str(payload.get("token") or "").strip()
        data[provider] = cur
        _save(data)
    return status()


async def kaggle_request(method: str, path: str, *, json_body: Any = None, params: dict[str, Any] | None = None) -> Any:
    with _lock:
        cfg = (_load().get("kaggle") or {})
    username = str(cfg.get("username") or "").strip()
    key = str(cfg.get("key") or "").strip()
    if not username or not key:
        raise ValueError("Kaggle credentials not configured")
    url = f"https://www.kaggle.com/api/v1/{path.lstrip('/')}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0), auth=(username, key)) as client:
        r = await client.request(method, url, json=json_body, params=params)
    if r.status_code >= 400:
        detail = r.text[:500]
        raise ValueError(f"Kaggle API {r.status_code}: {detail}")
    if "application/json" in r.headers.get("content-type", ""):
        return r.json()
    return {"text": r.text[:2000]}


async def kaggle_test() -> dict[str, Any]:
    # /kernels/list is a simple authenticated endpoint
    data = await kaggle_request("GET", "kernels/list", params={"pageSize": 1})
    return {"ok": True, "sample_count": len(data) if isinstance(data, list) else 0}


async def kaggle_kernels(page_size: int = 20) -> dict[str, Any]:
    data = await kaggle_request("GET", "kernels/list", params={"pageSize": max(1, min(page_size, 100))})
    return {"kernels": data if isinstance(data, list) else []}


async def kaggle_kernel_status(user: str, slug: str) -> dict[str, Any]:
    data = await kaggle_request("GET", f"kernels/status/{user}/{slug}")
    return {"status": data}


def create_colab_session(label: str = "Colab") -> dict[str, Any]:
    sid = secrets.token_urlsafe(18)
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    sess = {"id": sid, "token": token, "label": label[:80] or "Colab", "created_at": now, "last_seen": now, "expires_at": now + 6 * 3600}
    _COLAB_SESSIONS[sid] = sess
    return {
        "session": {"id": sid, "label": sess["label"], "expires_at": sess["expires_at"]},
        "token": token,
        "snippet": colab_snippet(sid, token),
    }


def colab_snippet(session_id: str, token: str, base_url: str = "https://hivedeck.perch-kingsnake.ts.net") -> str:
    return f'''# Hivedeck Colab connector (ephemeral while this cell runs)
import time, requests
BASE = {base_url!r}
SID = {session_id!r}
TOKEN = {token!r}
HEADERS = {{"Authorization": f"Bearer {{TOKEN}}", "Content-Type": "application/json"}}

def heartbeat():
    requests.post(f"{{BASE}}/api/compute/colab/{{SID}}/heartbeat", headers=HEADERS, timeout=15)

def poll():
    r = requests.get(f"{{BASE}}/api/compute/colab/{{SID}}/poll", headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json().get("jobs", [])

def submit(job_id, ok=True, output=""):
    requests.post(f"{{BASE}}/api/compute/colab/{{SID}}/result", headers=HEADERS,
                  json={{"job_id": job_id, "ok": ok, "output": output}}, timeout=20)

print("Colab connector connected to Hivedeck", SID)
while True:
    heartbeat()
    for job in poll():
        jid = job.get("id")
        cmd = job.get("command", "")
        try:
            # WARNING: executes shell commands sent from your Hivedeck deck.
            import subprocess
            out = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.STDOUT, timeout=300)
            submit(jid, True, out[-8000:])
        except Exception as e:
            submit(jid, False, str(e)[-8000:])
    time.sleep(5)
'''


def _colab_auth(session_id: str, token: str) -> dict[str, Any]:
    sess = _COLAB_SESSIONS.get(session_id)
    if not sess or int(sess.get("expires_at", 0)) < int(time.time()):
        raise ValueError("Invalid or expired Colab session")
    if not secrets.compare_digest(str(sess.get("token", "")), str(token or "")):
        raise ValueError("Invalid Colab session token")
    sess["last_seen"] = int(time.time())
    return sess


def colab_heartbeat(session_id: str, token: str) -> dict[str, Any]:
    sess = _colab_auth(session_id, token)
    return {"ok": True, "session_id": session_id, "last_seen": sess["last_seen"]}


def colab_enqueue(session_id: str, command: str) -> dict[str, Any]:
    sess = _COLAB_SESSIONS.get(session_id)
    if not sess:
        raise ValueError("Unknown Colab session")
    job_id = secrets.token_hex(8)
    job = {"id": job_id, "session_id": session_id, "command": command, "status": "queued", "created_at": int(time.time())}
    _COLAB_JOBS[job_id] = job
    sess.setdefault("queue", []).append(job_id)
    return job


def colab_poll(session_id: str, token: str) -> dict[str, Any]:
    sess = _colab_auth(session_id, token)
    ids = sess.get("queue") or []
    jobs = []
    remaining = []
    for jid in ids:
        job = _COLAB_JOBS.get(jid)
        if job and job.get("status") == "queued":
            job["status"] = "running"
            jobs.append({"id": job["id"], "command": job["command"]})
        elif job:
            remaining.append(jid)
    sess["queue"] = remaining
    return {"jobs": jobs}


def colab_result(session_id: str, token: str, job_id: str, ok: bool, output: str) -> dict[str, Any]:
    _colab_auth(session_id, token)
    job = _COLAB_JOBS.get(job_id)
    if not job or job.get("session_id") != session_id:
        raise ValueError("Unknown job")
    job["status"] = "done" if ok else "error"
    job["ok"] = bool(ok)
    job["output"] = str(output or "")[-8000:]
    job["finished_at"] = int(time.time())
    return {"ok": True, "job": job}


def colab_jobs(session_id: str) -> dict[str, Any]:
    sess = _COLAB_SESSIONS.get(session_id)
    if not sess:
        raise ValueError("Unknown Colab session")
    jobs = [j for j in _COLAB_JOBS.values() if j.get("session_id") == session_id]
    jobs.sort(key=lambda j: -int(j.get("created_at", 0)))
    return {"jobs": jobs[:50]}


def worker_template(provider: str, base_url: str = "https://hivedeck.perch-kingsnake.ts.net") -> dict[str, Any]:
    provider = provider.lower().strip()
    if provider == "fly":
        return {
            "provider": "fly",
            "summary": "Deploy a small worker VM/container that runs the Hivedeck agent and pairs back to the hub.",
            "files": {
                "Dockerfile": """FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY agent.py /app/agent.py
RUN pip install --no-cache-dir httpx websockets psutil
ENV HUB_URL=https://hivedeck.perch-kingsnake.ts.net:8787
CMD ["python", "/app/agent.py"]
""",
                "fly.toml": """app = "hivedeck-worker"
primary_region = "arn"

[build]
  dockerfile = "Dockerfile"

[env]
  HUB_URL = "https://hivedeck.perch-kingsnake.ts.net:8787"

[[vm]]
  size = "shared-cpu-1x"
  memory = "256mb"
""",
            },
            "steps": [
                "fly auth login",
                "Copy hub/agent/agent.py into the deploy folder as agent.py",
                "Set HUB_PAIRING_CODE or preconfigured device token in env/secrets",
                "fly launch --no-deploy && fly secrets set HUB_URL=... HUB_DEVICE_TOKEN=...",
                "fly deploy",
            ],
            "note": "For a true Hivedeck node, the worker must run hub/agent/agent.py and pair using a hub device token.",
        }
    if provider == "railway":
        return {
            "provider": "railway",
            "summary": "Deploy a Railway service running the Hivedeck agent as a worker.",
            "steps": [
                "railway login && railway init",
                "Deploy a service from a repo/image containing hub/agent/agent.py",
                "Set variables HUB_URL, HUB_DEVICE_TOKEN (or PAIRING_CODE flow)",
                "railway up",
            ],
            "note": "Railway free/sleep policies may pause the worker; keep EC2 as primary.",
        }
    raise ValueError("Unknown provider")
