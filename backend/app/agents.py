import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import AsyncIterator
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
            {"role": "system", "content": "You are the user's direct local chat assistant. Reply naturally in clear plain text. Do not return JSON unless the user explicitly asks for JSON."},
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
            "where thread_id=? and type in ('reasoning','command_execution','dynamic_tool') "
            "order by ordinal desc limit ?",
            (thread_id, limit),
        ).fetchall()
    finally:
        con.close()
    items: list[dict[str, Any]] = []
    for typ, status, payload in reversed(rows):
        try:
            p = json.loads(payload)
        except Exception:
            continue
        if typ == "reasoning":
            text = str(p.get("text") or "").strip()
            if text:
                items.append({"kind": "reasoning", "title": "Reasoning", "detail": text[:1800]})
        elif typ == "command_execution":
            cmd = str(p.get("input") or "").strip()
            output = str(p.get("output") or "").strip()
            if cmd:
                detail = f"$ {cmd}" + (f"\n\n{output}" if output else "")
                items.append({"kind": "tool", "title": f"Command: {cmd[:60]}", "detail": detail[:2200]})
        elif typ == "dynamic_tool":
            name = str(p.get("toolName") or "tool")
            args = p.get("input")
            output = p.get("output")
            detail = json.dumps(args, ensure_ascii=False)[:1200] if args is not None else ""
            if output:
                detail += "\n\nOutput:\n" + str(output)[:800]
            items.append({"kind": "tool", "title": name, "detail": detail.strip()[:2000]})
    return items


class OpenCodeWorker:
    """Runs a task as a real T3 Code / OpenCode agent on this host.

    The agent is given a dedicated workspace and streams the final reply back
    into the Hivedeck task log.
    """

    def __init__(self, agent_id: str = "", agent_name: str = "", instructions: str = ""):
        self.enabled = os.getenv("COMMAND_CENTRE_OPENCODE_ENABLED", "true").lower() == "true"
        self.binary = os.getenv("COMMAND_CENTRE_T3_BIN", "/home/ubuntu/.local/bin/t3").strip()
        self.workspace = os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip()
        self.model = os.getenv("COMMAND_CENTRE_OPENCODE_MODEL", "opencode/iceman-free").strip()
        self.timeout = int(os.getenv("COMMAND_CENTRE_OPENCODE_TIMEOUT", "600"))
        self.agent_id = agent_id
        self.agent_name = agent_name or "Hivedeck agent"
        self.instructions = (instructions or "").strip()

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
        thread_id = str(threads.get(self.agent_id, "") or "") if self.agent_id else ""

        def _start_cmd() -> list[str]:
            seed = prompt
            if self.instructions:
                seed = f"You are {self.agent_name}. Follow these instructions:\n{self.instructions}\n\nTask:\n{prompt}"
            return [self.binary, "thread", "start", self.workspace, seed,
                    "--title", self.agent_name, "--wait", "--json",
                    "--provider", "opencode", "--model", self.model]

        async def _run(cmd: list[str]):
            return await asyncio.to_thread(
                subprocess.run, cmd,
                capture_output=True, text=True, timeout=self.timeout,
            )

        if thread_id:
            yield f"[thinking] Continuing T3 thread for {self.agent_name} ({thread_id})."
            result = await _run([self.binary, "thread", "send", thread_id, prompt, "--wait", "--json"])
            if result.returncode != 0 and "not found" in ((result.stderr or "") + (result.stdout or "")).lower():
                # The stored thread no longer exists in T3; start a fresh one.
                yield f"[thinking] Previous T3 thread is gone; starting a new one for {self.agent_name}..."
                thread_id = ""
                result = await _run(_start_cmd())
        else:
            yield f"[thinking] Starting a named T3 thread for {self.agent_name}..."
            result = await _run(_start_cmd())

        if result.returncode != 0:
            raise WorkerError((result.stderr or result.stdout or "OpenCode task failed").strip()[:500])
        text = (result.stdout or "").strip()
        try:
            data = json.loads(text)
            reply = data.get("reply") or ""
            new_thread = str(data.get("thread_id") or data.get("id") or data.get("threadId") or "")
        except ValueError:
            reply, new_thread = text, ""
        if new_thread and self.agent_id:
            threads[self.agent_id] = new_thread
            store.write_json("t3_agent_threads.json", threads)
        # Systematic tracing: read the real T3 turn items (reasoning, commands,
        # tool calls with inputs and outputs) so the UI shows what happened.
        trace_thread = new_thread or thread_id
        if trace_thread:
            try:
                for item in await asyncio.to_thread(_read_t3_items, trace_thread):
                    yield "[trace] " + json.dumps(item, ensure_ascii=False)
            except Exception:
                pass
        if reply:
            yield "[thinking] T3 Code finished; summarizing outcome."
            yield str(reply)[:12000]
