"""OpenClaw desktop execution boundary.

OpenClaw (https://openclaw.ai) replaces Windows-Use as the machine-level agent.
This backend never imports OpenClaw; it drives the installed CLI in headless mode:

    openclaw agent exec --json --model <provider/model> --timeout <s> --state-dir <dir> "<request>"

The CLI returns a JSON envelope with ``ok``, ``status``, ``final`` and ``error``.
Provider failures (quota, unknown model, auth) come back inside the envelope, so the
result is always inspected instead of trusting the process exit code.
"""
import asyncio
import json
import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from .errors import WorkerError

logger = logging.getLogger(__name__)

_root_setting = os.getenv("COMMAND_CENTRE_PROJECT_ROOT", r"C:\projects\chill.ai")
ROOT = Path(_root_setting).resolve()

DEFAULT_MODEL = "openrouter/nvidia/nemotron-3.5-lightning:free"


def enabled() -> bool:
    value = os.getenv("COMMAND_CENTRE_OPENCLAW_ENABLED", "true").strip().lower()
    if value not in {"1", "true", "yes", "on"}:
        return False
    return _cli() is not None


def _cli() -> str | None:
    configured = os.getenv("COMMAND_CENTRE_OPENCLAW_COMMAND", "").strip().strip('"')
    if configured:
        return configured if Path(configured).exists() or shutil.which(configured) else None
    for name in ("openclaw.cmd", "openclaw.exe", "openclaw.ps1", "openclaw"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _models() -> list[str]:
    primary = os.getenv("COMMAND_CENTRE_OPENCLAW_MODEL", "").strip() or DEFAULT_MODEL
    models = [primary]
    for entry in os.getenv("COMMAND_CENTRE_OPENCLAW_FALLBACK_MODELS", "").split(","):
        name = entry.strip()
        if name and name not in models:
            models.append(name)
    return models


def _timeout() -> float:
    try:
        return max(30.0, float(os.getenv("COMMAND_CENTRE_OPENCLAW_TASK_TIMEOUT", "300")))
    except ValueError:
        return 300.0


_QUICK_TASK_TERMS = (
    "open", "launch", "start", "run", "clock", "timer", "alarm", "camera",
    "browser", "store", "mail", "settings", "notepad", "calculator", "app",
)
_COMPLEX_TASK_TERMS = (
    "and search", "and type", "and click", "and find", "and write", "and enter",
    "and go to", "and navigate", "and browse", "then ", "after that", "multiple",
    "step by step", "download", "install", "configure",
)


def _task_timeout(request: str) -> float:
    base = _timeout()
    lowered = " ".join(request.lower().split())
    if any(term in lowered for term in _QUICK_TASK_TERMS) and not any(term in lowered for term in _COMPLEX_TASK_TERMS):
        # Simple/app-launch tasks (including "open X and set timer") should be fast.
        try:
            quick = float(os.getenv("COMMAND_CENTRE_OPENCLAW_QUICK_TASK_TIMEOUT", "120"))
        except ValueError:
            quick = 120.0
        return max(30.0, min(base, quick))
    return base


def _prepare_request(request: str) -> str:
    lowered = " ".join(request.lower().split())
    if any(term in lowered for term in _QUICK_TASK_TERMS) and not any(term in lowered for term in _COMPLEX_TASK_TERMS):
        prefix = (
            "Execute this quickly and directly. Prefer the fastest reliable method "
            "(shell/PowerShell commands and known Windows URIs like ms-clock:, "
            "microsoft.windows.camera:, ms-settings:, ms-windows-store:, about:blank) "
            "over slow UI exploration when possible. Verify the result and finish.\n\n"
            "Task: "
        )
        if not request.lstrip().lower().startswith("execute this quickly"):
            return prefix + request
    return request


def _state_root() -> Path:
    configured = os.getenv("COMMAND_CENTRE_OPENCLAW_STATE_DIR", "").strip()
    path = Path(configured) if configured else ROOT / ".run" / "openclaw-agent"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _envelope(text: str) -> dict[str, Any] | None:
    """Return the last JSON object in the output that looks like an agent envelope."""
    decoder = json.JSONDecoder()
    found: dict[str, Any] | None = None
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except ValueError:
            continue
        if isinstance(value, dict) and "final" in value:
            found = value
    return found


def _short(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else f"{text[:limit]}..."


def _thinking() -> str:
    return os.getenv("COMMAND_CENTRE_OPENCLAW_THINKING", "").strip()


def _command(
    cli: str, model: str, timeout: float, state_dir: Path, request: str, thinking: str = ""
) -> list[str]:
    args = [
        "agent",
        "exec",
        "--json",
        "--model",
        model,
        "--timeout",
        str(int(timeout)),
        "--state-dir",
        str(state_dir),
    ]
    if thinking:
        args.extend(["--thinking", thinking])
    args.append(request)
    if cli.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", cli, *args]
    return [cli, *args]


async def _terminate_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    pid = process.pid
    try:
        process.kill()
    except ProcessLookupError:
        pass
    except Exception:
        pass
    if os.name == "nt" and pid:
        # Kill the full tree (cmd -> node -> children) so "Stop" actually stops work.
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/PID",
                str(pid),
                "/T",
                "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await killer.wait()
        except Exception:
            pass
    try:
        await process.wait()
    except Exception:
        pass


async def _exec_once(
    cli: str, model: str, timeout: float, request: str, thinking: str = ""
) -> dict[str, Any]:
    run_dir = _state_root() / uuid.uuid4().hex[:12]
    run_dir.mkdir(parents=True, exist_ok=True)
    process = await asyncio.create_subprocess_exec(
        *_command(cli, model, timeout, run_dir, request, thinking),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=str(ROOT),
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=timeout + 45)
        text = output.decode("utf-8", errors="replace")
        envelope = _envelope(text)
        if envelope is None:
            raise WorkerError(f"OpenClaw returned no result envelope: {_short(text[-400:], 300)}")
        return envelope
    except asyncio.TimeoutError:
        await _terminate_process(process)
        raise
    except asyncio.CancelledError:
        await _terminate_process(process)
        raise
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def _error_message(envelope: dict[str, Any]) -> str:
    error = envelope.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or "")
    return str(error or "")


async def run_openclaw_task(request: str) -> dict[str, Any]:
    """Run one task through OpenClaw's agent loop."""
    if os.getenv("COMMAND_CENTRE_OPENCLAW_ENABLED", "true").lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        raise WorkerError("OpenClaw is disabled in .env.")
    cli = _cli()
    if cli is None:
        raise WorkerError(
            "OpenClaw is not installed. Run: powershell -c \"irm https://openclaw.ai/install.ps1 | iex\""
        )

    effective_request = _prepare_request(request)
    timeout = _task_timeout(effective_request)
    thinking = _thinking()
    failures: list[str] = []
    for model in _models():
        try:
            logger.info("OpenClaw attempting model=%s timeout=%ss", model, int(timeout))
            envelope = await _exec_once(cli, model, timeout, effective_request, thinking)
            rejected_thinking = "thinking level" in _error_message(envelope).lower()
            if rejected_thinking and thinking != "high":
                # Gemini only accepts explicit, model-specific thinking levels.
                logger.info("Model %s rejected the default thinking level; retrying with high", model)
                envelope = await _exec_once(cli, model, timeout, effective_request, "high")
        except asyncio.CancelledError:
            logger.info("OpenClaw task cancelled (model=%s)", model)
            raise
        except asyncio.TimeoutError:
            failures.append(f"{model}: no result after {int(timeout)}s")
            continue
        except WorkerError as exc:
            failures.append(f"{model}: {_short(exc, 200)}")
            continue
        except Exception as exc:  # pragma: no cover - transport or CLI failure
            logger.exception("OpenClaw failed with model=%s", model)
            failures.append(f"{model}: unexpected error ({_short(exc, 160)})")
            continue

        final = str(envelope.get("final") or "").strip()
        if final and envelope.get("ok") is not False:
            return {
                "completed": True,
                "summary": final[:2000],
                "engine": "openclaw",
                "provider": str(envelope.get("provider") or model.split("/")[0]),
                "model": str(envelope.get("model") or model),
            }
        message = _error_message(envelope)
        failures.append(f"{model}: {_short(message or final or envelope.get('status') or 'no result')}")
        if final:
            # The run produced text but flagged a problem; still prefer reporting it.
            logger.warning("OpenClaw model=%s finished with error: %s", model, failures[-1])

    detail = "; ".join(failures) or "no model configured"
    for failure in failures:
        logger.warning("OpenClaw model failure: %s", failure)
    raise WorkerError(f"OpenClaw could not complete the task. Model results: {detail}")


def status() -> dict[str, Any]:
    return {
        "enabled": enabled(),
        "command": _cli(),
        "model": _models()[0],
        "fallback_models": _models()[1:],
        "task_timeout": _timeout(),
        "state_dir": str(_state_root()),
    }
