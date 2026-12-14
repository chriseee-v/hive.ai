import asyncio
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from .errors import WorkerError
from .orchestrator import OllamaClient, ProxyClient
from . import store


# ── Handy Offline STT Integration ──
# Handy is a free, open-source speech-to-text application that works completely offline.
# It uses Whisper or Parakeet V3 models with Silero VAD for silence filtering.
# https://github.com/cjpais/Handy

class HandySTT:
    """Integration with Handy offline speech-to-text application.
    
    Handy provides offline transcription using Whisper or Parakeet V3 models.
    This class handles the CLI integration and status checking.
    """
    
    def __init__(self) -> None:
        self.handy_cli_available = self._check_handy_cli()
        self.transcription_mode = "whisper"  # or "parakeet"
        self.model_size = "medium"  # small, medium, turbo, large
        self.is_listening = False
        self.last_transcription = ""
    
    def _check_handy_cli(self) -> bool:
        """Check if Handy CLI is available."""
        try:
            result = subprocess.run(
                ["handy", "--version"], 
                capture_output=True, text=True, timeout=5
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False
    
    def get_status(self) -> dict[str, Any]:
        """Get Handy STT status."""
        return {
            "available": self.handy_cli_available,
            "mode": self.transcription_mode,
            "model": self.model_size,
            "listening": self.is_listening,
            "last_transcription": self.last_transcription[:100] if self.last_transcription else "",
        }
    
    async def transcribe_from_handy(self, audio_path: str) -> str:
        """Transcribe audio using Handy CLI.
        
        Args:
            audio_path: Path to the audio file to transcribe
            
        Returns:
            Transcribed text
        """
        if not self.handy_cli_available:
            raise WorkerError("Handy CLI is not available. Install Handy first.")
        
        try:
            result = subprocess.run(
                ["handy", "transcribe", audio_path, 
                 "--model", self.model_size,
                 "--mode", self.transcription_mode],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                self.last_transcription = result.stdout.strip()
                return self.last_transcription
            else:
                raise WorkerError(f"Handy transcription failed: {result.stderr}")
        except subprocess.TimeoutExpired:
            raise WorkerError("Handy transcription timed out")
    
    def start_listening(self) -> dict[str, Any]:
        """Start listening via Handy."""
        self.is_listening = True
        self.last_transcription = ""
        return self.get_status()
    
    def stop_listening(self) -> dict[str, Any]:
        """Stop listening via Handy."""
        self.is_listening = False
        return self.get_status()


handy_stt = HandySTT()


class DemoWorker:
    async def run(self, prompt: str) -> AsyncIterator[str]:
        yield "Demo worker accepted the task."
        await asyncio.sleep(0)
        yield f"Local milestone response: {prompt}"


class CodexWorker:
    """Opt-in adapter around the user's local Codex CLI session.

    The adapter intentionally never reads auth files or accepts credentials from the API.
    """

    def __init__(self) -> None:
        self.enabled = os.getenv("COMMAND_CENTRE_CODEX_ENABLED", "false").lower() == "true"
        self._process: subprocess | None = None
        self._process_started_at: float | None = None

    async def run(self, prompt: str) -> AsyncIterator[str]:
        if not self.enabled:
            raise WorkerError("Codex worker is disabled; set COMMAND_CENTRE_CODEX_ENABLED=true")
        if shutil.which("codex") is None:
            raise WorkerError("Codex CLI is not installed or not available on PATH")
        self._process = await asyncio.create_subprocess_exec(
            "codex", "exec", "--skip-git-repo-check", "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._process_started_at = asyncio.get_event_loop().time()
        stdout, stderr = await self._process.communicate(prompt.encode("utf-8"))
        if self._process.returncode != 0:
            detail = stderr.decode("utf-8", errors="replace").strip()[:500]
            raise WorkerError(detail or f"codex exec exited with {self._process.returncode}")
        yield stdout.decode("utf-8", errors="replace").strip()

    def is_running(self) -> bool:
        """Check if a Codex process is currently running."""
        if self._process is None:
            return False
        # Process is running if it hasn't terminated yet
        return self._process.returncode is None

    def get_process_info(self) -> dict[str, Any]:
        """Get information about the Codex process."""
        if self._process is None:
            return {"running": False, "started_at": None, "elapsed": None}
        elapsed = None
        if self._process_started_at is not None:
            import time
            elapsed = time.time() - self._process_started_at
        return {
            "running": self.is_running(),
            "started_at": self._process_started_at,
            "elapsed_seconds": round(elapsed, 2) if elapsed else None,
        }


class OllamaWorker:
    def __init__(self) -> None:
        self.enabled = os.getenv("COMMAND_CENTRE_OLLAMA_ENABLED", "true").lower() == "true"
        self.model = os.getenv("COMMAND_CENTRE_OLLAMA_MODEL", "qwen3.5:4b")

    async def run(self, prompt: str) -> AsyncIterator[str]:
        if not self.enabled:
            raise WorkerError("Ollama is disabled")
        yield await OllamaClient().chat([
            {"role": "system", "content": (
                "You are the user's direct local chat assistant. Reply naturally in clear plain text. "
                "Do not return JSON unless the user explicitly asks for JSON. "
                "Never claim you performed an action, ran a tool, or spawned or contacted an agent "
                "unless a verified result from the system is present in the conversation. "
                "If a capability is unavailable, say so plainly instead of simulating it. "
                "Never invent collaborators, tool output, or agent conversations."
            )},
            {"role": "user", "content": prompt},
        ], num_predict=320, json_mode=False)


class ProxyWorker:
    """Approval-gated worker using the user's local CLIProxyAPI endpoint."""

    def __init__(self) -> None:
        self.enabled = os.getenv("COMMAND_CENTRE_PROXY_ENABLED", "true").lower() == "true"

    async def run(self, prompt: str) -> AsyncIterator[str]:
        if not self.enabled:
            raise WorkerError("CLIProxyAPI worker is disabled; set COMMAND_CENTRE_PROXY_ENABLED=true")
        yield await ProxyClient().responses(prompt)


class LangSearchWorker:
    """Free web-search adapter. It never handles Windows desktop actions."""

    endpoint = "https://api.langsearch.com/v1/web-search"

    def __init__(self) -> None:
        self.api_key = os.getenv("LANGSEARCH_API_KEY", "").strip()

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    async def run(self, prompt: str) -> AsyncIterator[str]:
        if not self.api_key:
            raise WorkerError("LangSearch is not configured; add LANGSEARCH_API_KEY to .env")

        payload = json.dumps({
            "query": prompt,
            "count": 5,
            "contents": {"text": {"max_characters": 3000}},
        }).encode("utf-8")

        def request() -> str:
            try:
                req = urllib.request.Request(
                    self.endpoint,
                    data=payload,
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as response:
                    body = json.loads(response.read().decode("utf-8"))
                if str(body.get("code", "200")) != "200":
                    raise WorkerError(f"LangSearch rejected the query: {body.get('message', 'unknown error')}")
                values = body.get("data", {}).get("webPages", {}).get("value", [])
                if not values:
                    return "No web results were found."
                lines = ["Web results from LangSearch:"]
                for item in values[:5]:
                    title = str(item.get("name", "Untitled")).strip()
                    url = str(item.get("url", "")).strip()
                    text = str(item.get("text") or item.get("snippet") or "").strip()
                    lines.append(f"\n{title}\n{url}\n{text[:3000]}")
                return "\n".join(lines)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
                raise WorkerError(f"LangSearch returned HTTP {exc.code}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                raise WorkerError(f"LangSearch is unavailable: {exc}") from exc

        yield await asyncio.to_thread(request)


class HybridWorker:
    def __init__(self) -> None:
        self.local = OllamaWorker()
        self.cloud = ProxyWorker()

    async def run(self, prompt: str) -> AsyncIterator[str]:
        local_parts: list[str] = []
        async for chunk in self.local.run(prompt):
            local_parts.append(chunk)
            yield f"Local analysis:\n{chunk}"
        local_analysis = "\n".join(local_parts)
        cloud_prompt = f"Complete the approved task using this local analysis as context.\n\nTask:\n{prompt}\n\nLocal analysis:\n{local_analysis}"
        async for chunk in self.cloud.run(cloud_prompt):
            yield f"Cloud execution:\n{chunk}"



_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{12,}")


def _redact_bearer(text: str) -> str:
    """Never render delegation/API bearer tokens in traces or timelines."""
    return _BEARER_RE.sub(r"\1•••", str(text or ""))


def _t3_item_to_trace(typ: str, payload: str) -> dict[str, Any] | None:
    """Convert one stored T3 turn item to a Hivedeck trace node (or None)."""
    try:
        p = json.loads(payload)
    except Exception:
        return None
    if typ == "reasoning":
        text = str(p.get("text") or "").strip()
        if not text:
            return None
        half = len(text) // 2
        if half > 40 and text[:half].strip() == text[half:].strip():
            text = text[:half].strip()
        return {"kind": "reasoning", "title": "Reasoning", "detail": _redact_bearer(text)[:1800]}
    if typ == "command_execution":
        cmd = _redact_bearer(str(p.get("input") or "").strip())
        output = _redact_bearer(str(p.get("output") or "").strip())
        if not cmd:
            return None
        detail = f"$ {cmd}" + (f"\n\n{output}" if output else "")
        return {"kind": "tool", "title": f"Command: {cmd[:60]}", "detail": detail[:2200]}
    if typ == "dynamic_tool":
        name = str(p.get("toolName") or "tool")
        args = p.get("input")
        output = p.get("output")
        detail = json.dumps(args, ensure_ascii=False)[:1200] if args is not None else ""
        if output:
            detail += "\n\nOutput:\n" + str(output)[:800]
        return {"kind": "tool", "title": _redact_bearer(name), "detail": _redact_bearer(detail.strip())[:2000]}
    if typ == "file_change":
        fname = str(p.get("fileName") or p.get("title") or "file")
        return {"kind": "tool", "title": f"Edited {fname}", "detail": str(p.get("newStr") or "")[:800]}
    if typ == "file_search":
        label = str(p.get("query") or p.get("title") or "File search")
        return {"kind": "tool", "title": f"File search: {label}"[:80], "detail": str(p.get("text") or "")[:800]}
    return None


def _t3_db_path() -> str:
    return os.getenv("COMMAND_CENTRE_T3_DB", str(Path.home() / ".t3" / "userdata" / "statev2.sqlite"))


def _max_t3_item_rowid() -> int:
    db = _t3_db_path()
    if not Path(db).is_file():
        return 0
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute("SELECT COALESCE(MAX(rowid), 0) FROM orchestration_v2_projection_turn_items").fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0
    finally:
        con.close()


def _read_t3_items_since(since_rowid: int, limit: int = 100) -> tuple[list[dict[str, Any]], int]:
    """New turn items inserted after ``since_rowid`` (live trace polling)."""
    db = _t3_db_path()
    if not Path(db).is_file():
        return [], since_rowid
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute(
            "SELECT rowid, type, payload_json FROM orchestration_v2_projection_turn_items "
            "WHERE rowid > ? AND type IN ('reasoning','command_execution','dynamic_tool','file_change','file_search') "
            "ORDER BY rowid ASC LIMIT ?",
            (since_rowid, limit),
        ).fetchall()
    except Exception:
        return [], since_rowid
    finally:
        con.close()
    items: list[dict[str, Any]] = []
    last = since_rowid
    for rowid, typ, payload in rows:
        last = int(rowid)
        item = _t3_item_to_trace(str(typ), str(payload))
        if item:
            items.append(item)
    return items, last


_SUBAGENT_TERMINAL = {"completed", "failed", "cancelled", "canceled", "error"}


def _t3_active_subagents(thread_id: str) -> list[dict[str, Any]]:
    """Still-running native subagents (direct + descendants) of a T3 thread.

    T3 records delegations in ``orchestration_v2_projection_subagents``
    (thread_id -> child_thread_id, status). The parent CLI can return while
    a delegated child keeps running server-side; this lets the worker drain
    those traces instead of finishing blind.
    """
    db = _t3_db_path()
    if not thread_id or not Path(db).is_file():
        return []
    import sqlite3

    active: list[dict[str, Any]] = []
    seen: set[str] = {thread_id}
    frontier = [thread_id]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        for _depth in range(3):
            if not frontier:
                break
            placeholders = ",".join("?" for _ in frontier)
            rows = con.execute(
                "SELECT child_thread_id, status FROM orchestration_v2_projection_subagents "
                f"WHERE thread_id IN ({placeholders})",
                frontier,
            ).fetchall()
            frontier = []
            for child_id, status in rows:
                child_id = str(child_id or "")
                if not child_id or child_id in seen:
                    continue
                seen.add(child_id)
                frontier.append(child_id)
                if str(status or "").lower() not in _SUBAGENT_TERMINAL:
                    title = ""
                    try:
                        trow = con.execute(
                            "SELECT title FROM orchestration_v2_projection_threads WHERE thread_id = ?",
                            (child_id,),
                        ).fetchone()
                        title = str(trow[0] or "") if trow else ""
                    except Exception:
                        title = ""
                    active.append({"child_thread_id": child_id, "status": str(status or ""), "title": title})
    except Exception:
        return active
    finally:
        con.close()
    return active


def _t3_final_reply(thread_id: str) -> str:
    """Latest substantial assistant reply stored for a T3 thread (or "").

    Recovery path: when the Hivedeck backend restarts mid-run, the task is
    marked cancelled with an empty result while the T3 run keeps going
    server-side and eventually produces its final assistant message. The
    last long-form assistant text is that reply (shorter trailing progress
    notes like "Step 3/4 delegated..." are skipped when a long one exists).
    """
    db = _t3_db_path()
    if not thread_id or not Path(db).is_file():
        return ""
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute(
            "SELECT payload_json FROM orchestration_v2_projection_turn_items "
            "WHERE thread_id = ? AND type = 'assistant_message' ORDER BY ordinal ASC",
            (thread_id,),
        ).fetchall()
    except Exception:
        return ""
    finally:
        con.close()
    texts: list[str] = []
    for (payload,) in rows:
        try:
            text = str(json.loads(payload).get("text") or "").strip()
        except Exception:
            continue
        if text:
            texts.append(text)
    if not texts:
        return ""
    # Skip progress notes ("Step 3/4 delegated...") and trailing follow-up
    # corrections ("Added the verified public link...") when a real final
    # answer exists — a follow-up can be longer than the answer itself.
    progress = re.compile(r"^(step\s*\d|started|added|updated|working|delegated|waiting)\b", re.I)
    finals = [t for t in texts if not progress.match(t.lstrip())]
    pool = finals or texts
    long_texts = [t for t in pool if len(t) >= 400]
    return (long_texts[-1] if long_texts else pool[-1])[:12000]


def _t3_threads_by_title(title: str, limit: int = 5) -> list[tuple[str, str]]:
    """Recent T3 threads with this exact title: [(thread_id, created_at), ...].

    Fallback lookup for restart-interrupted runs: the worker only persists
    its thread mapping after the CLI returns, so an interrupted run has no
    mapping — but its thread exists in T3 under the agent's name (the worker
    starts threads with --title <agent name>), created around task start.
    """
    db = _t3_db_path()
    if not title or not Path(db).is_file():
        return []
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute(
            "SELECT thread_id, created_at FROM orchestration_v2_projection_threads "
            "WHERE title = ? ORDER BY created_at DESC LIMIT ?",
            (title, max(1, min(int(limit), 20))),
        ).fetchall()
        return [(str(tid), str(created or "")) for tid, created in rows]
    except Exception:
        return []
    finally:
        con.close()


def _t3_thread_for_agent(agent_id: str, agent_name: str, tenant_id: str, owner_email: str) -> str:
    """Resolve an agent's current T3 thread id (projection thread_id).

    Order: persisted worker mapping (exact key, then same tenant+agent),
    then title+workspace fallback (interrupted runs never wrote a mapping,
    and mapped values may be app thread ids that hold no turn items — so
    candidates are accepted only when they actually have messages).
    """
    db = _t3_db_path()
    if not Path(db).is_file():
        return ""
    import sqlite3

    tenant_seg = _safe_segment(tenant_id or "local")
    user_segs = [_safe_segment(owner_email or "shared"), "shared"]
    candidates: list[str] = []
    try:
        threads = store.read_json("t3_agent_threads.json", {}) or {}
    except Exception:
        threads = {}
    if isinstance(threads, dict):
        for seg in user_segs:
            val = threads.get(f"{tenant_id or 'local'}|{seg}|{agent_id}")
            if val and str(val) not in candidates:
                candidates.append(str(val))
        for key, val in threads.items():
            parts = str(key).split("|")
            if len(parts) >= 3 and parts[0] == (tenant_id or "local") and parts[2] == agent_id and str(val) not in candidates:
                candidates.append(str(val))
    # Rotation marker: the thread that was current at rotation time belongs
    # to the previous conversation and must not be rediscovered by the title
    # fallback. New format hides specific thread ids; legacy format is a
    # timestamp (threads created at/before it are hidden — unless currently
    # running, since a live run must never become invisible mid-flight).
    marker_raw: Any = None
    hide_ids: set[str] = set()
    marker_iso = ""
    try:
        rotated = store.read_json("t3_agent_threads_rotated.json", {}) or {}
        if isinstance(rotated, dict):
            marker_raw = rotated.get(f"{tenant_id or 'local'}|{agent_id}")
    except Exception:
        marker_raw = None
    if isinstance(marker_raw, dict):
        hide_ids = {str(x) for x in (marker_raw.get("hide") or [])}
        marker_iso = str(marker_raw.get("at") or "")
    elif marker_raw:
        marker_iso = str(marker_raw)

    def _after_marker(created: str) -> bool:
        if not marker_iso:
            return True
        try:
            def _p(v: str):
                d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            return _p(created) > _p(marker_iso)
        except Exception:
            return str(created or "") > marker_iso

    def _is_hidden(tid: str, created: str, con) -> bool:
        if tid in hide_ids:
            return True
        if marker_iso and hide_ids:
            return False  # structured marker: hide list is authoritative
        if marker_iso and not _after_marker(created):
            # Legacy timestamp marker: a currently-running thread stays visible.
            try:
                row = con.execute(
                    "SELECT status FROM orchestration_v2_projection_runs WHERE thread_id = ? ORDER BY ordinal DESC LIMIT 1",
                    (tid,),
                ).fetchone()
                if row and str(row[0] or "").lower() == "running":
                    return False
            except Exception:
                pass
            return True
        return False

    base = os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip()
    workspaces = {str(Path(base) / tenant_seg / seg) for seg in user_segs}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        def _has_messages(tid: str) -> bool:
            try:
                row = con.execute(
                    "SELECT 1 FROM orchestration_v2_projection_messages WHERE thread_id = ? LIMIT 1", (tid,)
                ).fetchone()
                return row is not None
            except Exception:
                return False

        for tid in candidates:
            if _has_messages(tid):
                return tid
        if agent_name:
            rows = con.execute(
                "SELECT t.thread_id, p.workspace_root, t.created_at FROM orchestration_v2_projection_threads t "
                "LEFT JOIN projection_projects p ON p.project_id = t.project_id "
                "WHERE t.title = ? ORDER BY t.created_at DESC LIMIT 10",
                (agent_name,),
            ).fetchall()
            for tid, root, created in rows:
                if str(root or "") in workspaces and str(tid) not in candidates and not _is_hidden(str(tid), str(created or ""), con) and _has_messages(str(tid)):
                    return str(tid)
            for tid, _root_value, created in rows:
                if str(tid) not in candidates and not _is_hidden(str(tid), str(created or ""), con) and _has_messages(str(tid)):
                    return str(tid)
    except Exception:
        pass
    finally:
        con.close()
    return candidates[0] if candidates else ""


def _rotate_t3_thread(agent_id: str, tenant_id: str, agent_name: str = "", owner_email: str = "") -> int:
    """Start the agent's next conversation on a fresh T3 thread.

    Resolves the current thread first (so the marker hides exactly that
    thread, never a just-started or still-running newer one), deletes the
    persisted thread mapping and run counter for this tenant+agent, and
    stamps a structured rotation marker. The next worker run creates a
    brand-new T3 thread. Returns mappings deleted.
    """
    tenant = tenant_id or "local"
    current_tid = ""
    try:
        current_tid = _t3_thread_for_agent(agent_id, agent_name, tenant, owner_email)
    except Exception:
        current_tid = ""
    deleted = 0
    try:
        threads = store.read_json("t3_agent_threads.json", {}) or {}
        if isinstance(threads, dict):
            for key in list(threads):
                parts = str(key).split("|")
                if len(parts) >= 3 and parts[0] == tenant and parts[2] == agent_id:
                    threads.pop(key, None)
                    deleted += 1
            if deleted:
                store.write_json("t3_agent_threads.json", threads)
    except Exception:
        pass
    try:
        runs = store.read_json("t3_agent_thread_runs.json", {}) or {}
        if isinstance(runs, dict):
            changed = False
            for key in list(runs):
                parts = str(key).split("|")
                if len(parts) >= 3 and parts[0] == tenant and parts[2] == agent_id:
                    runs.pop(key, None)
                    changed = True
            if changed:
                store.write_json("t3_agent_thread_runs.json", runs)
    except Exception:
        pass
    try:
        rotated = store.read_json("t3_agent_threads_rotated.json", {}) or {}
        if not isinstance(rotated, dict):
            rotated = {}
        key = f"{tenant}|{agent_id}"
        previous = rotated.get(key)
        hide: set[str] = set()
        if isinstance(previous, dict):
            hide = {str(x) for x in (previous.get("hide") or [])}
        if current_tid:
            hide.add(str(current_tid))
        rotated[key] = {"at": datetime.now(timezone.utc).isoformat(), "hide": sorted(hide)}
        store.write_json("t3_agent_threads_rotated.json", rotated)
    except Exception:
        pass
    return deleted


def _t3_thread_timeline(thread_id: str, limit_turns: int = 8) -> dict[str, Any]:
    """Full multi-run timeline of a T3 thread, T3-UI style.

    Reads T3's own projection tables (the same data the T3 web UI renders):
    per-run user/assistant messages, activity trace items, native subagents
    with their final replies, and run statuses (completed/interrupted/
    running). This is what keeps the Hivedeck Swarm conversation synced
    with the T3 thread no matter which side a turn started from.
    """
    empty: dict[str, Any] = {"exists": False, "thread_id": thread_id, "turns": [], "active": False}
    db = _t3_db_path()
    if not thread_id or not Path(db).is_file():
        return empty
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        trow = con.execute(
            "SELECT title, updated_at FROM orchestration_v2_projection_threads WHERE thread_id = ?", (thread_id,)
        ).fetchone()
        if trow is None:
            return empty
        runs = {
            int(r["ordinal"]): {
                "ordinal": int(r["ordinal"]), "status": str(r["status"] or ""),
                "requested_at": str(r["requested_at"] or ""), "completed_at": str(r["completed_at"] or ""),
                "messages": [], "trace": [], "subagents": [],
                "activity": {"commands": 0, "tools": 0, "files": 0, "reasoning": 0},
                "interrupted": str(r["status"] or "") == "interrupted",
            }
            for r in con.execute(
                "SELECT ordinal, status, requested_at, completed_at FROM orchestration_v2_projection_runs "
                "WHERE thread_id = ? ORDER BY ordinal ASC", (thread_id,),
            ).fetchall()
        }
        max_run = max(runs) if runs else 0
        min_run = max(1, max_run - max(1, min(int(limit_turns or 8), 50)) + 1)
        items = con.execute(
            "SELECT type, status, ordinal, payload_json FROM orchestration_v2_projection_turn_items "
            "WHERE thread_id = ? AND ordinal >= ? ORDER BY ordinal ASC LIMIT 4000",
            (thread_id, min_run * 1000000),
        ).fetchall()
        trace_counter: dict[int, int] = {}
        for r in items:
            run_no = int(r["ordinal"]) // 1000000
            turn = runs.setdefault(run_no, {
                "ordinal": run_no, "status": "", "requested_at": "", "completed_at": "",
                "messages": [], "trace": [], "subagents": [],
                "activity": {"commands": 0, "tools": 0, "files": 0, "reasoning": 0},
                "interrupted": False,
            })
            typ = str(r["type"] or "")
            try:
                p = json.loads(r["payload_json"] or "{}")
            except Exception:
                p = {}
            if typ in ("run_interrupt_request", "run_interrupt_result") or str(r["status"] or "") == "interrupted":
                turn["interrupted"] = True
                continue
            if typ == "user_message":
                text = str(p.get("text") or "").strip()
                if not text:
                    continue
                # The worker seeds run 1 with instructions + "\n\nTask:\n<task>".
                if run_no == min(runs) and "\n\nTask:\n" in text:
                    text = text.split("\n\nTask:\n", 1)[1].strip()
                # The execution prompt appends a backend system note (task id,
                # delegation token, MCP guidance) and injected brain context
                # after the user's own words — display only the user's words.
                for marker in ("\n\n[system] Your Hivedeck task id is", "\n[system] Your Hivedeck task id is"):
                    if marker in text:
                        text = text.split(marker, 1)[0].strip()
                        break
                role = "user" if str(p.get("createdBy") or "") == "user" or run_no == min(runs) else "system"
                turn["messages"].append({"role": role, "text": _redact_bearer(text)[:12000]})
                continue
            if typ == "assistant_message":
                text = str(p.get("text") or "").strip()
                if text:
                    turn["messages"].append({"role": "assistant", "text": _redact_bearer(text)[:20000]})
                continue
            node = _t3_item_to_trace(typ, str(r["payload_json"] or ""))
            if node:
                idx = trace_counter.get(run_no, 0)
                trace_counter[run_no] = idx + 1
                node = {**node, "id": f"r{run_no}-{idx}", "status": "running" if str(r["status"] or "") == "running" else "completed"}
                turn["trace"].append(node)
                if typ == "command_execution":
                    turn["activity"]["commands"] += 1
                elif typ == "dynamic_tool":
                    turn["activity"]["tools"] += 1
                elif typ in ("file_change", "file_search"):
                    turn["activity"]["files"] += 1
                elif typ == "reasoning":
                    turn["activity"]["reasoning"] += 1
        # Native subagents grouped by the parent run that spawned them.
        try:
            sub_rows = con.execute(
                "SELECT child_thread_id, status, run_id FROM orchestration_v2_projection_subagents WHERE thread_id = ? ORDER BY started_at ASC",
                (thread_id,),
            ).fetchall()
        except Exception:
            sub_rows = []
        for sr in sub_rows:
            child_id = str(sr["child_thread_id"] or "")
            run_id = str(sr["run_id"] or "")
            run_no = 0
            marker = ":ordinal:"
            if marker in run_id:
                try:
                    run_no = int(run_id.rsplit(marker, 1)[1])
                except Exception:
                    run_no = 0
            title = ""
            try:
                t2 = con.execute(
                    "SELECT title FROM orchestration_v2_projection_threads WHERE thread_id = ?", (child_id,)
                ).fetchone()
                title = str(t2[0] or "") if t2 else ""
            except Exception:
                title = ""
            entry = {
                "title": title or child_id[:48], "status": str(sr["status"] or ""),
                "thread_id": child_id,
                "final_text": "",  # filled by _t3_thread_timeline_for_agent
            }
            # final reply filled below (needs its own connection-free read)
            turn = runs.get(run_no)
            if turn is not None:
                turn["subagents"].append(entry)
            elif runs:
                runs[max(runs)]["subagents"].append(entry)
        turns = [runs[k] for k in sorted(runs) if runs[k]["messages"] or runs[k]["trace"] or runs[k]["subagents"]]
        active = any(t["status"] == "running" for t in turns) or bool(_t3_active_subagents(thread_id))
        return {
            "exists": True, "thread_id": thread_id, "title": str(trow["title"] or ""),
            "updated_at": str(trow["updated_at"] or ""), "active": active, "turns": turns,
        }
    except Exception:
        return empty
    finally:
        con.close()


def _t3_thread_timeline_for_agent(agent_id: str, agent_name: str, tenant_id: str, owner_email: str, limit_turns: int = 8) -> dict[str, Any]:
    thread_id = _t3_thread_for_agent(agent_id, agent_name, tenant_id, owner_email)
    if not thread_id:
        return {"exists": False, "thread_id": "", "turns": [], "active": False}
    timeline = _t3_thread_timeline(thread_id, limit_turns=limit_turns)
    # Fill subagent final replies now that the read connection is closed
    # (_t3_final_reply opens its own read-only connection per child).
    for turn in timeline.get("turns", []):
        for sub in turn.get("subagents", []):
            if sub.get("thread_id"):
                try:
                    sub["final_text"] = _t3_final_reply(str(sub["thread_id"]))[:6000]
                except Exception:
                    sub["final_text"] = ""
    return timeline


def _t3_environment_id() -> str:
    """The local T3 server's environment id (for /threads/<env>/<thread> links)."""
    try:
        text = (Path.home() / ".t3" / "userdata" / "environment-id").read_text(encoding="utf-8", errors="ignore")
        return text.strip().split()[0] if text.strip() else ""
    except Exception:
        return ""


def _t3_canonical_thread_id(thread_id: str) -> str:
    """Resolve a URL-decoded thread id to the exact id stored in T3.

    Delegated-task thread ids embed literal ``%3A`` separators in the DB
    (``thread:delegated-task:command%3Amcp%3A<uuid>%3Adelegate-task%3A…``).
    Through browser encodeURIComponent + proxy routing they can arrive with
    those separators decoded to plain ``:`` — rebuild the stored form by
    re-encoding every colon after the first and matching against the table.
    """
    tid = str(thread_id or "")
    if not tid:
        return tid
    candidates = [tid]
    if ":" in tid:
        head, rest = tid.split(":", 1)
        variant_all = head + ":" + rest.replace(":", "%3A")
        if variant_all not in candidates:
            candidates.append(variant_all)
        # Delegated-task ids keep the first two separators literal and encode
        # the rest: thread:delegated-task:command%3Amcp%3A<uuid>%3A...
        parts = tid.split(":")
        if len(parts) >= 3:
            variant_delegated = ":".join(parts[:2]) + ":" + "%3A".join(parts[2:])
            if variant_delegated not in candidates:
                candidates.append(variant_delegated)
    db = _t3_db_path()
    if not Path(db).is_file():
        return tid
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        for cand in candidates:
            row = con.execute(
                "SELECT 1 FROM orchestration_v2_projection_threads WHERE thread_id = ? LIMIT 1", (cand,)
            ).fetchone()
            if row:
                return cand
    except Exception:
        pass
    finally:
        con.close()
    return tid


def _t3_thread_workspace(thread_id: str) -> str:
    thread_id = _t3_canonical_thread_id(thread_id)
    db = _t3_db_path()
    if not thread_id or not Path(db).is_file():
        return ""
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute(
            "SELECT p.workspace_root FROM orchestration_v2_projection_threads t "
            "LEFT JOIN projection_projects p ON p.project_id = t.project_id WHERE t.thread_id = ?",
            (thread_id,),
        ).fetchone()
        return str(row[0] or "") if row else ""
    except Exception:
        return ""
    finally:
        con.close()


def _t3_threads_list(tenant_id: str, is_owner: bool, limit: int = 60) -> dict[str, Any]:
    """Live/recent T3 threads in the agent workspace, tenant-scoped.

    Mirrors T3's own sidebar model from its projection tables: latest run
    status per thread plus active native subagents. Only threads under the
    agent-workspace base (and, for non-owners, this tenant's segment) are
    visible — T3 threads from other projects/workspaces never leak in.
    """
    db = _t3_db_path()
    empty: dict[str, Any] = {"environment_id": _t3_environment_id(), "threads": []}
    if not Path(db).is_file():
        return empty
    import sqlite3

    base = Path(os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip())
    tenant_seg = _safe_segment(tenant_id or "local")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT t.thread_id, t.title, t.created_at, t.updated_at, p.workspace_root, "
            "(SELECT status FROM orchestration_v2_projection_runs r WHERE r.thread_id = t.thread_id ORDER BY ordinal DESC LIMIT 1) AS latest_status, "
            "(SELECT COUNT(*) FROM orchestration_v2_projection_messages m WHERE m.thread_id = t.thread_id) AS msg_count "
            "FROM orchestration_v2_projection_threads t "
            "LEFT JOIN projection_projects p ON p.project_id = t.project_id "
            "ORDER BY t.updated_at DESC LIMIT 300"
        ).fetchall()
        terminal = ",".join("?" for _ in _SUBAGENT_TERMINAL)
        out: list[dict[str, Any]] = []
        for r in rows:
            title = str(r["title"] or "")
            if not title or title == "Deleted thread":
                continue
            root = str(r["workspace_root"] or "")
            if not root:
                continue
            try:
                rel = Path(root).relative_to(base)
            except ValueError:
                continue
            if not is_owner and (not rel.parts or rel.parts[0] != tenant_seg):
                continue
            msg_count = int(r["msg_count"] or 0)
            if msg_count == 0:
                continue
            tid = str(r["thread_id"] or "")
            latest = str(r["latest_status"] or "")
            try:
                sub_active = con.execute(
                    f"SELECT COUNT(*) FROM orchestration_v2_projection_subagents "
                    f"WHERE thread_id = ? AND lower(status) NOT IN ({terminal})",
                    (tid, *_SUBAGENT_TERMINAL),
                ).fetchone()[0]
            except Exception:
                sub_active = 0
            out.append({
                "thread_id": tid, "title": title,
                "workspace": root, "created_at": str(r["created_at"] or ""),
                "updated_at": str(r["updated_at"] or ""), "latest_status": latest,
                "active": latest == "running" or int(sub_active or 0) > 0,
                "msg_count": msg_count, "subagents_active": int(sub_active or 0),
            })
        # Active first, then newest (stable two-pass sort).
        out.sort(key=lambda x: x["updated_at"], reverse=True)
        out.sort(key=lambda x: not x["active"])
        return {"environment_id": _t3_environment_id(), "threads": out[: max(1, min(int(limit or 60), 200))]}
    except Exception:
        return empty
    finally:
        con.close()


def _parse_bool_frontmatter(value: str) -> bool:
    return str(value).strip().lower() in {"true", "yes", "1", "on"}


def _parse_list_frontmatter(value: str) -> list[str]:
    raw = str(value).strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [item.strip().strip('"').strip("'") for item in raw.split(",") if item.strip()]


_SKILL_LIST_KEYS = {
    "allowed-tools": "allowed_tools", "allowed_tools": "allowed_tools", "tools": "allowed_tools",
    "disallowed-tools": "disallowed_tools", "disallowed_tools": "disallowed_tools",
    "paths": "paths",
}
_SKILL_SCALAR_KEYS = {
    "name": "name", "description": "description",
    "when_to_use": "when_to_use", "when-to-use": "when_to_use", "whentouse": "when_to_use",
    "model": "model", "effort": "effort", "context": "context", "agent": "agent", "version": "version",
}
_SKILL_BOOL_KEYS = {
    "user-invocable": "user_invocable", "user_invocable": "user_invocable",
    "disable-model-invocation": "disable_model_invocation",
    "disable_model_invocation": "disable_model_invocation",
}


def _skill_frontmatter_full(text: str) -> dict[str, Any]:
    """Full SKILL.md frontmatter (OpenClaude-style fields), normalized keys.

    Only keys actually present are returned, except the two boolean flags
    which default the way OpenClaude defines them (user-invocable: true,
    disable-model-invocation: false) so callers can rely on them.
    """
    out: dict[str, Any] = {"user_invocable": True, "disable_model_invocation": False}
    lines = str(text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip().strip('"').strip("'")
        if key in _SKILL_SCALAR_KEYS:
            out.setdefault(_SKILL_SCALAR_KEYS[key], value)
        elif key in _SKILL_LIST_KEYS:
            out.setdefault(_SKILL_LIST_KEYS[key], _parse_list_frontmatter(value))
        elif key in _SKILL_BOOL_KEYS:
            out[_SKILL_BOOL_KEYS[key]] = _parse_bool_frontmatter(value)
    return out


def _skill_frontmatter(text: str) -> tuple[str, str]:
    """(name, description) from a SKILL.md frontmatter block, '' when absent."""
    full = _skill_frontmatter_full(text)
    return str(full.get("name") or ""), str(full.get("description") or "")


def _skill_body(text: str) -> str:
    """Markdown body with the leading frontmatter block removed."""
    lines = str(text or "").splitlines()
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                return "\n".join(lines[i + 1:])
    return str(text or "")


def _skill_roots(tenant_id: str, owner_email: str) -> list[tuple[Path, str]]:
    """(skills_dir, scope) in priority order: agent workspace first, then global."""
    base = Path(os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip())
    tenant_seg = _safe_segment(tenant_id or "local")
    roots: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for seg in (_safe_segment(owner_email or "shared"), "shared"):
        root = base / tenant_seg / seg / ".opencode" / "skills"
        if root not in seen:
            seen.add(root)
            roots.append((root, "workspace"))
    global_root = Path.home() / ".config" / "opencode" / "skills"
    if global_root not in seen:
        roots.append((global_root, "global"))
    return roots


def _t3_skills_list(tenant_id: str, owner_email: str) -> list[dict[str, Any]]:
    """Skills discoverable by this tenant's agents (workspace + global).

    Mirrors OpenCode/T3 skill discovery: <root>/<slug>/SKILL.md with
    name/description frontmatter. Workspace skills shadow global ones.
    """
    out: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for root, scope in _skill_roots(tenant_id, owner_email):
        if not root.is_dir():
            continue
        for skill_file in sorted(root.glob("*/SKILL.md")):
            try:
                text = skill_file.read_text(encoding="utf-8", errors="ignore")[:3000]
            except Exception:
                continue
            full = _skill_frontmatter_full(text)
            name = str(full.get("name") or "")
            description = str(full.get("description") or "")
            name = name or skill_file.parent.name
            key = name.lower()
            if not name or key in seen_names:
                continue
            seen_names.add(key)
            if not description:
                body = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("---")]
                description = body[0][:160] if body else ""
            entry: dict[str, Any] = {"name": name, "description": description[:300], "scope": scope}
            for src_key, dst_key in (
                ("when_to_use", "whenToUse"), ("model", "model"), ("effort", "effort"),
                ("context", "context"), ("agent", "agent"),
                ("allowed_tools", "allowedTools"), ("disallowed_tools", "disallowedTools"),
                ("paths", "paths"),
            ):
                if full.get(src_key):
                    entry[dst_key] = full[src_key]
            entry["userInvocable"] = bool(full.get("user_invocable", True))
            entry["disableModelInvocation"] = bool(full.get("disable_model_invocation", False))
            out.append(entry)
    out.sort(key=lambda s: s["name"].lower())
    return out


def _load_skill_content(name: str, tenant_id: str, owner_email: str) -> str:
    """SKILL.md body for a mentioned skill name ($token / /skill:name), or ''."""
    wanted = str(name or "").strip().lower()
    if not wanted:
        return ""
    for root, _scope in _skill_roots(tenant_id, owner_email):
        if not root.is_dir():
            continue
        for skill_file in sorted(root.glob("*/SKILL.md")):
            try:
                text = skill_file.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            fm_name, _desc = _skill_frontmatter(text[:3000])
            if (fm_name or skill_file.parent.name).lower() != wanted and skill_file.parent.name.lower() != wanted:
                continue
            return _skill_body(text).strip()[:6000]
    return ""


_INVOKED_SKILLS_FILE = "t3_agent_invoked_skills.json"
_INVOKED_SKILLS_CAP = 12


def _invoked_skills_key(tenant_id: str, user_id: str, agent_id: str) -> str:
    return f"{tenant_id or 'local'}|{user_id or 'shared'}|{agent_id or 'agent'}"


def record_invoked_skills(tenant_id: str, user_id: str, agent_id: str, names: Any) -> list[str]:
    """Remember skills this agent invoked, so a rotated/fresh thread re-seeds
    them — the Hivedeck analogue of OpenClaude preserving invoked skills
    across compaction (per-agent, most recent last, capped)."""
    clean: list[str] = []
    for name in names or []:
        nm = str(name).strip().lower()
        if nm and nm not in clean:
            clean.append(nm)
    if not clean:
        return load_invoked_skills(tenant_id, user_id, agent_id)
    data = store.read_json(_INVOKED_SKILLS_FILE, {}) or {}
    if not isinstance(data, dict):
        data = {}
    key = _invoked_skills_key(tenant_id, user_id, agent_id)
    existing = [str(n).strip().lower() for n in (data.get(key) or []) if str(n).strip()]
    merged = existing + [n for n in clean if n not in existing]
    merged = merged[-_INVOKED_SKILLS_CAP:]
    data[key] = merged
    store.write_json(_INVOKED_SKILLS_FILE, data)
    return merged


def load_invoked_skills(tenant_id: str, user_id: str, agent_id: str) -> list[str]:
    try:
        data = store.read_json(_INVOKED_SKILLS_FILE, {}) or {}
        if isinstance(data, dict):
            return [str(n) for n in (data.get(_invoked_skills_key(tenant_id, user_id, agent_id)) or [])]
    except Exception:
        pass
    return []


def _preload_skill_block(tenant_id: str, user_id: str, names: Any, total_cap: int = 12000, per_skill: int = 6000) -> str:
    """Skill bodies for a fresh-thread seed (spec preloads + previously
    invoked skills), capped so the stable prefix stays cache-friendly."""
    blocks: list[str] = []
    used = 0
    seen: set[str] = set()
    for raw in list(names or [])[:_INVOKED_SKILLS_CAP]:
        nm = str(raw).strip().lower()
        if not nm or nm in seen:
            continue
        seen.add(nm)
        body = _load_skill_content(nm, tenant_id, user_id)
        if not body:
            continue
        chunk = f"Preloaded skill ${nm}:\n{body[:per_skill]}"
        if used + len(chunk) > total_cap:
            chunk = chunk[: max(0, total_cap - used)]
            if chunk:
                blocks.append(chunk)
            break
        blocks.append(chunk)
        used += len(chunk)
    return "\n\n".join(blocks)


def _t3_thread_lineage(thread_id: str) -> dict[str, Any]:
    """Ancestors + descendants of a T3 thread from the subagents relation table.

    Mirrors T3's thread-relationships model: each delegated subagent is a
    child thread linked to its parent thread/run, recursively.
    """
    empty: dict[str, Any] = {"exists": False, "thread_id": thread_id, "title": "", "ancestors": [], "descendants": []}
    db = _t3_db_path()
    if not thread_id or not Path(db).is_file():
        return empty
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        def _title(tid: str) -> str:
            try:
                row = con.execute(
                    "SELECT title FROM orchestration_v2_projection_threads WHERE thread_id = ?", (tid,)
                ).fetchone()
                return str(row[0] or "") if row else ""
            except Exception:
                return ""

        def _latest_status(tid: str) -> str:
            try:
                row = con.execute(
                    "SELECT status FROM orchestration_v2_projection_runs WHERE thread_id = ? ORDER BY ordinal DESC LIMIT 1",
                    (tid,),
                ).fetchone()
                return str(row[0] or "") if row else ""
            except Exception:
                return ""

        root_title = _title(thread_id)
        if not root_title:
            return empty
        # Ancestors: walk child -> parent links upward.
        ancestors: list[dict[str, Any]] = []
        seen_up = {thread_id}
        cursor = thread_id
        for _ in range(6):
            try:
                row = con.execute(
                    "SELECT thread_id FROM orchestration_v2_projection_subagents WHERE child_thread_id = ? LIMIT 1",
                    (cursor,),
                ).fetchone()
            except Exception:
                row = None
            if not row:
                break
            parent = str(row[0] or "")
            if not parent or parent in seen_up:
                break
            seen_up.add(parent)
            ancestors.append({"thread_id": parent, "title": _title(parent) or parent[:40], "status": _latest_status(parent)})
            cursor = parent
        ancestors.reverse()
        # Descendants: BFS down parent -> child links.
        descendants: list[dict[str, Any]] = []
        seen_down = {thread_id}
        frontier: list[tuple[str, int]] = [(thread_id, 0)]
        while frontier:
            parent_id, depth = frontier.pop(0)
            if depth >= 4:
                continue
            try:
                rows = con.execute(
                    "SELECT child_thread_id, status FROM orchestration_v2_projection_subagents "
                    "WHERE thread_id = ? ORDER BY started_at ASC",
                    (parent_id,),
                ).fetchall()
            except Exception:
                rows = []
            for child_id, status in rows:
                child_id = str(child_id or "")
                if not child_id or child_id in seen_down:
                    continue
                seen_down.add(child_id)
                descendants.append({
                    "thread_id": child_id, "title": _title(child_id) or child_id[:40],
                    "status": str(status or _latest_status(child_id)), "depth": depth + 1, "parent_id": parent_id,
                })
                frontier.append((child_id, depth + 1))
        return {
            "exists": True, "thread_id": thread_id, "title": root_title,
            "status": _latest_status(thread_id),
            "ancestors": ancestors, "descendants": descendants,
        }
    except Exception:
        return empty
    finally:
        con.close()


def _read_t3_items(thread_id: str, limit: int = 120) -> list[dict[str, Any]]:
    """Read a T3 thread's turn items (read-only) for the Hivedeck trace.

    T3 stores reasoning, command executions and tool calls in its SQLite
    state; the CLI only prints messages, so we read the projection directly.
    """
    import sqlite3

    db = os.getenv("COMMAND_CENTRE_T3_DB", str(Path.home() / ".t3" / "userdata" / "statev2.sqlite"))
    if not Path(db).is_file():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute(
            "select type, status, payload_json from orchestration_v2_projection_turn_items "
            "where thread_id=? and type in ('reasoning','command_execution','dynamic_tool','file_change','file_search') "
            "order by ordinal desc limit ?",
            (thread_id, limit),
        ).fetchall()
    finally:
        con.close()
    items: list[dict[str, Any]] = []
    seen_items: set[tuple[str, str]] = set()
    for typ, status, payload in reversed(rows):
        item = _t3_item_to_trace(str(typ), str(payload))
        if not item:
            continue
        key = (str(typ), str(item.get("detail") or "")[:300])
        if key in seen_items:
            continue
        seen_items.add(key)
        items.append(item)
    return items


def _safe_segment(value: str) -> str:
    """A filesystem-safe path segment for a tenant/user id."""
    cleaned = re.sub(r"[^A-Za-z0-9._@-]+", "_", str(value or "")).strip("._")
    return (cleaned or "profile")[:120]


class OpenCodeWorker:
    """Runs a task as a real T3 Code / OpenCode agent on this host.

    The agent is given a dedicated workspace and streams the final reply back
    into the Hivedeck task log.
    """

    def __init__(self, agent_id: str = "", agent_name: str = "", instructions: str = "", tenant_id: str = "", user_id: str = "", model: str = "", parent_task_id: str = "", delegation_token: str = "", spec_skills: Any = None):
        self.parent_task_id = str(parent_task_id or "").strip()
        self.delegation_token = str(delegation_token or "").strip()
        self.enabled = os.getenv("COMMAND_CENTRE_OPENCODE_ENABLED", "true").lower() == "true"
        self.binary = os.getenv("COMMAND_CENTRE_T3_BIN", "/home/ubuntu/.local/bin/t3").strip()
        base = os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip()
        self.model = (str(model or "").strip() or os.getenv("COMMAND_CENTRE_OPENCODE_MODEL", "opencode/iceman-free").strip())
        # Native subagent pipelines legitimately run far longer than 10 min
        # (a single delegated research child took ~13 min); the old 600s cap
        # killed the parent CLI while T3 kept running invisibly. 30 min
        # default, env still overrides.
        self.timeout = int(os.getenv("COMMAND_CENTRE_OPENCODE_TIMEOUT", "1800"))
        self.agent_id = agent_id
        self.agent_name = agent_name or "Hivedeck agent"
        self.instructions = (instructions or "").strip()
        # Skills the agent definition preloads at thread start (OpenClaude
        # frontmatter `skills:` analogue), plus previously invoked skills
        # re-seeded on fresh/rotated threads.
        _seen_skills: set[str] = set()
        self.spec_skills: list[str] = []
        for _s in spec_skills or []:
            _nm = str(_s).strip().lower()
            if _nm and _nm not in _seen_skills:
                _seen_skills.add(_nm)
                self.spec_skills.append(_nm)
        self.tenant_id = str(tenant_id or "").strip()
        self.user_id = str(user_id or "").strip()
        # One directory per profile: a user can never read another profile's
        # files, and a shared default keeps single-user installs working.
        self.workspace = str(
            Path(base)
            / _safe_segment(self.tenant_id or "local")
            / _safe_segment(self.user_id or "shared")
        )
        # T3 threads are per profile too, never one global thread per agent.
        self.thread_key = f"{self.tenant_id or 'local'}|{self.user_id or 'shared'}|{self.agent_id or 'agent'}"

    async def run(self, prompt: str):
        if not self.enabled:
            raise WorkerError("OpenCode worker is disabled")
        import asyncio
        import json
        import subprocess

        try:
            Path(self.workspace).mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(
                subprocess.run,
                [self.binary, "project", "add", self.workspace, "--title", "Hivedeck agents"],
                capture_output=True, text=True, timeout=30,
            )
        except Exception:
            pass

        threads = store.read_json("t3_agent_threads.json", {}) or {}
        thread_id = str(threads.get(self.thread_key, "") or "")
        # Thread rotation = our compaction for OpenCode threads: T3's idle
        # compaction is Claude-only, and provider sessions compact natively,
        # but an ever-growing thread still bloats context. After N sends,
        # start a fresh thread (the skill/instructions prefix re-seeds it, so
        # provider prompt cache stays warm on the stable prefix).
        thread_runs = store.read_json("t3_agent_thread_runs.json", {}) or {}
        run_count = int(thread_runs.get(self.thread_key, 0) or 0) if isinstance(thread_runs, dict) else 0
        if thread_id and run_count >= 25:
            yield f"[thinking] Rotating long-lived T3 thread for {self.agent_name} after {run_count} runs (fresh context)."
            thread_id = ""
            run_count = 0

        def _start_cmd() -> list[str]:
            instruction_block = ""
            if self.instructions:
                # Strip repeated "You are X. Follow these instructions:" header
                # lines (specs often contain the header twice) before seeding.
                stripped = self.instructions.lstrip()
                while True:
                    m = re.match(r"You are [^\n]{0,80}Follow these instructions:\s*\n", stripped)
                    if m and stripped[m.end():].lstrip().lower().startswith("you are"):
                        stripped = stripped[m.end():].lstrip()
                        continue
                    break
                if stripped.lower().startswith(f"you are {self.agent_name.lower()}"):
                    instruction_block = stripped
                else:
                    instruction_block = f"You are {self.agent_name}. Follow these instructions:\n{stripped}"
            # Re-seed spec-preloaded skills plus skills this agent invoked in
            # earlier threads — the fresh-thread analogue of OpenClaude
            # preserving invoked skills across compaction.
            preload_names = list(self.spec_skills) + [
                n for n in load_invoked_skills(self.tenant_id, self.user_id, self.agent_id)
                if n not in self.spec_skills
            ]
            preload_block = _preload_skill_block(self.tenant_id, self.user_id, preload_names) if preload_names else ""
            parts = [p for p in (instruction_block, preload_block) if p]
            seed = "\n\n".join(parts + [f"Task:\n{prompt}"]) if parts else prompt
            return [self.binary, "thread", "start", self.workspace, seed,
                    "--title", self.agent_name, "--wait", "--json",
                    "--provider", "opencode", "--model", self.model]

        # Expose the parent Hivedeck task to spawned agents so delegations made
        # from inside this thread can link back (parent_task_id) instead of
        # appearing as orphan threads.
        env = dict(os.environ)
        if self.parent_task_id:
            env["HIVEDECK_PARENT_TASK_ID"] = self.parent_task_id
        if self.delegation_token:
            env["HIVEDECK_DELEGATION_TOKEN"] = self.delegation_token
            env["HIVEDECK_API_BASE"] = "http://127.0.0.1:8001/api"

        async def _run(cmd: list[str]):
            return await asyncio.to_thread(
                subprocess.run, cmd,
                capture_output=True, text=True, timeout=self.timeout, env=env,
            )

        async def _run_live(cmd: list[str], result_box: dict[str, Any]):
            """Run the blocking T3 CLI while polling stored turn items so the
            dashboard trace updates during the run instead of only at the end.
            The subprocess result lands in result_box (async generators cannot
            return values)."""
            since = await asyncio.to_thread(_max_t3_item_rowid)
            task = asyncio.create_task(_run(cmd))
            seen: set[str] = set()
            while not task.done():
                await asyncio.sleep(3)
                try:
                    fresh, since = await asyncio.to_thread(_read_t3_items_since, since)
                except Exception:
                    fresh = []
                for item in fresh:
                    key = f"{item.get('kind')}|{str(item.get('detail') or '')[:200]}"
                    if key in seen:
                        continue
                    seen.add(key)
                    yield "[trace] " + json.dumps(item, ensure_ascii=False)
            result_box["result"] = await task

        async def _exec(cmd: list[str], result_box: dict[str, Any]):
            async for chunk in _run_live(cmd, result_box):
                yield chunk

        async def _drive(cmd: list[str], box: dict[str, Any]):
            async for chunk in _exec(cmd, box):
                yield chunk

        if thread_id:
            yield f"[thinking] Continuing T3 thread for {self.agent_name} ({thread_id})."
            box: dict[str, Any] = {}
            async for chunk in _drive([self.binary, "thread", "send", thread_id, prompt, "--wait", "--json"], box):
                yield chunk
            result = box.get("result")
            if result.returncode != 0 and "not found" in ((result.stderr or "") + (result.stdout or "")).lower():
                # The stored thread no longer exists in T3; start a fresh one.
                yield f"[thinking] Previous T3 thread is gone; starting a new one for {self.agent_name}..."
                thread_id = ""
                box = {}
                async for chunk in _drive(_start_cmd(), box):
                    yield chunk
                result = box.get("result")
        else:
            yield f"[thinking] Starting a named T3 thread for {self.agent_name}..."
            box = {}
            async for chunk in _drive(_start_cmd(), box):
                yield chunk
            result = box.get("result")

        if result.returncode != 0:
            raise WorkerError((result.stderr or result.stdout or "OpenCode task failed").strip()[:500])
        text = (result.stdout or "").strip()
        try:
            data = json.loads(text)
            reply = data.get("reply") or ""
            new_thread = str(data.get("thread_id") or data.get("id") or data.get("threadId") or "")
        except ValueError:
            reply, new_thread = text, ""
        if new_thread:
            threads[self.thread_key] = new_thread
            store.write_json("t3_agent_threads.json", threads)
        try:
            thread_runs[self.thread_key] = run_count + 1
            store.write_json("t3_agent_thread_runs.json", thread_runs)
        except Exception:
            pass
        # Systematic tracing: read the real T3 turn items (reasoning, commands,
        # tool calls with inputs and outputs) so the UI shows what happened.
        trace_thread = new_thread or thread_id
        # Drain native subagents: the parent CLI can return while delegated
        # children are still running in T3. Keep surfacing their traces (and
        # keep this Hivedeck task "running") until they settle, capped by
        # COMMAND_CENTRE_OPENCODE_DRAIN_TIMEOUT (default 600s).
        if trace_thread:
            try:
                active_subs = await asyncio.to_thread(_t3_active_subagents, trace_thread)
            except Exception:
                active_subs = []
            if active_subs:
                drain_seconds = int(os.getenv("COMMAND_CENTRE_OPENCODE_DRAIN_TIMEOUT", "600"))
                loop = asyncio.get_running_loop()
                drain_deadline = loop.time() + max(0, drain_seconds)
                since = await asyncio.to_thread(_max_t3_item_rowid)
                announced: set[str] = set()
                seen_traces: set[str] = set()
                while loop.time() < drain_deadline:
                    for sub in active_subs:
                        cid = str(sub.get("child_thread_id") or "")
                        if cid and cid not in announced:
                            announced.add(cid)
                            label = str(sub.get("title") or cid[:40])
                            yield f"[thinking] Subagent still running in T3: {label} ({sub.get('status') or 'running'}) — waiting for it to finish."
                    try:
                        fresh, since = await asyncio.to_thread(_read_t3_items_since, since)
                    except Exception:
                        fresh = []
                    for item in fresh:
                        tkey = f"{item.get('kind')}|{str(item.get('detail') or '')[:200]}"
                        if tkey in seen_traces:
                            continue
                        seen_traces.add(tkey)
                        yield "[trace] " + json.dumps(item, ensure_ascii=False)
                    await asyncio.sleep(3)
                    try:
                        active_subs = await asyncio.to_thread(_t3_active_subagents, trace_thread)
                    except Exception:
                        active_subs = []
                    if not active_subs:
                        break
                if active_subs:
                    yield "[thinking] A T3 subagent is still running after the drain window; finishing this task without its final result (it keeps running in T3)."
        if trace_thread:
            try:
                for item in await asyncio.to_thread(_read_t3_items, trace_thread):
                    yield "[trace] " + json.dumps(item, ensure_ascii=False)
            except Exception:
                pass
        if reply:
            yield "[thinking] T3 Code finished; summarizing outcome."
            yield str(reply)[:12000]


# ── Deterministic security auditor (a real, spawned worker) ──
# This worker never narrates a fictional multi-agent conversation. It reads the
# repository on this host and reports only patterns it actually found, with
# file:line evidence. Findings are read-only; fixes require a separate approval.

_SECURITY_SKIP_DIRS = {
    ".git", ".agents", ".t3", "node_modules", "dist", "build", "out",
    "__pycache__", ".venv", "venv", ".next", ".turbo", "coverage",
}
_SECURITY_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".env", ".html", ".toml", ".yml", ".yaml"}

_SECURITY_CHECKS: list[dict[str, Any]] = [
    {
        "id": "SEC-001", "severity": "CRITICAL", "title": "Identity trusted from a client-supplied header",
        "pattern": r"x-hivedeck-user-email", "scope": "backend", "ignore_files": ["auth.py"],
        "ignore_paths": ["/tests/", "test_"],
        "impact": "Any caller can claim another user's email and role, crossing the tenant boundary.",
        "fix": "Verify a signed Clerk session token server-side and derive tenant/role from verified claims, never from raw headers.",
    },
    {
        "id": "SEC-002", "severity": "CRITICAL", "title": "Local loopback requests are promoted to owner",
        "pattern": r"if not email and is_local and not role", "scope": "backend",
        "impact": "Local tooling or an SSRF from localhost receives owner tenant access.",
        "fix": "Remove the implicit owner fallback; require an authenticated token even for loopback calls, gated by an explicit dev-only flag.",
    },
    {
        "id": "SEC-003", "severity": "HIGH", "title": "Task WebSocket has no identity or ownership check",
        "pattern": r'@app\.websocket\("/ws/tasks/', "scope": "backend",
        "verify_ahead": r"_ws_user|authenticated|1008",
        "impact": "Anyone who learns a task id can subscribe to another user's task events and results.",
        "fix": "Accept the Clerk token in the handshake, verify it, and confirm the task's tenant_id/owner_email before subscribing.",
    },
    {
        "id": "SEC-004", "severity": "HIGH", "title": "Agent spawn tool is a no-op receipt",
        "pattern": r'return\s*\{\s*"agent_id"\s*:\s*agent_id,\s*"started"\s*:\s*True\s*\}', "scope": "backend",
        "impact": "A claimed spawn creates nothing, which is how fake agent activity appears in chat.",
        "fix": "Route spawn_agent through a registered launcher that validates the agent id and starts a real worker.",
    },
    {
        "id": "SEC-005", "severity": "HIGH", "title": "Plain-text chat system prompt lacks an honesty constraint",
        "pattern": r"Reply naturally in clear plain text", "scope": "backend",
        "verify_ahead": r"(?i)never claim|verified result",
        "impact": "The local model may claim it performed actions or spawned agents that never ran.",
        "fix": "Add an explicit instruction: never claim an action, tool run, or agent spawn unless a verified result is present; state plainly when a capability is unavailable.",
    },
    {
        "id": "SEC-006", "severity": "HIGH", "title": "Possible hardcoded secret in source",
        "pattern": r'(?im)^\s*[A-Z][A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSPHRASE)\s*=\s*["\'][^"\'\r\n]{8,}["\']',
        "scope": "all",
        "impact": "Committed credentials can be read by anyone with repository access or a built artifact.",
        "fix": "Move the value to a server-side secret store/.env that is gitignored and rotate the exposed credential.",
    },
    {
        "id": "SEC-007", "severity": "HIGH", "title": "Shell execution with shell=True",
        "pattern": r"shell\s*=\s*True", "scope": "backend",
        "impact": "Untrusted input reaching a shell invites command injection and host compromise.",
        "fix": "Pass argument lists with shell=False and validate every argument against an allowlist.",
    },
    {
        "id": "SEC-008", "severity": "MEDIUM", "title": "Browser-exposed environment variable for a credential",
        "pattern": r"VITE_[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)", "scope": "frontend",
        "impact": "VITE_ variables are compiled into the client bundle and are readable by every visitor.",
        "fix": "Keep credentials on the server; expose only a non-secret public id if the browser truly needs one.",
    },
    {
        "id": "SEC-009", "severity": "MEDIUM", "title": "Wildcard CORS with credentials",
        "pattern": r'allow_origins\s*=\s*\[\s*["\']\*', "scope": "backend",
        "impact": "Any origin can send credentialed requests to the API.",
        "fix": "Use an explicit allowlist of trusted origins.",
    },
    {
        "id": "SEC-010", "severity": "MEDIUM", "title": "Project file tools default to a path outside this workspace",
        "pattern": r"C:\\\\projects\\\\", "scope": "backend",
        "impact": "File reads/writes and allowlisted commands may operate on an unintended host directory.",
        "fix": "Require COMMAND_CENTRE_PROJECT_ROOT to be set explicitly, and fail closed when it is missing.",
    },
    {
        "id": "SEC-011", "severity": "HIGH", "title": "No Clerk session verification found",
        "pattern": None, "scope": "all",
        "impact": "There is no verified identity provider backing login, so tenant boundaries rest on unauthenticated client headers.",
        "fix": "Add server-side Clerk token verification (JWKS) to current_user and gate_identity, and map verified claims to tenant_id and role.",
    },
]


class SecurityWorker:
    """Read-only static security auditor.

    Spawning this agent runs a deterministic scan of the local repository. It
    reports only evidence it can point at (file and line) and never claims to
    have fixed anything. This is deliberately not an LLM roleplay: the old
    behaviour invented 'Octo/Scout/Quill' conversations with no agent running.
    """

    def __init__(self) -> None:
        self.enabled = os.getenv("COMMAND_CENTRE_SECURITY_ENABLED", "true").lower() == "true"
        override = os.getenv("COMMAND_CENTRE_PROJECT_ROOT", "").strip()
        self.root = (Path(override) if override else Path(__file__).resolve().parents[2]).resolve()

    def _sources(self) -> list[tuple[Path, str, list[str]]]:
        result: list[tuple[Path, str, list[str]]] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [
                d for d in dirnames
                if d not in _SECURITY_SKIP_DIRS and not d.startswith(".")
            ]
            for name in filenames:
                path = Path(dirpath) / name
                if path.suffix.lower() not in _SECURITY_EXTS:
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                result.append((path, text, text.splitlines()))
        return result

    async def run(self, prompt: str) -> AsyncIterator[str]:
        if not self.enabled:
            raise WorkerError("Security worker is disabled")
        sources = await asyncio.to_thread(self._sources)
        rel = lambda p: p.relative_to(self.root).as_posix()
        yield f"[thinking] Security agent started — scanning {len(sources)} source files under {self.root}."
        yield "READ-ONLY STATIC SCAN · NO CHANGES MADE · NO AGENT ACTION CLAIMED."
        yield ""

        findings: list[str] = []
        for check in _SECURITY_CHECKS:
            pattern = check.get("pattern")
            hits: list[str] = []
            if pattern:
                rx = re.compile(pattern)
                ignored = check.get("ignore_files") or []
                ignored_paths = check.get("ignore_paths") or []
                for path, _text, lines in sources:
                    scope = check.get("scope", "all")
                    if path.name in ignored:
                        continue
                    if any(token in rel(path) for token in ignored_paths):
                        continue
                    if scope == "backend" and "backend" not in rel(path):
                        continue
                    if scope == "frontend" and "frontend" not in rel(path):
                        continue
                    for number, line in enumerate(lines, 1):
                        if not rx.search(line):
                            continue
                        # The scanner's own check definitions are data, not findings.
                        if '"pattern":' in line or '"id": "SEC-' in line:
                            continue
                        # Publishable keys are designed to ship in the browser.
                        if check["id"] == "SEC-008" and "PUBLISHABLE" in line.upper():
                            continue
                        # A URL or a documented placeholder is not a secret.
                        if check["id"] == "SEC-006" and (
                            "://" in line
                            or re.search(r"(?i)(changeme|placeholder|your[-_]|example|<[a-z_]+>)", line)
                        ):
                            continue
                        # A guard right after the hit means the pattern is handled.
                        verify = check.get("verify_ahead")
                        if verify and re.search(verify, "\n".join(lines[number - 1:number + 15])):
                            continue
                        hits.append(f"  - `{rel(path)}:{number}` — {line.strip()[:160]}")
                        if len(hits) >= 3:
                            break
                    if len(hits) >= 3:
                        break
            elif check["id"] == "SEC-011":
                # Clerk gap: verified absence, reported with the files searched.
                mentions = [rel(p) for p, t, _ in sources if re.search(r"(?i)clerk", t)]
                if not mentions:
                    hits.append("  - no Clerk SDK, import, or session verification found in scanned source")
            if not hits:
                continue
            findings.append(
                f"[{check['severity']}] {check['id']} — {check['title']}\n"
                f"  Impact: {check['impact']}\n"
                + "\n".join(hits)
                + f"\n  Fix: {check['fix']}"
            )

        if findings:
            yield f"{len(findings)} finding(s):"
            yield ""
            for item in findings:
                yield item
                yield ""
        else:
            yield "No configured static checks matched this workspace. This is not proof of security — run a manual review."
        yield "Scope: pattern-based checks only. Secrets in .env, runtime behaviour, and infrastructure are not verified here."
        yield "Ask for a fix explicitly before changing any code."
