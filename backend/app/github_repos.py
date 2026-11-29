"""GitHub repository analyzer.

A repo URL is cloned onto EC2, registered as a T3 Code project, and the
embedded T3 agent reads the full source tree and returns a structured brief.
The deck stays on the same screen and polls the job — no T3 chat redirect.

Storage (under the backend admin data dir):
  repos/            shallow clones, one folder per repo
  repos/schema.json output schema for the agent
  repos/jobs.json   analysis history/status
  github-token      optional GitHub PAT (private repos), mode 0600
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from . import store

REPO_RE = re.compile(r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name", "purpose", "stack", "structure", "key_files", "how_to_run", "notes"],
    "properties": {
        "name": {"type": "string"},
        "purpose": {"type": "string"},
        "stack": {"type": "array", "items": {"type": "string"}},
        "structure": {"type": "string"},
        "key_files": {"type": "array", "items": {"type": "string"}},
        "how_to_run": {"type": "string"},
        "notes": {"type": "string"},
    },
}
PROMPT = (
    "Analyze this repository by reading the actual source files (full source read). "
    "Explain what the project is, its purpose, the technology stack, directory structure, "
    "the most important files, and how to install/run/test it. Be concrete and cite real file paths. "
    "Return ONLY the structured JSON object matching the schema."
)
T3_BIN = os.getenv("COMMAND_CENTRE_T3_BIN", "").strip()
MODEL = os.getenv("COMMAND_CENTRE_REPO_MODEL", "opencode/hy4-flash-free").strip()
PROVIDER = os.getenv("COMMAND_CENTRE_REPO_PROVIDER", "opencode").strip()
TIMEOUT = int(os.getenv("COMMAND_CENTRE_REPO_TIMEOUT", "300"))


def _root() -> Path:
    folder = store.data_dir() / "repos"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _token_path() -> Path:
    return store.data_dir() / "github-token"


def _jobs_path() -> Path:
    return _root() / "jobs.json"


def _schema_path() -> Path:
    path = _root() / "schema.json"
    path.write_text(json.dumps(SCHEMA), encoding="utf-8")
    return path


def get_token() -> str:
    try:
        return _token_path().read_text(encoding="utf-8").strip()
    except OSError:
        return os.getenv("GITHUB_TOKEN", "").strip()


def set_token(token: str) -> None:
    path = _token_path()
    path.write_text(token.strip(), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def token_status() -> dict[str, Any]:
    token = get_token()
    return {"configured": bool(token), "source": "env" if not _token_path().exists() and os.getenv("GITHUB_TOKEN") else ("file" if token else "none")}


def _t3() -> str:
    path = T3_BIN or shutil.which("t3") or "/home/ubuntu/.local/bin/t3"
    return path


def parse_repo(url: str) -> tuple[str, str]:
    match = REPO_RE.match((url or "").strip())
    if not match:
        raise ValueError("Use an https://github.com/<owner>/<repo> URL")
    return match.group(1), match.group(2)


def _jobs() -> dict[str, Any]:
    try:
        data = json.loads(_jobs_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_jobs(jobs: dict[str, Any]) -> None:
    path = _jobs_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def job(job_id: str) -> dict[str, Any] | None:
    return _jobs().get(job_id)


def jobs(limit: int = 30) -> list[dict[str, Any]]:
    rows = list(_jobs().values())
    rows.sort(key=lambda r: r.get("created", 0), reverse=True)
    return rows[:limit]


def _github_meta(owner: str, repo: str) -> dict[str, Any]:
    token = get_token()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{repo}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "hivedeck-repos"},
    )
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
        return {
            "description": data.get("description"),
            "language": data.get("language"),
            "stars": data.get("stargazers_count"),
            "forks": data.get("forks_count"),
            "updated_at": data.get("pushed_at") or data.get("updated_at"),
            "license": (data.get("license") or {}).get("spdx_id"),
            "default_branch": data.get("default_branch"),
            "private": bool(data.get("private")),
        }
    except (urllib.error.URLError, ValueError, KeyError):
        return {}


def _clone(url: str, owner: str, repo: str) -> Path:
    root = _root()
    target = root / f"{owner}-{repo}-{uuid.uuid4().hex[:6]}"
    clone_url = url
    token = get_token()
    env = dict(os.environ)
    if token:
        # Use an extra header so the token is not embedded in the URL or logs.
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Bearer {token}"
    result = subprocess.run(
        ["git", "clone", "--quiet", "--depth", "1", clone_url, str(target)],
        capture_output=True, text=True, timeout=180, env=env,
    )
    if result.returncode != 0 or not (target / ".git").exists():
        raise RuntimeError((result.stderr or "git clone failed").strip()[:500])
    return target


def _register_project(path: Path) -> None:
    subprocess.run(
        [_t3(), "project", "add", str(path), "--title", path.name],
        capture_output=True, text=True, timeout=30,
    )


def _analyze(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        [
            _t3(), "thread", "start", str(path), PROMPT,
            "--wait", "--json",
            "--output-schema", str(_schema_path()),
            "--provider", PROVIDER, "--model", MODEL,
        ],
        capture_output=True, text=True, timeout=TIMEOUT,
    )
    text = (result.stdout or "").strip()
    if result.returncode != 0:
        raise RuntimeError((result.stderr or text or "T3 analysis failed").strip()[:800])
    start = text.find("{")
    if start < 0:
        raise RuntimeError("T3 returned no JSON output")
    # find the last balanced JSON object
    depth = 0
    in_str = False
    esc = False
    end = -1
    for i, ch in enumerate(text[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        raise RuntimeError("T3 returned incomplete JSON")
    raw = json.loads(text[start:end])
    if isinstance(raw, dict) and isinstance(raw.get("output"), dict):
        raw = raw["output"]
    if not isinstance(raw, dict):
        raise RuntimeError("T3 output was not an object")
    return {key: raw.get(key, "" if key != "stack" and key != "key_files" else []) for key in SCHEMA["required"]}


def create(url: str) -> dict[str, Any]:
    owner, repo = parse_repo(url)
    job_id = uuid.uuid4().hex
    record = {
        "id": job_id,
        "url": f"https://github.com/{owner}/{repo}",
        "owner": owner,
        "repo": repo,
        "status": "queued",
        "created": time.time(),
        "result": None,
        "error": None,
        "thread_id": None,
    }
    jobs = _jobs()
    jobs[job_id] = record
    _save_jobs(jobs)
    return record


async def run(job_id: str) -> None:
    jobs = _jobs()
    record = jobs.get(job_id)
    if not record:
        return
    record["status"] = "running"
    _save_jobs(jobs)
    try:
        path = await asyncio.to_thread(_clone, record["url"], record["owner"], record["repo"])
        await asyncio.to_thread(_register_project, path)
        meta = await asyncio.to_thread(_github_meta, record["owner"], record["repo"])
        analysis = await asyncio.to_thread(_analyze, path)
        analysis["repo_url"] = record["url"]
        analysis["cloned_at"] = time.time()
        analysis["source_path"] = str(path)
        jobs = _jobs()
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["result"] = {**meta, **analysis}
        jobs[job_id]["finished"] = time.time()
        _save_jobs(jobs)
    except Exception as exc:
        jobs = _jobs()
        jobs[job_id]["status"] = "failed"
        jobs[job_id]["error"] = str(exc)[:1000]
        jobs[job_id]["finished"] = time.time()
        _save_jobs(jobs)
