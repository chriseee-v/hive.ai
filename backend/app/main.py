import asyncio
import hmac
import ipaddress
import json
import logging
import os
import time
import uuid
import urllib.error
import re
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any


def _load_project_env() -> None:
    """Load simple project .env values for direct Uvicorn starts as well as the launcher."""
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ[key] = value


_load_project_env()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# Keep the live terminal readable: third-party libraries are very chatty at INFO.
for _noisy_logger in (
    "cognee",
    "fastembed",
    "LiteLLM",
    "litellm",
    "chromadb",
    "httpx",
    "httpx2",
    "httpcore",
    "urllib3",
    "comtypes",
    "openai._base_client",
):
    logging.getLogger(_noisy_logger).setLevel(logging.WARNING)

if os.name == "nt" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Body, Header, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .agents import CodexWorker, DemoWorker, HandySTT, HybridWorker, LangSearchWorker, OllamaWorker, OpenCodeWorker, ProxyWorker, SecurityWorker, WorkerError, _load_skill_content, _rotate_t3_thread, _t3_canonical_thread_id, _t3_final_reply, _t3_skills_list, _t3_thread_lineage, _t3_thread_timeline, _t3_thread_timeline_for_agent, _t3_thread_workspace, _t3_threads_by_title, _t3_threads_list, handy_stt, record_invoked_skills
from .models import Agent, AgentState, ApprovalDecision, Event, Task, TaskCreate
from .orchestrator import LocalOrchestrator, OllamaClient, is_coding_request, is_docker_request, is_security_request, is_web_request, is_windows_request
from .local_tools import ToolProposal, catalog as local_tool_catalog, execute as execute_local_tool, requires_approval, requires_major_deletion_approval
from .memory import context_for, ensure_procedural_seed, learn_procedure_from_success, recall_procedural, remember_task_outcome, should_recall_context, should_recall_procedural, status as memory_status
from .openclaw_agent import status as openclaw_status
from .t3_integration import pairing_url as t3_pairing_url, status as t3_status
from . import t3_telemetry
from . import machine_control
from . import window_control
from . import uia_control
from . import work
from . import payments
from . import spending
from . import hours
from . import devices
from . import ps5
from . import review_inbox
from . import servers
from . import audit
from . import blueprints
from . import input_control
from . import remote_pairing
from . import compute_providers
from . import fan_control
from . import sessions
from . import changes
from . import second_brain
from . import brain_vector
from . import brain_mcp
from . import brain_schema
from . import task_persistence
from . import network_status
from . import workspace_items
from . import windows_audio
from . import music
from . import github_repos
from . import workspace as workspace_ctx
from . import task_logs
from . import mail_provider
from . import share
from . import store
from . import cloud_db
from . import service_catalog
from . import snapclient_control
from . import lights
from . import voice_commands
from . import voice_brain
from . import voice_tts
from . import github_stars
from . import browser_control
from . import voice_stt
from . import auth


# Agent registry: OpenCode (T3 Code) is the sole execution provider; the
# agents are Sentinel (security, system) plus built agents such as the
# Orchestrator. The legacy codex/ollama/proxy/hybrid/langsearch/demo system
# agents were removed — they must not exist as selectable agents.
agents = {
    "opencode": Agent(id="opencode", name="OpenCode (T3 Code)", kind="opencode", description="Real T3 Code / OpenCode provider on this host", state=AgentState.idle),
    "security": Agent(id="security", name="Sentinel (Security)", kind="security", description="Read-only static security audit with file:line evidence", state=AgentState.idle, requires_approval=False),
}
DECK_TABS = [
    "Swarm", "Hardware", "Containers", "Logs", "Map", "Work", "Hours", "Money",
    "Devices", "PlayStation", "Inbox", "Servers", "Audit", "Changes", "Review",
    "Blueprints", "Music", "Chat", "Lights", "Repos", "Connect", "Automations", "Compute", "TestTabs",
]
PUBLIC_AGENT_IDS = {"opencode", "security"}
tasks: dict[str, Task] = {}
swarm_paused = False
subscribers: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)
global_event_subscribers: set[asyncio.Queue[tuple[int, str]]] = set()
global_event_history: deque[tuple[int, str]] = deque(maxlen=1000)
global_event_sequence = 0
tool_proposals: dict[str, ToolProposal] = {}
running_jobs: dict[str, asyncio.Task[Any]] = {}
# Short-lived, one-use grants for browser WebSockets. A browser cannot set an
# Authorization header on a WebSocket handshake, so the authenticated HTTP
# layer issues these instead and the handshake consumes them.
_ws_tickets: dict[str, dict[str, Any]] = {}
_WS_TICKET_TTL = 60
# One-task delegation tickets: spawned agents run in a shell with no Clerk
# session, so execute() mints a short-lived ticket bound to the parent task's
# tenant/user and hands it to the worker env. Without this, delegations from
# inside an agent thread loop forever on 401s.
_delegation_tickets: dict[str, dict[str, Any]] = {}
_DELEGATION_TTL = 3600


def _mint_delegation_ticket(task: Task) -> str:
    token = uuid.uuid4().hex
    _delegation_tickets[token] = {
        "tenant_id": task.tenant_id,
        "email": task.owner_email,
        "is_owner": task.tenant_id == OWNER_EMAIL,
        "parent_task_id": task.id,
        "exp": time.time() + _DELEGATION_TTL,
    }
    return token


def _delegation_principal(token: str) -> dict[str, Any] | None:
    record = _delegation_tickets.get(token)
    if not record:
        return None
    if time.time() > float(record.get("exp") or 0):
        _delegation_tickets.pop(token, None)
        return None
    return {
        "email": str(record.get("email") or ""),
        "role": "owner" if record.get("is_owner") else "user",
        "is_owner": bool(record.get("is_owner")),
        "tenant_id": str(record.get("tenant_id") or ""),
        "is_local": True,
        "authenticated": True,
        "source": "delegation-ticket",
        "user_id": str(record.get("email") or ""),
    }
logger = logging.getLogger(__name__)
logging.getLogger().addHandler(cloud_db.LogHandler())
cloud_db.start_shipper()
task_logs_store = task_logs.TaskLogStore()


def windows_auto_approve() -> bool:
    value = os.getenv("COMMAND_CENTRE_WINDOWS_AUTO_APPROVE", "false")
    return value.lower() in {
        "1", "true", "yes", "on"
    }


OWNER_EMAIL = auth.OWNER_EMAIL


def _paired_identity(cookies: Any, headers: Any) -> dict | None:
    """Identity from a paired-device token, bound to the user who approved it.

    The token is server-issued and revocable. It is never promoted to owner by
    itself: the bound identity decides, and an unbound legacy token yields no
    identity at all (report F-04).
    """
    cookie = ""
    if hasattr(cookies, "get"):
        cookie = cookies.get("command_centre_remote_token") or ""
    bearer = str((headers.get("authorization") if hasattr(headers, "get") else "") or "")
    supplied = bearer[7:].strip() if bearer.lower().startswith("bearer ") else ""
    record = remote_pairing.token_record(supplied or cookie)
    if not record:
        return None
    tenant = str(record.get("tenant_id") or "").strip()
    email = str(record.get("user_email") or "").strip().lower()
    if not tenant:
        # Pre-binding token: still usable for paired access checks, but it
        # grants no identity until the device pairs again.
        return None
    is_owner = bool(email) and email == OWNER_EMAIL
    return {
        "email": email, "role": "owner" if is_owner else "user", "is_owner": is_owner,
        "tenant_id": tenant, "is_local": False, "authenticated": True,
        "source": "paired-device", "user_id": str(record.get("user_id") or tenant),
    }


def current_user(request: Request) -> dict:
    """Resolve an authenticated principal. Never trusts raw client identity headers.

    Identity is verified from a Clerk JWT, a trusted gateway token, or (until
    Clerk is configured) a validated Supabase session. Loopback callers without
    any credentials keep the historical local-dev owner context; remote
    callers with no verified identity are returned as unauthenticated.
    """
    is_local = (request.client.host if request.client else "") in auth.TRUSTED_PROXY_IPS
    principal = auth.principal_from_request(request)
    if principal:
        result = principal.as_dict()
        result["is_local"] = is_local
        return result
    paired = _paired_identity(request.cookies, request.headers)
    if paired:
        return paired
    # Delegation ticket (spawned-agent shell calls over loopback only).
    if is_local:
        authz = str(request.headers.get("authorization") or "")
        if authz.lower().startswith("bearer "):
            delegated = _delegation_principal(authz[7:].strip())
            if delegated:
                return delegated
    # Local-dev owner fallback: never in production, never once Clerk is on.
    if is_local and not auth.clerk_enabled() and not _production:
        return {
            "email": OWNER_EMAIL,
            "role": "owner",
            "is_owner": True,
            "tenant_id": OWNER_EMAIL,
            "is_local": True,
            "authenticated": True,
            "source": "local-dev",
        }
    return {
        "email": "",
        "role": "",
        "is_owner": False,
        "tenant_id": "",
        "is_local": is_local,
        "authenticated": False,
        "source": "anonymous",
    }


def _cookie_secure() -> bool:
    """Mark cookies Secure whenever the browser-facing origin is HTTPS.

    Leave it off for plain-HTTP LAN development or the browser silently drops
    the cookie (FASTAPI-SESS-001).
    """
    value = os.getenv("HIVEDECK_COOKIE_SECURE", "").strip()
    if value:
        return value.lower() in {"1", "true", "yes", "on"}
    public = os.getenv("HIVEDECK_PUBLIC_URL", "").strip()
    if public:
        return public.lower().startswith("https://")
    # deck.hivedeck.online is HTTPS; local development is not.
    return _production


def require_owner(request: Request) -> None:
    principal = auth.principal_from_request(request)
    if principal:
        if principal.is_owner:
            return
        raise HTTPException(403, "Owner access required")
    client = request.client.host if request.client else ""
    if client in auth.TRUSTED_PROXY_IPS and not auth.clerk_enabled() and not _production:
        return
    raise HTTPException(403, "Owner access required")


def remote_access_authorized(authorization: str | None, access_token: str | None, cookie_token: str | None = None) -> bool:
    """Paired-device access only. The old shared env token is no longer
    accepted: every device must hold its own bound, revocable pairing token."""
    supplied = (access_token or "").strip()
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not supplied:
        supplied = (cookie_token or "").strip()
    return bool(supplied) and remote_pairing.valid_token(supplied)


async def publish(event: Event) -> None:
    global global_event_sequence
    message = event.model_dump_json()
    global_event_sequence += 1
    global_event_history.append((global_event_sequence, message))
    try:
        task_logs_store.record(event.model_dump())
    except Exception:
        pass
    try:
        snap = event.payload.get("snapshot") if isinstance(event.payload, dict) else None
        if isinstance(snap, dict) and snap.get("id"):
            await asyncio.to_thread(task_persistence.save_task, snap)
    except Exception:
        pass
    try:
        await asyncio.to_thread(audit.append, global_event_sequence, event.type, event.task_id, event.payload)
    except Exception as exc:
        logger.warning("audit append failed: %s", exc)
    for queue in list(subscribers[event.task_id]):
        await queue.put(message)
    for queue in list(global_event_subscribers):
        try:
            queue.put_nowait((global_event_sequence, message))
        except asyncio.QueueFull:
            # A slow dashboard must not block task execution. The next event
            # will cause it to resynchronize from the bounded history.
            pass


def launch_job(task_id: str, coroutine: Any) -> asyncio.Task[Any]:
    job = asyncio.create_task(coroutine)
    running_jobs[task_id] = job
    job.add_done_callback(lambda _: running_jobs.pop(task_id, None))
    return job


def snapshot(task: Task) -> dict:
    return task.model_dump(mode="json")


async def prepare_task(task_id: str, requested_agent: str, context: str = "") -> None:
    """Plan in the background so the dashboard can show routing immediately."""
    task = tasks[task_id]
    if task.status == "cancelled":
        return
    router_name = LocalOrchestrator().engine_name
    logger.info("[%s] routing started: %s", task_id, task.prompt[:120])
    # An agent chosen explicitly in the playground must run directly. It must
    # never be re-routed to a Windows/desktop worker by intent heuristics.
    if requested_agent and requested_agent not in {"auto", "router"} and requested_agent in agents:
        chosen = agents[requested_agent]
        spec = _AGENT_SPECS.get(requested_agent, {}) or {}
        task.agent_id = requested_agent
        task.mode = "local" if spec.get("provider") in {"ollama", "opencode"} else "cloud"
        task.reason = f"Running the selected agent ({chosen.name}) directly."
        task.plan = ["Prepare the agent context", "Run the agent", "Return the result"]
        task.status = "queued"
        await publish(Event(type="task.route_selected", task_id=task_id, payload={
            "text": f"Selected {chosen.name}. Running directly.", "agent": chosen.name, "snapshot": snapshot(task),
        }))
        launch_job(task_id, execute(task_id))
        return
    # Security work always goes to the registered security agent, never to a
    # chat model that could narrate a fake agent conversation.
    if is_security_request(task.prompt) and "security" in agents:
        task.agent_id = "security"
        task.mode = "local"
        task.reason = "Running the registered security agent (read-only audit)."
        task.plan = ["Scan the workspace", "Collect evidence", "Report findings"]
        task.status = "queued"
        await publish(Event(type="task.route_selected", task_id=task_id, payload={
            "text": "Selected Sentinel (Security). Running a real read-only audit.", "agent": "Sentinel (Security)", "snapshot": snapshot(task),
        }))
        launch_job(task_id, execute(task_id))
        return
    try:
        await publish(Event(type="task.routing", task_id=task_id, payload={
            "text": f"{router_name} is selecting the execution path.", "snapshot": snapshot(task),
        }))
        route, proposal_data = await LocalOrchestrator().decide(task.prompt, context)
        logger.info("[%s] route decided: agent=%s mode=%s tool=%s", task_id, route.agent_id, route.mode, (proposal_data or {}).get("tool"))
        if proposal_data:
            proposal = ToolProposal.model_validate(proposal_data)
            spec = next((item for item in local_tool_catalog() if item["name"] == proposal.tool), None)
            if spec is None:
                raise WorkerError("The selected tool is no longer registered")
            task.agent_id = "opencode"
            task.mode = "windows_desktop" if proposal.tool == "openclaw_task" else "local_tool"
            task.reason = route.reason
            task.plan = route.plan or [f"Prepare {proposal.tool}", "Run the local action", "Verify the result"]
            task.tool_proposal = proposal.model_dump()
            if proposal.tool == "openclaw_task":
                hints: list[str] = []
                if should_recall_context(task.prompt):
                    remembered = await context_for(task.prompt)
                    if remembered:
                        hints.append(remembered)
                if should_recall_procedural(task.prompt):
                    try:
                        proc = await recall_procedural(task.prompt, limit=3)
                    except Exception:
                        proc = []
                    if proc:
                        lines = ["Quick how-to knowledge (prefer these direct methods when relevant):"]
                        lines.extend(f"- {item['content']}" for item in proc)
                        hints.append("\n".join(lines))
                try:
                    brain_ctx = await asyncio.to_thread(second_brain.context_for, task.prompt, task.tenant_id, 6)
                except Exception:
                    brain_ctx = ""
                if brain_ctx:
                    hints.append(brain_ctx)
                if hints:
                    proposal.arguments["request"] = task.prompt + "\n\n" + "\n\n".join(hints)
                    task.tool_proposal = proposal.model_dump()
                    logger.info("[%s] attached memory/procedural/brain hints to desktop task", task_id)
            task.approval_required = requires_approval(proposal)
            task.status = "awaiting_approval" if task.approval_required else "running"
            execution_agent = "Windows background agent" if proposal.tool == "open_windows_path" else "Windows desktop agent"
            await publish(Event(type="task.route_selected", task_id=task_id, payload={
                "text": f"Selected {execution_agent}. {task.reason}", "agent": execution_agent, "snapshot": snapshot(task),
            }))
            if task.approval_required:
                logger.info("[%s] waiting for dashboard approval: tool=%s", task_id, proposal.tool)
                await publish(Event(type="task.awaiting_approval", task_id=task_id, payload={
                    "text": "Windows desktop agent is ready. Review the requested action before it controls the desktop.", "snapshot": snapshot(task),
                }))
                return
            await publish(Event(type="task.started", task_id=task_id, payload={
                "text": "No major deletion detected; starting the local desktop worker.",
                "agent": execution_agent, "snapshot": snapshot(task),
            }))
            if task.status == "cancelled":
                return
            result = await execute_local_tool(proposal)
            task.status = "completed"
            task.result = result if isinstance(result, str) else json.dumps(result)
            await publish(Event(type="task.completed", task_id=task_id, payload={"result": task.result, "snapshot": snapshot(task)}))
            logger.info("[%s] completed local tool: %s", task_id, proposal.tool)
            asyncio.create_task(remember_task_outcome(task.prompt, task.result))
            if proposal.tool == "openclaw_task":
                asyncio.create_task(learn_procedure_from_success(task.prompt, task.result, tool=proposal.tool))
            return

        if requested_agent == "opencode":
            route.agent_id = "opencode"
            route.mode = "local"
            route.reason = "Using OpenCode (T3 Code) from the command composer."
        elif requested_agent and requested_agent not in {"auto", "router"} and requested_agent in agents:
            # Explicit agent chosen in the Agent Playground: run it directly.
            route.agent_id = requested_agent
            built = _AGENT_SPECS.get(requested_agent, {})
            route.mode = "local" if built.get("kind") in {"ollama", "opencode"} else "cloud"
            route.reason = f"Using the selected agent ({agents[requested_agent].name})."
        if route.agent_id not in agents:
            raise WorkerError(f"The router selected an unavailable agent: {route.agent_id}")
        task.agent_id, task.mode, task.reason, task.plan = route.agent_id, route.mode, route.reason, route.plan
        agent = agents[task.agent_id]
        task.approval_required = requires_major_deletion_approval(task.prompt)
        task.status = "awaiting_approval" if task.approval_required else "queued"
        await publish(Event(type="task.route_selected", task_id=task_id, payload={
            "text": f"Selected {agent.name}. {task.reason}", "agent": agent.name, "snapshot": snapshot(task),
        }))
        if task.approval_required:
            await publish(Event(type="task.awaiting_approval", task_id=task_id, payload={"text": f"{agent.name} is ready after approval.", "snapshot": snapshot(task)}))
        else:
            launch_job(task_id, execute(task_id))
    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = "Stopped by the user."
        await publish(Event(type="task.cancelled", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))
        raise
    except (WorkerError, ValueError, TypeError, TimeoutError) as exc:
        logger.error("[%s] routing failed: %s", task_id, exc)
        task.status = "failed"
        task.error = f"Routing failed: {exc}"
        await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))
    except Exception as exc:
        # Never leave the dashboard in a permanent working state when a
        # provider, websocket, or unexpected worker error escapes the normal
        # error classes.
        logger.exception("[%s] unexpected routing failure", task_id)
        task.status = "failed"
        task.error = f"Routing failed unexpectedly: {exc or type(exc).__name__}"
        await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))


def _opencode_system_note(task: Any, delegation_ticket: str) -> str:
    """Stable per-task system note for OpenCode-kind workers.

    Stable prefix by design (same wording every task, so the provider prompt
    cache stays warm): direct-first behaviour, a compact capability manifest
    so agents stop burning steps on catalog searches for known features, the
    deck-browser workflow, and the delegation mechanics. Volatile context
    (brain hits, skills, roster) deliberately stays OUT of this note.
    """
    return (
        f"\n\n[system] Your Hivedeck task id is {task.id}. "
        "Work directly first: if the task is simple or you can do it yourself "
        "with tools you already have (answer a question, open/show a URL, a "
        "single API/shell action), just do it and finish — do NOT list agents, "
        "query the brain, or delegate for trivial/direct tasks. "
        "Capabilities you already have — use them directly, do not search the "
        "tool catalog for these: hivedeck_api (any Hivedeck REST endpoint: "
        "music, lights, PS5, tasks, machines, brain, browser), "
        "hivedeck_music_play / pause / next / volume, hivedeck_lights, "
        "hivedeck_ps5_status / hivedeck_ps5_action, hivedeck_tasks_list, "
        "hivedeck_machines, hivedeck_shell (run a command on the user's "
        "machine), windows_mcp_task (act on the user's Windows desktop GUI). "
        "Only search the catalog when unsure a capability exists. "
        "For substantial multi-step work: FIRST query the brain "
        "(MCP hivedeck_brain_query) for similar past work and reuse proven "
        "approaches, and PREFER the hivedeck MCP tools above. "
        "To spawn subagents, use T3's native delegate_task tool (search the "
        "catalog for it): children run as linked subagent threads under this "
        "thread, visible in T3 lineage. Keep the same model as this thread "
        "when delegating so the child shares the prompt cache (fork). "
        "Discover Hivedeck agents with the hivedeck_agents MCP tool only when "
        "you actually need a specialist — there is no roster in this prompt. "
        "The tools.browser.* tools are NOT attached in this headless Hivedeck "
        "thread and always fail with [browser.not_attached] — never try them. "
        "Deck browser workflow (via hivedeck_api): FIRST GET /desktop-browser/status. "
        "If connected:true, the user's Hivedeck desktop app browser is available — use it: "
        "POST /desktop-browser/open {\"url\": \"https://...\"} (shows in the app's browser pane), "
        "POST /desktop-browser/inspect {\"selector\": \"body\"} to read the page structure, "
        "POST /desktop-browser/click {\"selector\": \"...\"} or {\"text\": \"...\"}, "
        "POST /desktop-browser/type {\"text\": \"...\", \"press_enter\": true}, "
        "POST /desktop-browser/navigate {\"url\": \"...\"}, GET /desktop-browser/state, and "
        "GET /desktop-browser/screenshot to see the result. "
        "If not connected, fall back to the EC2 Playwright session: POST /browser/session/start "
        "{\"url\": \"https://...\"} starts/reuses it (shown in the Swarm Browser pane); then "
        "POST /browser/session/{id}/inspect {\"selector\": \"body\"}, "
        "POST /browser/session/{id}/click {\"selector\": \"...\"} or {\"text\": \"...\"}, "
        "POST /browser/session/{id}/type {\"text\": \"...\", \"press_enter\": true}, "
        "POST /browser/session/{id}/navigate {\"url\": \"...\"}, and "
        "GET /browser/session/{id}/screenshot to see the result. Opening a page "
        "is a means, not the goal: if the user asked to watch, search, play, or "
        "find something, KEEP GOING (inspect → click/type → inspect/screenshot "
        "to verify) until it is done or genuinely blocked, and report what you "
        "did on the page — not just that it opened. To act on the user's own "
        "PC/browser instead, use windows_mcp_task or hivedeck_shell. "
        "For direct backend API calls from your shell use "
        "http://127.0.0.1:8001/api/... with header "
        f"\"Authorization: Bearer {delegation_ticket}\" "
        "(do NOT use hub port 8787 or look for passwords/tokens on disk; "
        "shell env vars from the launcher do not reach your shell). "
        "If you delegate by POSTing /api/orchestrate, include \"parent_task_id\": "
        f"\"{task.id}\" in the body so the spawned agent links back to this thread. "
        "Delegating is not finishing: after delegating, poll "
        "GET /api/tasks/{child_id} every ~10s until the child completes "
        "(pipeline agents can take 10-20 min) and include the child's actual "
        "result in your final reply — do not end your turn with only a "
        "delegation notice unless the child is still running after polling."
    )


async def execute(task_id: str) -> None:
    task = tasks[task_id]
    agent = agents[task.agent_id]
    agent.state = AgentState.running
    task.status = "running"
    await publish(Event(type="task.started", task_id=task_id, payload={"agent_id": agent.id, "agent": agent.name, "text": f"{agent.name} started.", "snapshot": snapshot(task)}))
    # Mint once: the same ticket goes to the worker env and into the prompt's
    # system note (shell env from the launcher does not reach the agent shell).
    delegation_ticket = _mint_delegation_ticket(task)
    workers = {
        "demo": DemoWorker(), "codex": CodexWorker(), "ollama": OllamaWorker(), "proxy": ProxyWorker(),
        "hybrid": HybridWorker(), "langsearch": LangSearchWorker(),
        "security": SecurityWorker(),
        "opencode": OpenCodeWorker(
            agent_id=task.agent_id,
            agent_name=agent.name,
            instructions=(_AGENT_SPECS.get(task.agent_id, {}) or {}).get("instructions", ""),
            # Per-profile isolation: each tenant/user gets its own workspace
            # and its own T3 thread, never a shared one.
            tenant_id=task.tenant_id,
            user_id=task.owner_email,
            model=str(getattr(task, "model", None) or (_AGENT_SPECS.get(task.agent_id, {}) or {}).get("model") or ""),
            parent_task_id=task.id,
            delegation_token=delegation_ticket,
            spec_skills=[str(s) for s in ((_AGENT_SPECS.get(task.agent_id, {}) or {}).get("skills") or [])],
        ),
    }
    try:
        execution_prompt = task.prompt
        if agent.kind == "opencode":
            execution_prompt += _opencode_system_note(task, delegation_ticket)
        # Ask the brain first: reuse a similar completed task instead of
        # repeating every step from scratch.
        reuse = ""
        try:
            reuse = await asyncio.to_thread(brain_vector.reuse_block, task.prompt, task.tenant_id, 3)
        except Exception:
            reuse = ""
        injected: list[str] = []
        if reuse:
            injected.append(reuse[:2500])
            await publish(Event(type="task.brain_reuse", task_id=task_id, payload={
                "text": "Reusing similar completed work from the Second Brain.",
                "context": reuse[:3000],
                "snapshot": snapshot(task),
            }))
        brain_ctx = ""
        try:
            brain_ctx = await asyncio.to_thread(second_brain.context_for, task.prompt, task.tenant_id, 6)
        except Exception:
            brain_ctx = ""
        # Agent registry lives in the Second Brain. This is what lets one agent
        # know another exists and decide to collaborate with it.
        roster_lines: list[str] = []
        for aid, spec in _AGENT_SPECS.items():
            # Only suggest agents that can actually run: enabled, and not self.
            if aid == task.agent_id or spec.get("enabled") is False:
                continue
            spec_tenant = str(spec.get("tenant_id") or "")
            if (task.tenant_id and spec_tenant == task.tenant_id) or (
                spec.get("owner_email") and spec.get("owner_email") == task.owner_email
            ) or not spec_tenant:
                roster_lines.append(
                    f"- {spec.get('name') or aid}: {str(spec.get('description') or '')[:120]} "
                    f"[id={aid}] instructions={str(spec.get('instructions') or '')[:150]}"
                )
        agent_roster = ("Agent registry (collaborators available):\n" + "\n".join(roster_lines[:25])) if roster_lines else ""
        # Deliberately NOT injected into the prompt: the roster is volatile
        # (changes bust the provider prompt cache and bloat every task).
        # Agents discover collaborators on demand via the hivedeck_agents MCP
        # tool — the same catalog-delta pattern OpenClaude uses. The roster
        # still appears in the trace UI via the brain_context event below.
        # Brain context is actually injected (it previously was only published
        # as a trace event). Dedupe: reuse_block already carries graph lines,
        # so strip the graph section from context_for when reuse has it.
        if brain_ctx:
            ctx_text = brain_ctx
            if "knowledge graph" in reuse.lower():
                marker = "Second Brain memory:"
                idx = ctx_text.find(marker)
                ctx_text = ctx_text[idx:] if idx >= 0 else ""
            if ctx_text.strip():
                injected.append(ctx_text[:2500])
        # Skills mentioned in the prompt ($name or /skill:name, T3-style
        # composer tokens) are loaded now and appended as volatile suffix
        # context — only names that match a discovered skill actually load.
        try:
            skill_names: list[str] = []
            for m in re.finditer(r"\$([A-Za-z0-9][A-Za-z0-9_\-]*)|/skill:([A-Za-z0-9_\-]+)", task.prompt or ""):
                nm = (m.group(1) or m.group(2) or "").lower()
                if nm and nm not in skill_names:
                    skill_names.append(nm)
            loaded_skill_names: list[str] = []
            for nm in skill_names[:3]:
                skill_body = await asyncio.to_thread(_load_skill_content, nm, task.tenant_id, task.owner_email)
                if skill_body:
                    injected.append(f"Loaded skill ${nm}:\n{skill_body[:6000]}")
                    loaded_skill_names.append(nm)
            if loaded_skill_names:
                # Remember invoked skills per agent so a rotated/fresh T3
                # thread re-seeds them (OpenClaude-style compaction survival).
                try:
                    await asyncio.to_thread(
                        record_invoked_skills, task.tenant_id, task.owner_email, task.agent_id, loaded_skill_names
                    )
                except Exception:
                    pass
        except Exception:
            pass
        if injected:
            execution_prompt += "\n\n" + "\n\n".join(injected)
        if brain_ctx or agent_roster:
            # Roster is shown in the trace UI only — never in the prompt
            # (see above), so it is appended to the event payload here
            # rather than to `injected`.
            event_context = "\n\n".join(injected)
            if agent_roster and agent_roster not in event_context:
                event_context = f"{event_context}\n\n{agent_roster}" if event_context else agent_roster
            await publish(Event(type="task.brain_context", task_id=task_id, payload={
                "text": "Second Brain context attached to this run.",
                "context": event_context[:3000],
                "snapshot": snapshot(task),
            }))
        if agent.kind == "ollama" and task.context.strip():
            execution_prompt += "\n\nRelevant recent conversation context (use only when it helps answer the current request):\n" + task.context.strip()[:12000]
        async for chunk in workers[agent.kind].run(execution_prompt):
            if isinstance(chunk, str) and chunk.startswith("[thinking]"):
                await publish(Event(type="task.thinking", task_id=task_id,
                                    payload={"text": chunk[len("[thinking]"):].strip(), "agent": agent.name}))
                continue
            if isinstance(chunk, str) and chunk.startswith("[trace]"):
                try:
                    detail = json.loads(chunk[len("[trace]"):].strip())
                except Exception:
                    detail = {"kind": "step", "title": chunk[len("[trace]"):].strip()}
                await publish(Event(type="task.trace", task_id=task_id,
                                    payload={"text": str(detail.get("title") or "Tool call"), "trace": detail, "agent": agent.name}))
                continue
            task.result = (task.result or "") + chunk + "\n"
            await publish(Event(type="task.progress", task_id=task_id, payload={"text": chunk, "agent": agent.name}))
        task.status = "completed"
        agent.state = AgentState.idle
        await publish(Event(type="task.completed", task_id=task_id, payload={"result": task.result, "agent": agent.name, "snapshot": snapshot(task)}))
        try:
            full = (task.result or "").strip()
            if full:
                await asyncio.to_thread(second_brain.remember, f"Completed task: {task.prompt[:300]} -> {full[:3500]}", "task_outcome", "task", ["task", agent.id], task.tenant_id)
                # Index the full outcome so similar future tasks can reuse it.
                await asyncio.to_thread(brain_vector.record_outcome, task.prompt, task.result or "", agent.name, task.tenant_id)
                # Learn the procedure (steps that worked), not just the final
                # text, so the next similar task starts from a proven approach.
                if agent.kind == "opencode":
                    await learn_procedure_from_success(task.prompt, task.result or "", tool=agent.id)
        except Exception:
            pass
    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = "Stopped by the user."
        agent.state = AgentState.idle
        await publish(Event(type="task.cancelled", task_id=task_id, payload={"error": task.error, "agent": agent.name, "snapshot": snapshot(task)}))
        raise
    except WorkerError as exc:
        task.status = "failed"
        task.error = str(exc)
        agent.state = AgentState.idle
        await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "agent": agent.name, "snapshot": snapshot(task)}))
    except Exception as exc:
        logger.exception("[%s] unexpected execution failure", task_id)
        task.status = "failed"
        task.error = f"Execution failed unexpectedly: {exc or type(exc).__name__}"
        agent.state = AgentState.idle
        await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "agent": agent.name, "snapshot": snapshot(task)}))


@asynccontextmanager
async def lifespan(_: FastAPI):
    _load_built_agents()
    # Restore task history so restarts do not erase what agents did.
    try:
        for row in await asyncio.to_thread(task_persistence.load_tasks):
            task_id = str(row.get("id") or "")
            if not task_id or task_id in tasks:
                continue
            restored = Task.model_validate(row)
            if restored.status in {"queued", "running", "routing", "awaiting_approval"}:
                restored.status = "cancelled"
                restored.error = "Backend restarted while this task was running."
            tasks[task_id] = restored
        logger.info("restored %s tasks from disk", len(tasks))
    except Exception as exc:
        logger.warning("could not restore tasks: %s", exc)
    async def warm_ollama() -> None:
        try:
            await OllamaClient().chat(
                [{"role": "user", "content": "Reply with OK."}],
                num_predict=8,
                json_mode=False,
            )
            logger.info("Ollama warm-up completed: model=%s", OllamaClient().model)
        except Exception as exc:
            logger.warning("Ollama warm-up did not complete: %s", exc)

    ollama_warmup = asyncio.create_task(warm_ollama())
    try:
        await asyncio.to_thread(ensure_procedural_seed)
    except Exception:
        pass
    try:
        # Ensure the token-scoped /api/v1 work API has a token to check against.
        await asyncio.to_thread(work.api_token, True)
    except OSError as exc:
        logger.warning("Work API token could not be created: %s", exc)
    try:
        yield
    finally:
        if not ollama_warmup.done():
            ollama_warmup.cancel()
            await asyncio.gather(ollama_warmup, return_exceptions=True)
        # Stop active jobs cleanly during a backend restart so no task remains
        # marked as running in memory while its worker has already disappeared.
        active = list(running_jobs.items())
        for task_id, job in active:
            task = tasks.get(task_id)
            if task and task.status in {"queued", "running", "awaiting_approval"}:
                task.status = "cancelled"
                task.error = "Backend stopped while this task was running."
                logger.warning("[%s] finalizing task during backend shutdown", task_id)
            if not job.done():
                job.cancel()
        if active:
            await asyncio.gather(*(job for _, job in active), return_exceptions=True)


_production = os.getenv("HIVEDECK_ENV", "development").strip().lower() in {"production", "prod"}

# Interactive docs and the OpenAPI schema are an information-disclosure
# amplifier; keep them off in production (FASTAPI-OPENAPI-001).
app = FastAPI(
    title="AI Command Centre API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if _production else "/docs",
    redoc_url=None if _production else "/redoc",
    openapi_url=None if _production else "/openapi.json",
)

# Least-privilege CORS (FASTAPI-CORS-001): explicit origins only. Private-LAN
# dev origins are opt-in via COMMAND_CENTRE_ALLOW_LAN_ORIGINS=1.
_frontend_origins = {
    # Production deck origin.
    "https://deck.hivedeck.online",
    # Local development.
    "http://localhost:3000", "http://127.0.0.1:3000",
    "http://localhost:3001", "http://127.0.0.1:3001",
    "http://localhost:3002", "http://127.0.0.1:3002",
    "http://localhost:8080", "http://127.0.0.1:8080",
    *filter(None, (origin.strip() for origin in os.getenv("COMMAND_CENTRE_FRONTEND_ORIGINS", "").split(","))),
}
_allow_lan = os.getenv("COMMAND_CENTRE_ALLOW_LAN_ORIGINS", "").strip().lower() in {"1", "true", "yes", "on"}
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_frontend_origins),
    allow_origin_regex=(
        (r"^https?://(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|"
         r"172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}):30\d{2}$") if _allow_lan else None
    ),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
    allow_credentials=True,
)

# Host-header validation is enforced whenever an allowlist is configured
# (FASTAPI-HOST-001). Example: HIVEDECK_ALLOWED_HOSTS=deck.example.com,127.0.0.1
_allowed_hosts = [h.strip() for h in os.getenv("HIVEDECK_ALLOWED_HOSTS", "").split(",") if h.strip()]
if not _allowed_hosts and _production:
    # The product domain plus the loopback hop used by the reverse proxy.
    _allowed_hosts = ["deck.hivedeck.online", "*.hivedeck.online", "127.0.0.1", "localhost"]
if _allowed_hosts:
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Baseline response headers (FASTAPI-HEADERS-001). CSP belongs at the edge."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.middleware("http")
async def owner_guard(request: Request, call_next):
    path = request.url.path
    u = current_user(request)
    request.state.user = u

    # Default deny: every /api route requires a verified identity. Only the
    # account bootstrap and the state-bound OAuth callback / invite lookup are
    # reachable anonymously. This closes F-02 (unauthenticated sensitive data).
    public_paths = {"/api/account/signup", "/api/account/login", "/api/mail/callback", "/api/artifacts/file"}
    is_public = path in public_paths or (path.startswith("/api/invite/") and path != "/api/invite/create")
    if path.startswith("/api/") and not is_public and not u["authenticated"]:
        return JSONResponse({"detail": "Authentication required."}, status_code=401)

    # Endpoints that are tenant-scoped: any authenticated user may access, but handlers must filter by tenant.
    tenant_scoped_prefixes = (
        "/api/machines", "/api/windows", "/api/hardware", "/api/devices/action", "/api/remote/pair",
        "/api/ps5", "/api/browser", "/api/brain", "/api/playground", "/api/mcp",
    )
    # Endpoints that remain owner-only until per-tenant isolation is implemented.
    owner_only_prefixes = (
        "/api/lights", "/api/music",
        "/api/t3/pairing", "/api/t3/local-pairing", "/api/t3/telemetry",
        "/api/repos", "/api/logs", "/api/audit",
    )

    if path.startswith(owner_only_prefixes):
        if not u["is_owner"]:
            return JSONResponse({"detail": "Owner access required for this feature until tenant isolation is configured."}, status_code=403)
        return await call_next(request)

    if path.startswith(tenant_scoped_prefixes):
        # A verified principal only. Raw identity headers and loopback alone
        # no longer satisfy this check.
        if u["authenticated"]:
            return await call_next(request)
        return JSONResponse({"detail": "Authentication required."}, status_code=401)

    return await call_next(request)


# -- user / device action trail --
# One row per meaningful action (not clicks, not polling). The Logs tab's
# "User / Device" sub-tab, the Audit tab and the tenant-scoped API all read this.

_ACTION_LABELS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^/api/orchestrate$"), "tasks.submit"),
    (re.compile(r"^/api/agents/build$"), "agents.build"),
    (re.compile(r"^/api/agents/[^/]+/start$"), "agents.start"),
    (re.compile(r"^/api/agents/[^/]+/stop$"), "agents.stop"),
    (re.compile(r"^/api/agents/[^/]+/settings$"), "agents.settings"),
    (re.compile(r"^/api/agents/[^/]+$"), "agents.delete"),
    (re.compile(r"^/api/invite/create$"), "invites.create"),
    (re.compile(r"^/api/tasks/[^/]+/approval$"), "tasks.approval"),
    (re.compile(r"^/api/tasks/[^/]+/cancel$"), "tasks.cancel"),
    (re.compile(r"^/api/audit/logout$"), "devices.logout"),
    (re.compile(r"^/api/audit/logout-all$"), "devices.logout_all"),
    (re.compile(r"^/api/pair/decide$"), "devices.pair_decide"),
    (re.compile(r"^/api/remote/pair$"), "devices.pair"),
    (re.compile(r"^/api/mail/[^/]+/send$"), "data.mail_send"),
    (re.compile(r"^/api/repos/token$"), "settings.repo_token"),
    (re.compile(r"^/api/review/[^/]+$"), "data.review"),
    (re.compile(r"^/api/swarm/pause$"), "tasks.swarm_pause"),
    (re.compile(r"^/api/swarm/resume$"), "tasks.swarm_resume"),
    (re.compile(r"^/api/tasks$"), "tasks.dispatch"),
    (re.compile(r"^/api/tools/proposals/[^/]+/approval$"), "tools.approval"),
    (re.compile(r"^/api/browser/session/start$"), "tools.browser_session"),
    (re.compile(r"^/api/compute/[^/]+/config$"), "settings.compute"),
    (re.compile(r"^/api/remote/pair/approve$"), "devices.pair_approve"),
    (re.compile(r"^/api/remote/pair/revoke-all$"), "devices.pair_revoke_all"),
)
# High-frequency endpoints that are polling, clicks or viewing only. They are
# deliberately never written to the action trail.
_ACTION_NOISE: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/audit/visits$"),
    re.compile(r"^/api/tasks/[^/]+/stream-ticket$"),
    re.compile(r"^/api/browser/session/[^/]+/(?:click|type|pick|inspect)$"),
    re.compile(r"^/api/compute/colab/[^/]+/(?:heartbeat|result)$"),
    re.compile(r"^/api/remote/pair/poll$"),
)
_SESSION_SEEN: dict[str, float] = {}
_VISIT_SEEN: dict[str, float] = {}
_TRAIL_DEDUPE_SECONDS = 12 * 3600
_VIEW_DEDUPE_SECONDS = 30 * 60


def _audit_user_action(
    user: dict[str, Any], action: str, *, target: str = "", detail: dict[str, Any] | None = None,
    outcome: str = "ok", request: Request | None = None, source: str = "api",
) -> None:
    try:
        audit.record_action(
            action,
            tenant_id=str(user.get("tenant_id") or ""),
            user_email=str(user.get("email") or ""),
            user_id=str(user.get("user_id") or user.get("tenant_id") or ""),
            role=str(user.get("role") or ""),
            target=target,
            detail=detail,
            outcome=outcome,
            ip=_client_ip(request) if request is not None else "",
            user_agent=(request.headers.get("user-agent") if request is not None else "") or "",
            source=source,
        )
    except Exception:  # never let an audit write break a user request
        logger.exception("could not record user action %s", action)


def _trail_target(path: str) -> str:
    match = re.match(r"^/api/(?:agents|tasks|machines|devices|review|mail)/([^/]+)", path)
    return match.group(1) if match else ""


def _dedupe(bucket: dict[str, float], key: str, window: float) -> bool:
    """True when this key was not seen within the window."""
    now = time.monotonic()
    if now - bucket.get(key, 0.0) < window:
        return False
    bucket[key] = now
    if len(bucket) > 4000:
        cutoff = now - window
        for stale in [item for item, stamp in bucket.items() if stamp < cutoff][:2000]:
            bucket.pop(stale, None)
    return True


@app.middleware("http")
async def record_user_actions(request: Request, call_next):
    response = await call_next(request)
    try:
        path = request.url.path
        user = getattr(request.state, "user", None) or {}
        if not user.get("authenticated") or not path.startswith("/api/"):
            return response
        if _dedupe(
            _SESSION_SEEN,
            f"{user.get('tenant_id')}|{user.get('user_id') or user.get('email')}|{(request.headers.get('user-agent') or '')[:80]}",
            _TRAIL_DEDUPE_SECONDS,
        ):
            _audit_user_action(
                user, "auth.session", target=sessions.ua_short(request.headers.get("user-agent")),
                detail={"source": user.get("source", "")}, request=request,
            )
        if request.method in {"POST", "PATCH", "PUT", "DELETE"} and not any(p.match(path) for p in _ACTION_NOISE):
            action = getattr(request.state, "audit_action", "") or next(
                (label for pattern, label in _ACTION_LABELS if pattern.match(path)), ""
            ) or f"api.{request.method.lower()}"
            target = getattr(request.state, "audit_target", "") or _trail_target(path)
            detail = {"path": path, **(getattr(request.state, "audit_detail", None) or {})}
            _audit_user_action(
                user, action, target=str(target), detail=detail,
                outcome="ok" if response.status_code < 400 else f"http_{response.status_code}",
                request=request,
            )
    except Exception:
        logger.exception("user action trail failed")
    return response


def _record_visit_actions(user: dict[str, Any], routes: Any) -> None:
    """Grouped page access: at most one row per page per tenant per half hour."""
    if not user.get("authenticated") or not isinstance(routes, list):
        return
    for route in routes[-60:]:
        if not (isinstance(route, list) and len(route) == 2 and isinstance(route[1], str)):
            continue
        page = route[1].lstrip("#").strip("/").split("/")[0].split("?")[0]
        if not page or not re.fullmatch(r"[a-z0-9-]{1,40}", page):
            continue
        if _dedupe(_VISIT_SEEN, f"{user.get('tenant_id')}|{page}", _VIEW_DEDUPE_SECONDS):
            _audit_user_action(user, f"access.{page}", target=page, source="visit")


@app.get("/api/activity/actions")
async def api_activity_actions(request: Request, limit: int = 300, category: str = ""):
    """Tenant-scoped user/device action trail (owners see every tenant)."""
    u = current_user(request)
    if not u["authenticated"]:
        raise HTTPException(401, "Authentication required")
    items = await asyncio.to_thread(
        audit.list_actions, tenant_id=u["tenant_id"], is_owner=u["is_owner"], limit=limit, category=category,
    )
    return {"actions": items, "count": len(items)}


def _docker_probe() -> bool:
    """Blocking Docker CLI probes, always called from a worker thread."""
    import subprocess

    try:
        result = subprocess.run(["docker", "--version"], capture_output=True, text=True, timeout=3)
        if result.returncode != 0:
            return False
        ping = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        return ping.returncode == 0
    except Exception:
        return False


_docker_state = {"at": 0.0, "value": False}


def _docker_cached() -> bool:
    """Never block a health request on the Docker CLI; refresh in the background."""
    now = time.monotonic()
    if now - _docker_state["at"] < 30:
        return bool(_docker_state["value"])
    asyncio.create_task(asyncio.to_thread(_refresh_docker))
    return bool(_docker_state["value"])


def _refresh_docker() -> None:
    _docker_state["value"] = _docker_probe()
    _docker_state["at"] = time.monotonic()


@app.get("/ping")
async def ping(request: Request):
    """Instant readiness probe for the launcher - no subprocesses or network."""
    return {"ok": True}


@app.get("/health")
async def health():
    docker_available = _docker_cached()
    # Check Codex process status
    codex_worker = CodexWorker()
    codex_info = await asyncio.to_thread(codex_worker.get_process_info)
    # Check Ollama connectivity
    ollama_worker = OllamaWorker()
    ollama_enabled = ollama_worker.enabled
    ollama_model = ollama_worker.model
    # Check ChatGPT/OpenAI key status
    openai_key = os.getenv("OPEN_ROUTER_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    # Get all agent states
    agent_states = {}
    for agent_id, agent in agents.items():
        if agent_id not in PUBLIC_AGENT_IDS:
            continue
        agent_states[agent_id] = {
            "name": agent.name,
            # state may be an AgentState enum or a plain string (tests/tools).
            "state": getattr(agent.state, "value", agent.state),
            "kind": agent.kind,
        }
    return {"status": "ok", "mode": "in-memory",
            "codex_enabled": codex_worker.enabled,
            "codex_running": codex_info["running"],
            "codex_process_info": codex_info,
            "ollama_enabled": ollama_enabled, "ollama_model": ollama_model,
            "proxy_enabled": ProxyWorker().enabled,
            "openclaw": await asyncio.to_thread(openclaw_status),
            "windows_auto_approve": windows_auto_approve(),
            "docker_available": docker_available,
            "openai_api_key_configured": bool(openai_key),
            "agents": agent_states,
            "handy_stt": {
                "available": handy_stt.handy_cli_available,
                "mode": handy_stt.transcription_mode,
                "model": handy_stt.model_size,
                "listening": handy_stt.is_listening,
                "last_transcription": handy_stt.last_transcription[:100] if handy_stt.last_transcription else "",
            }}


@app.get("/api/handy/status")
async def handy_status():
    """Get Handy STT status and listening state."""
    return handy_stt.get_status()


@app.post("/api/handy/transcribe")
async def handy_transcribe(audio_file: str = Body(...)):
    """Transcribe audio using Handy CLI.
    
    Args:
        audio_file: Path to the audio file to transcribe
        
    Returns:
        Transcribed text
    """
    try:
        result = await handy_stt.transcribe_from_handy(audio_file)
        return {"transcribed_text": result, "status": "success"}
    except WorkerError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/api/voice/command")
async def voice_command(request: Request, body: dict[str, Any] = Body(default={})):
    """Browser-speech transcript -> MCP tool call (or knowledge lookup)."""
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "text is required")
    u = current_user(request)
    try:
        asyncio.create_task(asyncio.to_thread(
            second_brain.remember, f"Voice command: {text[:500]}", "activity", "voice", ["auto", "voice"], u["tenant_id"]
        ))
    except Exception:
        pass
    try:
        ctx = dict(body.get("context") or {})
        ctx["_tenant_id"] = u["tenant_id"]
        return await asyncio.to_thread(voice_commands.handle, text, ctx)
    except Exception as exc:
        raise HTTPException(500, str(exc))


@app.post("/api/voice/speak")
async def voice_speak(request: Request, body: dict[str, Any] = Body(default={})):
    """Text -> local Piper speech (WAV). 501 when no Piper voice is installed
    (the browser then falls back to speechSynthesis)."""
    current_user(request)
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "text is required")
    try:
        audio = await asyncio.to_thread(voice_tts.synthesize, text[:1200])
    except FileNotFoundError as exc:
        raise HTTPException(501, str(exc))
    except Exception as exc:
        raise HTTPException(500, str(exc))
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/api/swarm/roundtable")
async def swarm_roundtable(request: Request, body: dict[str, Any] = Body(default={})):
    """Crew roundtable: Octo plans, Scout gathers, Quill drafts — three real
    sequential LLM turns (local Ollama), each seeing the previous turns."""
    current_user(request)
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(400, "prompt is required")
    from .orchestrator import OllamaClient

    crew = [
        ("octo", "Octo", "orchestrate", "Break the user's request into a short, concrete plan (max 3 steps). Be brief."),
        ("scout", "Scout", "research", "Add key facts, risks and unknowns given the plan so far. Be brief and factual; say what you don't know."),
        ("quill", "Quill", "writer", "Draft the final answer for the user, using the plan and research above. Clear and complete, no meta commentary."),
    ]
    client = OllamaClient()
    turns: list[dict[str, Any]] = []
    history = ""
    for agent_id, name, role, instruction in crew:
        system = (
            f"You are {name}, part of the Hivedeck swarm crew (role: {role}). {instruction} "
            "Reply in plain text, 2-5 short sentences. Do not claim you ran tools or contacted anyone."
        )
        user = f"User request: {prompt}"
        if history:
            user += f"\n\nCrew so far:\n{history}"
        try:
            text = await client.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                num_predict=260, json_mode=False,
            )
        except Exception as exc:
            raise HTTPException(503, f"Roundtable model unavailable ({exc})")
        text = str(text or "").strip()[:4000]
        if not text:
            raise HTTPException(503, "Roundtable model returned an empty reply")
        turns.append({"agent": agent_id, "name": name, "role": role, "text": text})
        history = (history + f"\n{name} ({role}): {text}")[-6000:]
    return {"turns": turns}


@app.post("/api/voice/transcribe")
async def voice_transcribe(request: Request):
    content_type = (request.headers.get("content-type") or "").lower()
    filename = "audio.webm"
    data = b""
    if "multipart/form-data" in content_type:
        form = await request.form()
        file = form.get("file")
        if hasattr(file, "read"):
            filename = getattr(file, "filename", None) or filename
            data = await file.read()
        elif isinstance(file, (bytes, bytearray)):
            data = bytes(file)
    else:
        data = await request.body()
        if "wav" in content_type: filename = "audio.wav"
        elif "ogg" in content_type: filename = "audio.ogg"
        elif "mp4" in content_type or "m4a" in content_type: filename = "audio.m4a"
        elif "mpeg" in content_type: filename = "audio.mp3"
    if not data:
        raise HTTPException(400, f"Empty audio file (content-type={content_type!r}, content-length={request.headers.get('content-length')!r})")
    try:
        return await asyncio.to_thread(voice_stt.transcribe_audio, data, filename, None)
    except Exception as exc:
        raise HTTPException(500, str(exc))


@app.get("/api/voice/brain")
async def voice_brain_view(request: Request):
    base = await asyncio.to_thread(voice_brain.view)
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        sb = await asyncio.to_thread(second_brain.view, "", tid)
        base["second_brain"] = sb.get("stats", {})
        base["second_brain_facts"] = sb.get("facts", [])[:20]
    except Exception:
        pass
    return base


@app.post("/api/voice/brain")
async def voice_brain_action(request: Request, body: dict[str, Any] = Body(default={})):
    op = str(body.get("op") or "remember").strip().lower()
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        if op == "remember":
            text = str(body.get("text") or "")
            fact = await asyncio.to_thread(voice_brain.remember_fact, text, source="ui", tags=["manual"])
            try:
                await asyncio.to_thread(second_brain.remember, text, "voice_fact", "voice", ["voice", "manual"], tid)
            except Exception:
                pass
            return {"ok": True, "fact": fact, "brain": await asyncio.to_thread(voice_brain.view)}
        if op == "forget":
            removed = await asyncio.to_thread(voice_brain.forget_fact, str(body.get("text") or body.get("query") or ""))
            return {"ok": True, "removed": len(removed), "brain": await asyncio.to_thread(voice_brain.view)}
        if op == "clear":
            view = await asyncio.to_thread(voice_brain.clear_memory, True, bool(body.get("history")), bool(body.get("prefs")))
            return {"ok": True, "brain": view}
        raise HTTPException(400, "Unknown voice brain op")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, str(exc))


@app.get("/api/orchestrator/status")
async def orchestrator_status():
    worker = OllamaWorker()
    return {"enabled": worker.enabled, "model": worker.model, "url": os.getenv("COMMAND_CENTRE_OLLAMA_URL", "http://127.0.0.1:11434"), "proxy_enabled": ProxyWorker().enabled, "proxy_url": os.getenv("COMMAND_CENTRE_PROXY_URL", "http://127.0.0.1:8317/v1"), "langsearch_enabled": bool(os.getenv("LANGSEARCH_API_KEY", "").strip()), "openclaw": openclaw_status(), "approval_policy": "major_deletion_only", "memory": memory_status()}


@app.post("/api/memory/recall")
async def memory_recall(body: dict[str, Any]):
    from .memory import recall

    query = str(body.get("query", "")).strip()
    if not query:
        raise HTTPException(400, "Memory query is required")
    return {"query": query, "items": await recall(query)}


@app.post("/api/memory/remember")
async def memory_remember(body: dict[str, Any]):
    from .memory import remember

    content = str(body.get("content", "")).strip()
    if not content:
        raise HTTPException(400, "Memory content is required")
    return await remember(content, kind=str(body.get("kind", "fact")), verified=bool(body.get("verified", False)))


# -- Second Brain MCP bridge -------------------------------------------------
# The hivedeck MCP server (tools/hivedeck-mcp.py) calls these paths via the
# hub. Responses carry both the compact brain_schema envelope ("items") and
# the legacy keys the MCP client formats ("results"/"facts"/"notes"), so
# either client shape renders. Every route is tenant-scoped to the verified
# principal (Clerk user, gateway identity, or delegation ticket).
async def _brain_call(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/mcp/brain/schema")
async def mcp_brain_schema(request: Request):
    current_user(request)
    return brain_schema.schema()


@app.post("/api/mcp/brain/query")
async def mcp_brain_query(body: dict[str, Any], request: Request):
    u = current_user(request)
    kinds = body.get("kinds") if isinstance(body.get("kinds"), list) else None
    return await _brain_call(
        brain_mcp.query, str(body.get("query") or ""), u["tenant_id"],
        kinds=kinds, limit=body.get("limit") or 8,
    )


@app.post("/api/mcp/brain/fetch")
async def mcp_brain_fetch(body: dict[str, Any], request: Request):
    u = current_user(request)
    return await _brain_call(
        brain_mcp.fetch, str(body.get("type") or ""), str(body.get("id") or ""),
        str(body.get("area") or "sources"), u["tenant_id"],
    )


@app.post("/api/mcp/brain/recall")
async def mcp_brain_recall(body: dict[str, Any], request: Request):
    u = current_user(request)
    return await _brain_call(
        brain_mcp.recall, str(body.get("query") or ""), u["tenant_id"],
        limit=body.get("limit") or 3,
    )


@app.post("/api/mcp/brain/search")
async def mcp_brain_search(body: dict[str, Any], request: Request):
    u = current_user(request)
    env = await _brain_call(
        brain_mcp.search, str(body.get("query") or ""), u["tenant_id"],
        limit=body.get("limit") or 5,
    )
    results = [{**r, "prompt": r.get("summary", "")} for r in env.get("items", [])]
    return {**env, "results": results}


@app.post("/api/mcp/brain/facts")
async def mcp_brain_facts(body: dict[str, Any], request: Request):
    u = current_user(request)
    env = await _brain_call(
        brain_mcp.facts, str(body.get("q") or ""), u["tenant_id"],
        limit=body.get("limit") or 10,
    )
    facts = [{**r, "text": r.get("summary", "")} for r in env.get("items", [])]
    return {**env, "facts": facts}


@app.post("/api/mcp/brain/notes")
async def mcp_brain_notes(body: dict[str, Any], request: Request):
    u = current_user(request)
    env = await _brain_call(
        brain_mcp.notes, area=str(body.get("area") or "sources"),
        q=str(body.get("q") or ""), tenant=u["tenant_id"],
        limit=body.get("limit") or 10,
    )
    notes = [{**r, "snippet": r.get("summary", "")} for r in env.get("items", [])]
    return {**env, "notes": notes}


@app.post("/api/mcp/brain/read")
async def mcp_brain_read(body: dict[str, Any], request: Request):
    u = current_user(request)
    return await _brain_call(
        second_brain.read_note, str(body.get("area") or "sources"),
        str(body.get("note_id") or ""), u["tenant_id"],
    )


@app.post("/api/mcp/brain/remember")
async def mcp_brain_remember(body: dict[str, Any], request: Request):
    u = current_user(request)
    tags = body.get("tags") if isinstance(body.get("tags"), list) else []
    return await _brain_call(
        brain_mcp.remember, str(body.get("text") or ""), str(body.get("kind") or "fact"),
        [str(t)[:80] for t in tags][:20], u["tenant_id"],
    )


@app.post("/api/mcp/brain/agents")
async def mcp_brain_agents(body: dict[str, Any], request: Request):
    """Registered swarm agents visible to this tenant (MCP discovery, replaces roster injection)."""
    u = current_user(request)
    q = str(body.get("q") or "").strip().lower()
    try:
        limit = max(1, min(int(body.get("limit") or 10), 25))
    except (TypeError, ValueError):
        limit = 10
    rows: list[dict[str, Any]] = []
    sentinel = agents.get("security")
    if sentinel and (not q or q in sentinel.name.lower() or q in (sentinel.description or "").lower()):
        rows.append({"id": sentinel.id, "name": sentinel.name, "description": sentinel.description,
                     "enabled": sentinel.enabled, "kind": sentinel.kind})
    for aid, spec in _AGENT_SPECS.items():
        spec_tenant = str(spec.get("tenant_id") or "")
        visible = (
            u["is_owner"]
            or (u["tenant_id"] and spec_tenant == u["tenant_id"])
            or (spec.get("owner_email") and str(spec.get("owner_email")).lower() == str(u["email"] or "").lower())
            or not spec_tenant
        )
        if not visible:
            continue
        name = str(spec.get("name") or aid)
        desc = str(spec.get("description") or "")
        if q and q not in name.lower() and q not in desc.lower() and q not in aid.lower():
            continue
        live = agents.get(aid)
        rows.append({"id": aid, "name": name, "description": desc[:300],
                     "enabled": bool(live.enabled) if live else bool(spec.get("enabled")),
                     "kind": str(spec.get("kind") or "opencode")})
    return {"agents": rows[:limit]}


@app.post("/api/orchestrate", response_model=Task, status_code=202)
async def orchestrate(body: TaskCreate, request: Request):
    u = current_user(request)
    requested_agent = body.agent_id
    # Learning happens on completion (execute() records the outcome + graph
    # edges). Raw requests are deliberately NOT auto-stored as brain facts —
    # that filled the brain with activity logs instead of knowledge.
    if getattr(body, "workspace_context", None):
        try:
            ws = workspace_ctx.WorkspaceContext.model_validate(body.workspace_context)
            body.context = workspace_ctx.append_workspace_context(body.context or "", ws)
        except Exception:
            pass
    # Conversational prompts go directly to Ollama. They do not need a second
    # routing call, and the chat UI should not expose internal routing stages.
    # Windows, Docker, and web requests still enter the explicit execution
    # paths below so local actions and current-information searches remain safe.
    if requested_agent in {"auto", "ollama"} and not (
        is_windows_request(body.prompt)
        or is_docker_request(body.prompt)
        or is_web_request(body.prompt)
        or is_security_request(body.prompt)
        or is_coding_request(body.prompt)
    ):
        task = Task(
            id=str(uuid.uuid4()), prompt=body.prompt, context=body.context,
            agent_id="opencode", status="queued", mode="local",
            reason="OpenCode is answering directly.", plan=[],
            tenant_id=u["tenant_id"], owner_email=u["email"],
            model=(str(body.model).strip()[:120] if getattr(body, "model", None) else None),
            parent_task_id=str(body.parent_task_id or "")[:80] if getattr(body, "parent_task_id", None) else "",
        )
        tasks[task.id] = task
        request.state.audit_target = task.agent_id
        request.state.audit_detail = {"mode": task.mode, "task_id": task.id}
        launch_job(task.id, execute(task.id))
        return task
    task = Task(
        id=str(uuid.uuid4()), prompt=body.prompt, context=body.context, agent_id="router", status="routing", mode="routing",
        reason=f"{LocalOrchestrator().engine_name} is classifying the request.",
        plan=["Understand the request", "Select the agent", "Prepare the next action"],
        tenant_id=u["tenant_id"], owner_email=u["email"],
        model=(str(body.model).strip()[:120] if getattr(body, "model", None) else ((_AGENT_SPECS.get(requested_agent, {}) or {}).get("model") or None)),
        parent_task_id=str(body.parent_task_id or "")[:80] if getattr(body, "parent_task_id", None) else "",
    )
    tasks[task.id] = task
    request.state.audit_target = requested_agent or "auto"
    request.state.audit_detail = {"mode": "routing", "task_id": task.id}
    launch_job(task.id, prepare_task(task.id, requested_agent, body.context))
    return task


@app.post("/api/tasks/{task_id}/cancel", response_model=Task)
async def cancel_task(task_id: str, request: Request):
    u = current_user(request)
    if task_id not in tasks:
        raise HTTPException(404, "Unknown task")
    task = tasks[task_id]
    if not u["is_owner"] and task.tenant_id != u["tenant_id"]:
        raise HTTPException(404, "Unknown task")
    if task.status in {"completed", "failed", "rejected", "cancelled"}:
        return task
    task.status = "cancelled"
    task.error = "Stopped by the user."
    job = running_jobs.get(task_id)
    if job and not job.done():
        job.cancel()
    await publish(Event(type="task.cancelled", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))
    logger.info("[%s] task cancelled by user", task_id)
    return task


@app.get("/api/me")
async def api_me(request: Request):
    u = current_user(request)
    return {"email": u["email"], "role": u["role"], "is_owner": u["is_owner"], "tenant_id": u["tenant_id"]}


@app.get("/api/agents", response_model=list[Agent])
async def list_agents(request: Request):
    # The deterministic demo worker is retained only for legacy API tests; it
    # is not a real agent and must never appear in the live dashboard.
    u = current_user(request)
    rows = []
    for agent_id, agent in agents.items():
        # Hide the internal deterministic demo worker.
        if agent_id == "demo":
            continue
        # Built agents are tenant-scoped; only the owning tenant (or owner) sees them.
        if agent_id.startswith("built-"):
            spec = _AGENT_SPECS.get(agent_id, {})
            if not (u["is_owner"] or spec.get("tenant_id", "") == u["tenant_id"]):
                continue
        rows.append(agent)
    try:
        ctx = service_catalog.catalog()
        services = [
            {"name": item.get("name"), "tab": item.get("tab"), "answers": item.get("answers")}
            for item in ctx.get("services", [])
        ]
    except Exception:
        services = []
    for row in rows:
        spec = _AGENT_SPECS.get(row.id)
        row.deck_context = {
            "tabs": list(DECK_TABS),
            "services": services,
            "capabilities": (spec or {}).get("tools", []),
            "machine": (spec or {}).get("machine_id", "local"),
        }
    return rows


@app.get("/api/t3/status")
async def t3_provider_status(request: Request):
    """Return live T3/provider availability for the Chat surface."""
    status = t3_status(host=request.url.hostname, scheme=request.url.scheme)
    projection = t3_telemetry.read()
    status["telemetry_available"] = bool(projection.get("available"))
    status["telemetry_counts"] = {
        "threads": len(projection.get("threads") or []),
        "runs": len(projection.get("runs") or []),
        "subagents": len(projection.get("subagents") or []),
        "provider_sessions": len(projection.get("provider_sessions") or []),
    }
    if projection.get("error"):
        status["telemetry_error"] = projection["error"]
    return status


@app.get("/api/t3/local-pairing")
async def t3_local_pairing(request: Request):
    """Loopback-only: give the deck a container pairing URL automatically."""
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(403, "local only")
    url = t3_pairing_url(local=True)
    if not url:
        raise HTTPException(503, "T3 pairing URL is not available")
    return {"pairing_url": url}


@app.get("/api/t3/pairing")
async def t3_pairing_handoff(request: Request, authorization: str | None = Header(default=None)):
    """Return the current T3 pairing URL only to a paired Command-Centre device."""
    if not remote_access_authorized(authorization, None, request.cookies.get("command_centre_remote_token")):
        raise HTTPException(401, "Pair this device with Command Centre before connecting T3.")
    current_pairing_url = t3_pairing_url()
    if not current_pairing_url:
        raise HTTPException(503, "T3 has not published a pairing URL yet. Restart T3 and try again.")
    return {"pairing_url": current_pairing_url}


@app.get("/api/t3/telemetry")
async def t3_telemetry_status(request: Request, authorization: str | None = Header(default=None)):
    """Read T3 projections for the dashboard, with LAN access pairing required."""
    client_host = request.client.host if request.client else None
    try:
        local = bool(client_host) and ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        local = client_host == "localhost"
    if not local and not remote_access_authorized(authorization, None, request.cookies.get("command_centre_remote_token")):
        raise HTTPException(401, "Pair this browser before viewing T3 telemetry.")
    return t3_telemetry.read()


@app.get("/api/tools")
async def list_tools():
    return {"execution_enabled": True, "approval_policy": "major_deletion_only", "approval_required_for_mutations": False, "tools": local_tool_catalog()}


@app.get("/api/docker/status")
async def docker_status():
    """Check Docker daemon status and list containers."""
    import subprocess
    import json
    _daemon_errors = (
        "cannot find the file specified",
        "check if the path is correct and if the daemon is running",
        "is the docker daemon running",
        "cannot connect to the docker daemon",
    )
    try:
        result = subprocess.run(
            ["docker", "ps", "--all", "--format", "{{json .}}"],
            capture_output=True, text=True, timeout=5,
        )
        combined = (result.stderr + result.stdout).lower()
        if result.returncode != 0:
            if any(msg in combined for msg in _daemon_errors):
                return {"docker_running": False, "containers": [], "error": "Docker Desktop is not running. Start Docker Desktop from the Start menu and wait for the whale icon in the system tray to turn solid."}
            return {"docker_running": False, "containers": [], "error": result.stderr or "Docker command failed"}
        containers = []
        container_ids: list[str] = []
        for line in result.stdout.strip().splitlines():
            if not line:
                continue
            try:
                raw = json.loads(line)
                status = str(raw.get("Status") or raw.get("status") or "")
                state = "running" if status.lower().startswith("up") else "exited" if status.lower().startswith("exited") else status.lower().split(" ", 1)[0]
                container_id = raw.get("ID") or raw.get("Id") or raw.get("id")
                container_ids.append(str(container_id))
                containers.append({
                    "id": container_id,
                    "name": raw.get("Names") or raw.get("Name") or raw.get("name"),
                    "status": status,
                    "state": state,
                    "running": state == "running",
                    "image": raw.get("Image") or raw.get("image"),
                })
            except json.JSONDecodeError:
                pass
        if container_ids:
            try:
                inspected = subprocess.run(["docker", "inspect", *container_ids], capture_output=True, text=True, timeout=5)
                if inspected.returncode == 0:
                    for item in json.loads(inspected.stdout or "[]"):
                        name = str(item.get("Name") or "").lstrip("/")
                        target = next((c for c in containers if c["id"] == item.get("Id") or c["name"] == name), None)
                        if target is not None:
                            state_data = item.get("State") or {}
                            target["health"] = (state_data.get("Health") or {}).get("Status") or "none"
                            target["restarts"] = int(item.get("RestartCount") or 0)
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
                pass
            try:
                stats = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", *container_ids], capture_output=True, text=True, timeout=8)
                if stats.returncode == 0:
                    for line in stats.stdout.strip().splitlines():
                        row = json.loads(line)
                        identifier = str(row.get("Container") or "")
                        target = next((c for c in containers if str(c["id"]).startswith(identifier) or c["name"] == row.get("Name")), None)
                        if target is not None:
                            try: target["cpu_percent"] = float(str(row.get("CPUPerc") or "").rstrip("%"))
                            except ValueError: pass
                            try: target["memory_percent"] = float(str(row.get("MemPerc") or "").rstrip("%"))
                            except ValueError: pass
                            target["memory_usage"] = row.get("MemUsage")
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
                pass
        return {"docker_running": True, "containers": containers}
    except Exception as e:
        return {"docker_running": False, "containers": [], "error": str(e)}


@app.get("/api/network/status")
async def network_status_api():
    return await asyncio.to_thread(network_status.status)


@app.get("/api/hardware/status")
async def hardware_status():
    """Return live telemetry for this host and explicitly configured remote hosts."""
    import platform
    import shutil
    import subprocess
    import psutil

    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(Path.cwd().anchor or "/")
    net = psutil.net_io_counters()
    cpu_percent = psutil.cpu_percent(interval=0.15)
    logical = psutil.cpu_count() or 0
    physical = psutil.cpu_count(logical=False) or logical
    gpu: dict[str, Any] = {"available": False, "name": None, "utilization_percent": None, "memory_used_mb": None, "memory_total_mb": None, "temperature_c": None, "power_w": None}
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            result = subprocess.run(
                [nvidia, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3,
            )
            if result.returncode == 0 and result.stdout.strip():
                row = [x.strip() for x in result.stdout.splitlines()[0].split(",")]
                if len(row) >= 6:
                    def number(value: str) -> float | None:
                        try:
                            return float(value)
                        except ValueError:
                            return None
                    gpu = {"available": True, "name": row[0], "utilization_percent": number(row[1]), "memory_used_mb": number(row[2]), "memory_total_mb": number(row[3]), "temperature_c": number(row[4]), "power_w": number(row[5])}
        except Exception:
            pass

    local = {
        "id": platform.node() or "local",
        "name": platform.node() or "This computer",
        "host": "local",
        "online": True,
        "os": platform.platform(),
        "cpu": {"usage_percent": cpu_percent, "physical_cores": physical, "logical_cores": logical, "frequency_mhz": (psutil.cpu_freq().current if psutil.cpu_freq() else None)},
        "memory": {"used_bytes": memory.used, "total_bytes": memory.total, "usage_percent": memory.percent},
        "disk": {"used_bytes": disk.used, "total_bytes": disk.total, "usage_percent": disk.percent},
        "network": {"bytes_sent": net.bytes_sent, "bytes_received": net.bytes_recv},
        "gpu": gpu,
    }
    # Remote hosts are opt-in. Each entry should be a JSON object with id, name, and telemetry_url.
    remote: list[dict[str, Any]] = []
    configured = os.getenv("COMMAND_CENTRE_SYSTEMS", "").strip()
    if configured:
        try:
            for system in json.loads(configured):
                if not isinstance(system, dict) or not system.get("telemetry_url"):
                    continue
                remote.append({"id": system.get("id", system.get("name", "remote")), "name": system.get("name", "Remote system"), "host": system.get("telemetry_url"), "online": None, "error": "Remote telemetry is not connected"})
        except (TypeError, json.JSONDecodeError):
            logger.warning("COMMAND_CENTRE_SYSTEMS is not valid JSON")
    updated_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    return {"updated_at": updated_at, "connection": {"state": "connected", "last_success_at": updated_at, "source": "Windows host telemetry"}, "systems": [local, *remote]}


@app.get("/api/windows/audio")
async def windows_audio_status():
    """Return the real Windows default audio endpoint state."""
    try:
        return await asyncio.to_thread(windows_audio.state)
    except (WorkerError, OSError) as exc:
        return {"available": False, "error": str(exc)}


@app.post("/api/windows/audio/volume")
async def windows_audio_volume(body: dict[str, Any] = Body(default={} )):
    try:
        value = float(body.get("value"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "value must be a number from 0 to 100") from exc
    try:
        return await asyncio.to_thread(windows_audio.set_volume, value)
    except WorkerError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/windows/audio/mute")
async def windows_audio_mute(body: dict[str, Any] = Body(default={} )):
    muted = body.get("muted")
    if not isinstance(muted, bool):
        raise HTTPException(400, "muted must be true or false")
    try:
        return await asyncio.to_thread(windows_audio.set_mute, muted)
    except WorkerError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/windows/media")
async def windows_media_control(body: dict[str, Any] = Body(default={} )):
    """Control the active Windows media session with system media keys."""
    action = str(body.get("action") or "").strip().lower()
    keys = {"play_pause": "media_play_pause", "next": "media_next", "previous": "media_previous", "stop": "media_stop"}
    key = keys.get(action)
    if not key:
        raise HTTPException(400, "action must be play_pause, next, previous, or stop")
    try:
        result = await asyncio.to_thread(input_control.send, "key", key=key)
        return {"ok": True, "action": action, "execution": "windows_media_key", **result}
    except WorkerError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/music")
async def api_music(request: Request):
    """The synced music player's queue, transport and speakers (deploy/music)."""
    return await asyncio.to_thread(music.state, request.headers.get("host"))


@app.get("/api/music/search")
async def api_music_search(q: str = ""):
    code, out = await asyncio.to_thread(music.search, q)
    if code != 200:
        raise HTTPException(code, (out or {}).get("error") or "search failed")
    return out


# -- GitHub stars watchlist (tenant-scoped; older EC2 thread build) --

@app.get("/api/github-stars")
async def api_github_stars(request: Request, refresh: bool = False):
    u = current_user(request)
    return await asyncio.to_thread(github_stars.list_repos, refresh, u["tenant_id"], bool(u["is_owner"]))


@app.post("/api/github-stars")
async def api_github_stars_add(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    url = str(body.get("url") or body.get("repo") or "").strip()
    if not url:
        raise HTTPException(400, "url is required")
    try:
        return await asyncio.to_thread(github_stars.add_repo, url, u["tenant_id"])
    except Exception as exc:
        raise HTTPException(400, str(exc)[:300])


@app.delete("/api/github-stars/{repo_id}")
async def api_github_stars_delete(request: Request, repo_id: str):
    u = current_user(request)
    try:
        return await asyncio.to_thread(github_stars.remove_repo, repo_id, u["tenant_id"], bool(u["is_owner"]))
    except KeyError:
        raise HTTPException(404, "Repo not found")


# -- GitHub repository analyzer (T3 Code reads the full source on EC2) --

@app.get("/api/repos/token")
async def api_repos_token():
    return github_repos.token_status()


@app.post("/api/repos/token")
async def api_repos_token_set(body: dict[str, Any] = Body(default={})):
    token = str(body.get("token") or "").strip()
    if not token:
        raise HTTPException(400, "token is required")
    github_repos.set_token(token)
    await publish(Event(type="repos.token", task_id="system", payload={"configured": True}))
    return github_repos.token_status()


@app.post("/api/repos/analyze", status_code=202)
async def api_repos_analyze(body: dict[str, Any] = Body(default={})):
    try:
        record = github_repos.create(str(body.get("url") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    asyncio.create_task(github_repos.run(record["id"]))
    return record


@app.get("/api/repos/jobs")
async def api_repos_jobs(limit: int = 30):
    return {"jobs": github_repos.jobs(limit)}


@app.get("/api/repos/jobs/{job_id}")
async def api_repos_job(job_id: str):
    record = github_repos.job(job_id)
    if not record:
        raise HTTPException(404, "Job not found")
    return record


# -- task event replay (agent-details streamed logs) --

@app.get("/api/tasks/{task_id}/events")
async def api_task_events(task_id: str, request: Request, after: int = 0):
    u = current_user(request)
    if task_id not in tasks:
        raise HTTPException(404, "Task not found")
    task = tasks[task_id]
    if not u["is_owner"] and task.tenant_id != u["tenant_id"]:
        raise HTTPException(404, "Task not found")
    events = task_logs_store.after(task_id, after)
    return {"events": events, "last_sequence": task_logs_store.sequence.get(task_id, 0), "retention": "session"}


# -- agent builder (disabled registration, never auto-start) --

_AGENT_SPECS: dict[str, dict[str, Any]] = {}


def _built_agents_file():
    return store.data_dir() / "built-agents.json"


def _save_built_agents():
    try:
        path = _built_agents_file()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_AGENT_SPECS, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        logger.warning("could not persist built agents: %s", exc)


def _agent_skill_path(spec: dict[str, Any]) -> Path:
    """Where OpenCode natively loads this agent's skill from.

    OpenCode discovers skills in <workspace>/.opencode/skills/<name>/SKILL.md
    (plus the global ~/.config/opencode/skills/). The worker runs threads in
    the per-profile workspace, so building an agent scaffolds its skill there
    next to its instructions — the correct loading path, no prompt injection
    of the instructions needed for discovery.
    """
    base = os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip()
    from .agents import _safe_segment

    workspace = Path(base) / _safe_segment(str(spec.get("tenant_id") or "local")) / _safe_segment(str(spec.get("owner_email") or "shared"))
    slug = re.sub(r"[^a-z0-9]+", "-", str(spec.get("name") or spec.get("id") or "agent").lower()).strip("-")[:48] or str(spec.get("id") or "agent")
    return workspace / ".opencode" / "skills" / slug / "SKILL.md"


def _yaml_scalar(value: Any, limit: int = 300) -> str:
    """One-line YAML double-quoted scalar (newlines collapsed, truncated)."""
    return json.dumps(" ".join(str(value or "").split())[:limit], ensure_ascii=False)


def _clean_agent_str_list(value: Any, field: str, pattern: str, maximum: int) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HTTPException(422, f"agent.{field}: must be a list of strings")
    if len(value) > maximum:
        raise HTTPException(422, f"agent.{field}: at most {maximum} entries")
    out: list[str] = []
    for item in value:
        s = str(item).strip()
        if not s or len(s) > 80 or "\n" in s or "\r" in s or not re.fullmatch(pattern, s):
            raise HTTPException(422, f"agent.{field}: invalid entry {s[:40]!r}")
        if s not in out:
            out.append(s)
    return out


def _structured_agent_fields(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate/normalize the OpenClaude-style structured agent-definition
    fields added in schema v1. All optional; absent fields get safe defaults
    so pre-existing built agents (loaded from disk) keep working unchanged.
    Enforcement note: the OpenCode CLI path has no per-thread restriction
    flags, so tool/MCP/limit fields are soft-enforced through the scaffolded
    SKILL.md + instructions prefix (see _write_agent_skill)."""
    tools = _clean_agent_str_list(spec.get("tools"), "tools", r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,79}", 64)
    disallowed_tools = _clean_agent_str_list(
        spec.get("disallowed_tools"), "disallowed_tools", r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,79}", 64)
    overlap = {t.lower() for t in tools} & {t.lower() for t in disallowed_tools}
    if overlap:
        raise HTTPException(422, f"agent.tools/disallowed_tools: overlapping entries {sorted(overlap)}")
    mcp_servers = _clean_agent_str_list(
        spec.get("mcp_servers"), "mcp_servers", r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}", 32)
    skills = [s.lower() for s in _clean_agent_str_list(
        spec.get("skills"), "skills", r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}", 32)]

    effort_raw = spec.get("effort")
    if effort_raw is None or effort_raw == "":
        effort: Any = None
    elif isinstance(effort_raw, bool):
        raise HTTPException(422, "agent.effort: must be low/medium/high/max or an integer budget")
    elif isinstance(effort_raw, int):
        if not 1 <= effort_raw <= 100000:
            raise HTTPException(422, "agent.effort: integer budget must be 1-100000")
        effort = effort_raw
    elif isinstance(effort_raw, str) and effort_raw.strip().lower() in {"low", "medium", "high", "max"}:
        effort = effort_raw.strip().lower()
    elif isinstance(effort_raw, str) and effort_raw.strip().lower() == "ultracode":
        raise HTTPException(422, "agent.effort: 'ultracode' is a session-only mode, not settable in an agent definition")
    else:
        raise HTTPException(422, "agent.effort: must be low/medium/high/max or an integer budget")

    def _choice(field: str, allowed: set[str], default: str) -> str:
        raw = spec.get(field)
        if raw is None or raw == "":
            return default
        value = str(raw).strip()
        if value not in allowed:
            raise HTTPException(422, f"agent.{field}: must be one of {sorted(allowed)}")
        return value

    def _positive_int(field: str) -> Any:
        raw = spec.get(field)
        if raw is None:
            return None
        if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= 1000:
            raise HTTPException(422, f"agent.{field}: must be an integer 1-1000")
        return raw

    background = spec.get("background")
    if background is not None and not isinstance(background, bool):
        raise HTTPException(422, "agent.background: must be a boolean")

    return {
        "tools": tools,
        "disallowed_tools": disallowed_tools,
        "mcp_servers": mcp_servers,
        "skills": skills,
        "effort": effort,
        "permission_mode": _choice(
            "permission_mode",
            {"inherit", "approval-required", "auto-accept-edits", "auto", "full-access"},
            "inherit",
        ),
        "memory_scope": _choice("memory_scope", {"none", "user", "project", "local"}, "none"),
        "isolation": _choice("isolation", {"none", "worktree"}, "none"),
        "background": bool(background),
        "max_turns": _positive_int("max_turns"),
        "max_steps": _positive_int("max_steps"),
        "when_to_use": " ".join(str(spec.get("when_to_use") or "").split())[:300],
    }


def _write_agent_skill(spec: dict[str, Any]) -> None:
    try:
        path = _agent_skill_path(spec)
        path.parent.mkdir(parents=True, exist_ok=True)
        slug = path.parent.name
        description = " ".join(str(spec.get("description") or spec.get("name") or slug).split())[:300]
        body = str(spec.get("instructions") or "").strip()
        # OpenClaude-style agent definition: frontmatter identity + explicit
        # tool allowlist from the spec (soft-enforced via instructions on the
        # CLI path, where opencode has no per-thread tool restriction flag).
        tools = spec.get("tools") if isinstance(spec.get("tools"), list) else []
        tools_line = ", ".join(str(t) for t in tools if str(t).strip()) or "all tools"
        disallowed = spec.get("disallowed_tools") if isinstance(spec.get("disallowed_tools"), list) else []
        mcp_servers = spec.get("mcp_servers") if isinstance(spec.get("mcp_servers"), list) else []
        preload_skills = spec.get("skills") if isinstance(spec.get("skills"), list) else []

        frontmatter = [
            "---",
            f"name: {_yaml_scalar(slug, 80)}",
            f"description: {_yaml_scalar(description)}",
        ]
        when_to_use = " ".join(str(spec.get("when_to_use") or "").split())[:300]
        if when_to_use:
            frontmatter.append(f"when_to_use: {_yaml_scalar(when_to_use)}")
        if tools:
            frontmatter.append(f"allowed-tools: {', '.join(str(t) for t in tools if str(t).strip())}")
        if disallowed:
            frontmatter.append(f"disallowed-tools: {', '.join(str(t) for t in disallowed if str(t).strip())}")
        if str(spec.get("model") or "").strip():
            frontmatter.append(f"model: {_yaml_scalar(str(spec.get('model')).strip(), 120)}")
        if spec.get("effort") is not None:
            frontmatter.append(f"effort: {_yaml_scalar(str(spec.get('effort')), 40)}")
        frontmatter.append("---")

        body_lines = [f"Tools: {tools_line}"]
        if disallowed:
            body_lines.append("Disallowed tools: " + ", ".join(str(t) for t in disallowed if str(t).strip()))
        body_lines.append(
            "MCP servers: " + (", ".join(str(s) for s in mcp_servers if str(s).strip()) or "host-configured"))
        body_lines.append(
            "Preloaded skills: " + (", ".join(str(s) for s in preload_skills if str(s).strip()) or "none"))
        limits = []
        if isinstance(spec.get("max_turns"), int) and not isinstance(spec.get("max_turns"), bool):
            limits.append(f"maxTurns={spec['max_turns']}")
        if isinstance(spec.get("max_steps"), int) and not isinstance(spec.get("max_steps"), bool):
            limits.append(f"maxSteps={spec['max_steps']}")
        if limits:
            body_lines.append("Limits: " + " ".join(limits))
        body_lines.append(
            "Permission mode: {}; Memory scope: {}; Isolation: {}; Background: {}".format(
                str(spec.get("permission_mode") or "inherit"),
                str(spec.get("memory_scope") or "none"),
                str(spec.get("isolation") or "none"),
                "true" if spec.get("background") else "false",
            ))
        content = "\n".join(frontmatter) + "\n\n" + "\n".join(body_lines) + f"\n\n{body}\n"
        path.write_text(content, encoding="utf-8")
    except Exception as exc:
        logger.warning("could not write agent skill for %s: %s", spec.get("id"), exc)


def _load_built_agents():
    try:
        rows = json.loads(_built_agents_file().read_text(encoding="utf-8"))
    except Exception:
        return
    for aid, spec in rows.items():
        if not isinstance(spec, dict) or not aid.startswith("built-"):
            continue
        _AGENT_SPECS[aid] = spec
        agents[aid] = Agent(
            id=aid, name=str(spec.get("name") or aid), kind=str(spec.get("kind") or "opencode"),
            description=str(spec.get("description") or ""),
            state=AgentState.idle if spec.get("enabled") else AgentState.stopped,
            enabled=bool(spec.get("enabled")), requires_approval=True,
        )
        _write_agent_skill(spec)


@app.post("/api/agents/build", status_code=202)
async def api_agents_build(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    u = current_user(request)
    spec = body.get("agent") if isinstance(body.get("agent"), dict) else {}
    name = str(spec.get("name") or "").strip()
    if not name or len(name) > 80:
        raise HTTPException(422, "agent.name: 1-80 characters")
    if body.get("schema_version") != 1 or body.get("action") != "build_agent":
        raise HTTPException(422, "schema_version 1 and action build_agent required")
    provider = str(spec.get("provider") or "ollama")
    if provider not in {"ollama", "codex", "claude", "opencode"}:
        raise HTTPException(422, "unsupported provider")
    instructions = str(spec.get("instructions") or "")[:8000]
    agent_id = "built-" + uuid.uuid4().hex[:12]
    # Name uniqueness within tenant
    if any(a.name == name and (_AGENT_SPECS.get(a.id, {}).get("tenant_id", "") == u["tenant_id"]) for a in agents.values()):
        raise HTTPException(409, "An agent with that name already exists")
    record = {
        "id": agent_id,
        "name": name,
        "kind": provider,
        "description": str(spec.get("description") or "")[:500],
        "instructions": instructions,
        "model": str(spec.get("model") or "")[:120],
        "machine_id": str(spec.get("machine_id") or "local")[:80],
        "tools": spec.get("tools") if isinstance(spec.get("tools"), list) else [],
        "provider": provider,
        "state": AgentState.stopped,
        "enabled": False,
        "requires_approval": True,
        "built": True,
        "created_at": time.time(),
        "tenant_id": u["tenant_id"],
        "owner_email": u["email"],
    }
    # Structured definition fields (OpenClaude-style): validated, normalized,
    # and persisted with the spec; replaces the raw free-form tools list.
    record.update(_structured_agent_fields(spec))
    _AGENT_SPECS[agent_id] = record
    _save_built_agents()
    _write_agent_skill(record)
    agents[agent_id] = Agent(
        id=agent_id, name=record["name"], kind=record["kind"],
        description=record["description"], state=AgentState.stopped,
        enabled=False, requires_approval=True,
    )
    request.state.audit_target = name
    request.state.audit_detail = {"provider": provider, "agent_id": agent_id}
    await publish(Event(type="agent.built", task_id="system", payload={"id": agent_id}))
    return {"id": agent_id, "status": "created" if not body.get("auto_start") else "queued"}


# -- mail provider (Gmail OAuth; 501 when unconfigured) --

def _mail_scope(request: Request) -> str | None:
    """Owner sees every account; a regular tenant only sees its own."""
    u = current_user(request)
    return None if u["is_owner"] else (u["tenant_id"] or "")


@app.get("/api/mail/accounts")
async def api_mail_accounts(request: Request):
    if not mail_provider.configured():
        return JSONResponse(status_code=501, content={"error": "Mail provider is not configured"})
    return {"accounts": mail_provider.accounts(_mail_scope(request))}


@app.post("/api/mail/connect")
async def api_mail_connect(request: Request, body: dict[str, Any] = Body(default={})):
    if not mail_provider.configured():
        return JSONResponse(status_code=501, content={"error": "Mail provider is not configured"})
    try:
        url = mail_provider.authorize_url(
            str(body.get("provider") or "gmail"), str(body.get("return_url") or ""),
            owner_id=current_user(request)["tenant_id"],
        )
    except RuntimeError as exc:
        return JSONResponse(status_code=422, content={"error": str(exc)})
    return {"authorize_url": url}


@app.get("/api/mail/callback")
async def api_mail_callback(code: str = "", state: str = ""):
    try:
        target = await asyncio.to_thread(mail_provider.callback, code, state)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    from fastapi.responses import RedirectResponse
    return RedirectResponse(target)


@app.get("/api/mail/messages")
async def api_mail_messages(request: Request, account_id: str = "", folder: str = "inbox", cursor: str | None = None, limit: int = 30):
    try:
        return await asyncio.to_thread(mail_provider.messages, account_id, folder, cursor, limit, _mail_scope(request))
    except KeyError:
        raise HTTPException(404, "Mail account not found")
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})


@app.post("/api/mail/messages/action")
async def api_mail_action(request: Request, body: dict[str, Any] = Body(default={})):
    try:
        return await asyncio.to_thread(
            mail_provider.action, str(body.get("account_id") or ""), str(body.get("message_id") or ""),
            str(body.get("op") or ""), _mail_scope(request),
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})


@app.get("/api/mail/messages/{message_id}/attachments/{attachment_id}")
async def api_mail_attachment(request: Request, message_id: str, attachment_id: str, account_id: str = ""):
    try:
        data, name = await asyncio.to_thread(
            mail_provider.attachment, account_id, message_id, attachment_id, _mail_scope(request),
        )
    except (KeyError, RuntimeError) as exc:
        raise HTTPException(404, str(exc))
    import mimetypes
    # User-derived filenames can contain CR/LF: strip anything that could
    # inject extra response headers (header injection).
    safe_name = "".join(ch for ch in name if ch.isprintable() and ch not in {'"', "\\"}).strip() or "attachment"
    return Response(content=data, media_type=mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})


@app.post("/api/mail/send")
async def api_mail_send(request: Request, body: dict[str, Any] = Body(default={})):
    try:
        return await asyncio.to_thread(
            mail_provider.send, str(body.get("account_id") or ""),
            [str(x) for x in (body.get("to") or [])],
            str(body.get("subject") or ""), str(body.get("body") or ""),
            body.get("reply_to_id"), _mail_scope(request),
        )
    except KeyError:
        raise HTTPException(404, "Mail account not found")
    except RuntimeError as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})


# -- share / QR / device invites --

@app.get("/api/share/info")
async def api_share_info():
    return share.info()


@app.get("/api/share/qr")
async def api_share_qr(text: str = ""):
    if not text:
        raise HTTPException(400, "text is required")
    if len(text) > 2048:
        raise HTTPException(413, "text too long")
    return {"qr": share.qr_data_url(text)}


@app.get("/api/invite/{code}")
async def api_invite_get(code: str):
    record = await asyncio.to_thread(cloud_db.get_invite, code)
    if not record:
        raise HTTPException(404, "Invite not found or already used")
    expires = record.get("expires_at")
    if expires:
        try:
            from datetime import datetime, timezone
            until = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
            if until.tzinfo is None:
                until = until.replace(tzinfo=timezone.utc)
            if until < datetime.now(timezone.utc):
                raise HTTPException(410, "This invite has expired")
        except ValueError:
            pass
    if record.get("used_at"):
        raise HTTPException(410, "This invite has already been used")
    return {"code": code, "expires_at": expires, "machine_label": record.get("machine_label", "")}


@app.post("/api/invite/create")
async def api_invite_create(body: dict[str, Any] = Body(default={})):
    try:
        return await asyncio.to_thread(share.create_invite, int(body.get("expires_minutes", 1440)))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))
    except urllib.error.URLError as exc:
        raise HTTPException(502, f"Hub unavailable: {exc}")


# -- account auth via Supabase (legacy; Clerk is the target IdP) --

_AUTH_HITS: dict[str, tuple[float, int]] = {}


def _auth_rate_limit(request: Request, bucket: str, limit: int = 10, window: float = 60.0) -> None:
    """Throttle credential endpoints per client IP (in-process).

    Multi-instance deployments should back this with Redis; this still stops
    brute force against a single-process intranet deployment.
    """
    client = request.client.host if request.client else "unknown"
    key = f"{bucket}:{client}"
    now = time.monotonic()
    start, count = _AUTH_HITS.get(key, (now, 0))
    if now - start >= window:
        start, count = now, 0
    count += 1
    _AUTH_HITS[key] = (start, count)
    if count > limit:
        raise HTTPException(429, "Too many attempts. Try again shortly.")


@app.post("/api/account/signup")
async def api_account_signup(request: Request, body: dict[str, Any] = Body(default={})):
    _auth_rate_limit(request, "signup")
    email = str(body.get("email") or "").strip()
    password = str(body.get("password") or "")
    if "@" not in email or len(password) < 8:
        raise HTTPException(422, "A valid email and a password of at least 8 characters are required")
    try:
        status, data = await asyncio.to_thread(cloud_db.signup, email, password, str(body.get("display_name") or ""))
    except Exception as exc:
        return JSONResponse(status_code=503, content={"error": f"Account storage unavailable: {str(exc)[:160]}"})
    if status >= 400:
        return JSONResponse(status_code=status, content={"error": data.get("msg") or data.get("message") or "Signup failed"})
    return data


@app.post("/api/account/login")
async def api_account_login(request: Request, body: dict[str, Any] = Body(default={})):
    _auth_rate_limit(request, "login")
    email = str(body.get("email") or "").strip()
    password = str(body.get("password") or "")
    try:
        status, data = await asyncio.to_thread(cloud_db.login, email, password)
    except Exception as exc:
        return JSONResponse(status_code=503, content={"error": f"Account storage unavailable: {str(exc)[:160]}"})
    if status >= 400:
        return JSONResponse(status_code=status, content={"error": data.get("msg") or data.get("message") or "Sign in failed"})
    return data


@app.get("/api/account")
async def api_account(authorization: str | None = Header(default=None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Not signed in")
    try:
        status, data = await asyncio.to_thread(cloud_db.user, token)
    except Exception:
        raise HTTPException(503, "Account storage is not available")
    if status != 200:
        raise HTTPException(401, "Session expired")
    return data


@app.get("/api/logs")
async def api_logs(limit: int = 100):
    try:
        status, rows = await asyncio.to_thread(
            cloud_db._request, "GET", "/rest/v1/hivedeck_logs",
            None, True, {"select": "ts,source,level,message,metadata", "order": "ts.desc", "limit": str(max(1, min(limit, 500)))})
    except Exception as exc:
        return {"logs": [], "error": f"Cloud logs unavailable: {str(exc)[:160]}"}
    if status != 200:
        return {"logs": [], "error": "Log table is not available yet"}
    return {"logs": rows}


@app.get("/api/system/services")
async def api_system_services():
    """A compact catalog of Hivedeck services for chat agents."""
    return service_catalog.catalog()


@app.get("/api/music/devices")
async def api_music_devices():
    """The Windows outputs snapclient can play through, and the selected one."""
    return await asyncio.to_thread(snapclient_control.status)


@app.post("/api/music/device")
async def api_music_set_device(body: dict[str, Any] = Body(default={})):
    try:
        return await asyncio.to_thread(
            snapclient_control.set_device, str(body.get("device") or body.get("id") or "")
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/music")
async def api_music_action(body: dict[str, Any] = Body(default={})):
    code, out = await asyncio.to_thread(music.apply, body)
    if code != 200:
        raise HTTPException(code, (out or {}).get("error") or "music action failed")
    return out


@app.get("/api/lights")
async def api_lights(request: Request):
    """Bojia / MohuanLED light state."""
    require_owner(request)
    return await asyncio.to_thread(lights.view)


@app.post("/api/lights")
async def api_lights_action(request: Request, body: dict[str, Any] = Body(default={})):
    require_owner(request)
    result = await asyncio.to_thread(lights.apply, body)
    if not result.get("ok", True):
        raise HTTPException(502, result.get("error") or result.get("output") or "light action failed")
    return result


@app.get("/api/work/projects")
async def api_work_projects():
    return {"projects": await asyncio.to_thread(work.list_projects)}


@app.get("/api/blueprints")
async def api_blueprints():
    return {"blueprints": await asyncio.to_thread(blueprints.list_blueprints)}


@app.get("/api/blueprint-templates")
async def api_blueprint_templates():
    return {"templates": await asyncio.to_thread(blueprints.templates)}


@app.get("/api/blueprint-templates/{name}")
async def api_blueprint_template(name: str):
    try:
        return await asyncio.to_thread(blueprints.template, name)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/blueprints/status")
async def api_blueprint_status(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(
            blueprints.set_status,
            str(body.get("key") or body.get("id") or ""),
            str(body.get("node") or ""),
            str(body.get("status") or ""),
        )
        await publish(Event(type="blueprint.status", task_id="system", payload=result))
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/blueprints/{blueprint_id}")
async def api_blueprint(blueprint_id: str):
    try:
        return await asyncio.to_thread(blueprints.get_blueprint, blueprint_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/blueprints")
async def api_save_blueprint(body: dict[str, Any] = Body(default={} )):
    try:
        result = await asyncio.to_thread(blueprints.save_blueprint, body)
        await publish(Event(type="blueprint.saved", task_id="system", payload={"blueprint_id": result["id"], "name": result["blueprint"].get("name")}))
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/work/projects")
async def api_work_create_project(body: dict[str, Any] = Body(default={} )):
    try:
        project = await asyncio.to_thread(work.create_project, str(body.get("name") or ""), str(body.get("root") or ""))
        await publish(Event(type="work.project_created", task_id="system", payload={"project": project}))
        return project
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/work/entries")
async def api_work_entries(project_id: str | None = None):
    return {"entries": await asyncio.to_thread(work.list_entries, project_id)}


@app.post("/api/work/projects/{project_id}/timer")
async def api_work_start_timer(project_id: str, body: dict[str, Any] = Body(default={} )):
    try:
        entry = await asyncio.to_thread(work.start_entry, project_id, str(body.get("note") or ""))
        await publish(Event(type="work.timer_started", task_id="system", payload={"entry": entry}))
        return entry
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/work/entries/{entry_id}/stop")
async def api_work_stop_timer(entry_id: str):
    try:
        entry = await asyncio.to_thread(work.stop_entry, entry_id)
        await publish(Event(type="work.timer_stopped", task_id="system", payload={"entry": entry}))
        return entry
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# -- Work tasks (page + token-scoped /api/v1) --

def _v1_authorized(authorization: str | None) -> bool:
    if not authorization or not authorization.startswith("Bearer "):
        return False
    return work.api_token_matches(authorization[7:].strip())


def _v1_error(status: int, message: str) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(status_code=status, content={"error": message}, headers=headers)


def _local_or_paired(request: Request, authorization: str | None) -> bool:
    client_host = request.client.host if request.client else ""
    return client_host in {"127.0.0.1", "::1", "localhost"} or remote_access_authorized(
        authorization, None, request.cookies.get("command_centre_remote_token")
    )


@app.get("/api/work/tasks")
async def api_work_tasks(
    project: str | None = None,
    status: str | None = None,
    q: str | None = None,
    open: str | None = None,
    today: str | None = None,
):
    try:
        tasks = await asyncio.to_thread(work.list_tasks, project, status, q, (open or "").lower() in {"1", "true", "yes"}, today)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"tasks": tasks}


@app.post("/api/work/tasks/action")
async def api_work_tasks_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(work.apply, body)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"work.{str(body.get('op') or 'tasks')}", task_id="system", payload={"tasks": len(result["tasks"])}))
    return result


@app.get("/api/work/api-token")
async def api_work_api_token(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(403, "The work API token is revealed only on the Windows host or an authenticated paired browser")
    token = await asyncio.to_thread(work.api_token, True)
    return {"token": token, "file": work.token_file(), "fingerprint": work.token_fingerprint()}


@app.post("/api/work/api-token/rotate")
async def api_work_api_token_rotate(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(403, "The work API token can be rotated only on the Windows host or an authenticated paired browser")
    try:
        return await asyncio.to_thread(work.rotate_api_token)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/v1/projects")
async def api_v1_projects(authorization: str | None = Header(default=None)):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    return {"projects": await asyncio.to_thread(work.api_projects)}


@app.get("/api/v1/tasks")
async def api_v1_tasks(
    project: str | None = None,
    status: str | None = None,
    q: str | None = None,
    open: str | None = None,
    today: str | None = None,
    authorization: str | None = Header(default=None),
):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    try:
        tasks = await asyncio.to_thread(work.list_tasks, project, status, q, (open or "").lower() in {"1", "true", "yes"}, today)
    except LookupError as exc:
        return _v1_error(404, str(exc))
    except ValueError as exc:
        return _v1_error(400, str(exc))
    return {"tasks": tasks}


@app.post("/api/v1/tasks")
async def api_v1_add_task(body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    try:
        result = await asyncio.to_thread(work.api_add, body)
    except LookupError as exc:
        return _v1_error(404, str(exc))
    except ValueError as exc:
        return _v1_error(400, str(exc))
    await publish(Event(type="work.task_saved", task_id="system", payload={"task_id": result["task"]["id"], "created": result["created"]}))
    return JSONResponse(status_code=201 if result["created"] else 200, content=result)


@app.patch("/api/v1/tasks/{task_id}")
async def api_v1_update_task(task_id: str, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    try:
        task = await asyncio.to_thread(work.api_update, task_id, body)
    except LookupError as exc:
        return _v1_error(404, str(exc))
    except ValueError as exc:
        return _v1_error(400, str(exc))
    await publish(Event(type="work.task_saved", task_id="system", payload={"task_id": task["id"], "created": False}))
    return {"task": task}


@app.post("/api/v1/tasks/{task_id}/done")
async def api_v1_done_task(task_id: str, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    source = body.get("source") if isinstance(body, dict) else None
    try:
        task = await asyncio.to_thread(work.api_update, task_id, {"source": source}, True)
    except LookupError as exc:
        return _v1_error(404, str(exc))
    except ValueError as exc:
        return _v1_error(400, str(exc))
    await publish(Event(type="work.task_done", task_id="system", payload={"task_id": task["id"]}))
    return {"task": task}


@app.post("/api/v1/tasks/{task_id}/note")
async def api_v1_note_task(task_id: str, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _v1_authorized(authorization):
        return _v1_error(401, "needs Authorization: Bearer <token from the Work tab>")
    text = body.get("text") if isinstance(body, dict) else None
    source = body.get("source") if isinstance(body, dict) else None
    try:
        task = await asyncio.to_thread(work.api_update, task_id, {"source": source}, False, text)
    except LookupError as exc:
        return _v1_error(404, str(exc))
    except ValueError as exc:
        return _v1_error(400, str(exc))
    await publish(Event(type="work.task_noted", task_id="system", payload={"task_id": task["id"]}))
    return {"task": task}



@app.get("/api/payments")
async def api_payments():
    return await asyncio.to_thread(payments.view)


@app.post("/api/payments/action")
async def api_payments_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(payments.apply, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"payments.{str(body.get('op') or 'update')}", task_id="system", payload={"result": result}))
    return result


@app.get("/api/spending")
async def api_spending(days: int = 62):
    return await asyncio.to_thread(spending.view, days)


@app.post("/api/spending/import")
async def api_spending_import(body: dict[str, Any] = Body(default={})):
    text = body.get("csv")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(400, "csv must be a non-empty string")
    try:
        result = await asyncio.to_thread(spending.import_csv, text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type="spending.imported", task_id="system", payload={"added": result["added"], "duplicates": result["duplicates"]}))
    return result


@app.post("/api/spending/action")
async def api_spending_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(spending.apply, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"spending.{str(body.get('op') or 'update')}", task_id="system", payload={"result": result}))
    return result


@app.get("/api/hours")
async def api_hours(days: int = 14):
    return await asyncio.to_thread(hours.view, days)


@app.post("/api/hours/action")
async def api_hours_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(hours.apply, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"hours.{str(body.get('action') or 'update')}", task_id="system", payload={"result": result}))
    return result


@app.get("/api/devices")
async def api_devices(request: Request):
    u = current_user(request)
    tok = devices.set_tenant(u["tenant_id"])
    try:
        return await asyncio.to_thread(devices.view)
    finally:
        devices.reset_tenant(tok)


@app.get("/api/ps5/library")
async def api_ps5_library(request: Request, refresh: bool = False):
    """PSN game library for the PlayStation tab (uses the locally saved token)."""
    u = current_user(request)
    try:
        tok = ps5.set_tenant(u["tenant_id"])
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(ps5.library, refresh), timeout=90
            )
        finally:
            ps5.reset_tenant(tok)
    except ps5.PS5Error as exc:
        raise HTTPException(exc.code, str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(504, "PlayStation Network library lookup timed out. Try Refresh again.") from exc


@app.get("/api/ps5")
async def api_ps5(request: Request):
    """PlayStation 5 power state, pairing and capabilities over the local network."""
    u = current_user(request)
    return await asyncio.to_thread(ps5.view, False, u["tenant_id"])


@app.post("/api/ps5/action")
async def api_ps5_action(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        result = await asyncio.to_thread(ps5.apply, body, u["tenant_id"])
    except ps5.PS5Error as exc:
        raise HTTPException(exc.code, str(exc)) from exc
    await publish(Event(type=f"ps5.{str(body.get('op') or 'refresh')}", task_id="system", payload={"result": result, "tenant_id": u["tenant_id"]}))
    return result


@app.post("/api/devices/action")
async def api_devices_action(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    tok = devices.set_tenant(u["tenant_id"])
    try:
        try:
            result = await asyncio.to_thread(devices.apply, body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        await publish(Event(type=f"devices.{str(body.get('op') or 'update')}", task_id="system", payload={"result": result, "tenant_id": u["tenant_id"]}))
        return result
    finally:
        devices.reset_tenant(tok)


@app.get("/api/review")
async def api_review(folder: str | None = None):
    return await asyncio.to_thread(review_inbox.view, folder)


@app.post("/api/review/items", status_code=201)
async def api_review_add(body: dict[str, Any] = Body(default={})):
    try:
        item = await asyncio.to_thread(review_inbox.add, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type="review.received", task_id="system", payload={"review_id": item["id"], "subject": item["subject"]}))
    return item


@app.post("/api/review/action")
async def api_review_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(review_inbox.apply, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"review.{str(body.get('op') or 'update')}", task_id="system", payload={"result": result}))
    return result


@app.get("/api/review/{item_id}")
async def api_review_item(item_id: str):
    try:
        return await asyncio.to_thread(review_inbox.get_item, item_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/review/{item_id}/files/{name}")
async def api_review_file(item_id: str, name: str):
    from urllib.parse import quote

    try:
        content, _sender = await asyncio.to_thread(review_inbox.attachment, item_id, name)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(content=content, media_type="application/octet-stream", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.get("/api/servers")
async def api_servers():
    return await asyncio.to_thread(servers.view)


@app.post("/api/servers/action")
async def api_servers_action(body: dict[str, Any] = Body(default={})):
    try:
        result = await asyncio.to_thread(servers.apply, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await publish(Event(type=f"servers.{str(body.get('op') or 'update')}", task_id="system", payload={"result": result}))
    return result


@app.post("/api/docker/action")
async def docker_action(body: dict[str, Any]):
    """Run a docker action: list, inspect, pause, unpause, stats."""
    import subprocess
    import json
    action = body.get("action", "")
    if action not in {"list", "inspect", "pause", "unpause", "restart", "stats"}:
        raise HTTPException(400, f"Unknown docker action. Must be one of: list, inspect, pause, unpause, restart, stats")
    try:
        if action == "list":
            result = subprocess.run(
                ["docker", "ps", "--all", "--format", "{{.ID}} {{.Names}} {{.Status}}"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker command failed")
            containers = []
            for line in result.stdout.strip().splitlines():
                if not line:
                    continue
                parts = line.split(" ", 2)
                containers.append({"id": parts[0] if len(parts) > 0 else "", "name": parts[1] if len(parts) > 1 else "", "status": parts[2] if len(parts) > 2 else ""})
            return {"action": "list", "containers": containers}
        elif action == "inspect":
            container_id = body.get("container_id", "")
            if not container_id:
                raise HTTPException(400, "container_id is required")
            result = subprocess.run(
                ["docker", "inspect", "--format", "{{json .State}} {{.Name}}", container_id],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker inspect failed")
            return {"action": "inspect", "output": result.stdout}
        elif action == "pause":
            container_id = body.get("container_id", "")
            if not container_id:
                raise HTTPException(400, "container_id is required")
            result = subprocess.run(["docker", "pause", container_id], capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker pause failed")
            return {"action": "pause", "container_id": container_id, "success": True}
        elif action == "unpause":
            container_id = body.get("container_id", "")
            if not container_id:
                raise HTTPException(400, "container_id is required")
            result = subprocess.run(["docker", "unpause", container_id], capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker unpause failed")
            return {"action": "unpause", "container_id": container_id, "success": True}
        elif action == "restart":
            container_id = body.get("container_id", "")
            if not container_id:
                raise HTTPException(400, "container_id is required")
            result = subprocess.run(["docker", "restart", container_id], capture_output=True, text=True, timeout=60)
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker restart failed")
            await publish(Event(type="docker.restarted", task_id="system", payload={"container_id": str(container_id)}))
            return {"action": "restart", "container_id": container_id, "success": True, "output": result.stdout.strip()}
        elif action == "stats":
            result = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}} {{.NetIO}} {{.BlockIO}}"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                raise HTTPException(500, result.stderr or "Docker stats failed")
            stats = []
            for line in result.stdout.strip().splitlines():
                if not line:
                    continue
                parts = line.split(" ", 4)
                stats.append({"name": parts[0] if len(parts) > 0 else "", "cpu_percent": parts[1] if len(parts) > 1 else "0", "mem_usage": parts[2] if len(parts) > 2 else "0", "net_io": parts[3] if len(parts) > 3 else "0", "block_io": parts[4] if len(parts) > 4 else "0"})
            return {"action": "stats", "stats": stats}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


# ΓöÇΓöÇ ChatGPT research activity tracking ΓöÇΓöÇ
class ChatGPTResearchTracker:
    """Track research activity from ChatGPT/OpenAI accounts."""
    
    def __init__(self) -> None:
        self.openai_api_key = os.getenv("OPEN_ROUTER_API_KEY") or os.getenv("OPENAI_API_KEY", "")
        self.research_queries: list[dict[str, Any]] = []
        self._last_check = 0
    
    async def check_recent_research(self) -> list[dict[str, Any]]:
        """Check for recent ChatGPT research activity.
        
        Note: This requires OPEN_ROUTER_API_KEY or OPENAI_API_KEY set env vars.
        In production, you'd integrate with OpenAI's usage API or ChatGPT history.
        """
        results = []
        if not self.openai_api_key:
            return results
        
        # Placeholder: In a real implementation, you would:
        # 1. Query OpenAI's usage/billing API for recent completions
        # 2. Check ChatGPT search history if available
        # 3. Look at recent conversations/sessions
        # For now, we return available metadata
        results.append({
            "source": "openai_api_key_configured",
            "has_key": bool(self.openai_api_key),
            "note": "Set OPEN_ROUTER_API_KEY or OPENAI_API_KEY to enable actual research tracking",
        })
        return results


tracker = ChatGPTResearchTracker()


@app.get("/api/chatgpt/research")
async def chatgpt_research():
    """Check if research was done on ChatGPT about specific topics."""
    import time
    # Accept optional topic parameter via query string (not used yet, placeholder)
    # We'll just return the current state
    results = await tracker.check_recent_research()
    return {"tracker_status": "configured" if tracker.openai_api_key else "no_key", "recent_research": results}


@app.get("/api/system/status")
async def system_status():
    """Get comprehensive system status including agent and process monitoring."""
    import time
    
    # Codex process status
    codex_worker = CodexWorker()
    codex_info = codex_worker.get_process_info()
    
    # Ollama status
    ollama_worker = OllamaWorker()
    ollama_enabled = ollama_worker.enabled
    ollama_model = ollama_worker.model
    
    # Proxy status
    proxy_worker = ProxyWorker()
    proxy_enabled = proxy_worker.enabled
    
    # Agent states
    agent_details = {}
    for agent_id, agent in agents.items():
        if agent_id not in PUBLIC_AGENT_IDS:
            continue
        agent_details[agent_id] = {
            "id": agent.id,
            "name": agent.name,
            "kind": agent.kind,
            "state": agent.state.value,
            "description": agent.description,
            "requires_approval": agent.requires_approval,
        }
    
    # ChatGPT API key status
    openai_key = os.getenv("OPEN_ROUTER_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    
    return {
        "codex": {
            "enabled": codex_worker.enabled,
            "running": codex_info["running"],
            "process_info": codex_info,
        },
        "ollama": {
            "enabled": ollama_enabled,
            "model": ollama_model,
        },
        "proxy": {
            "enabled": proxy_enabled,
        },
        "agents": agent_details,
        "openai_api_key_configured": bool(openai_key),
    }


_OPENCODE_MODELS_CACHE: tuple[float, list[str]] = (0.0, [])


def _discover_opencode_models() -> list[str]:
    """All models the host's opencode binary advertises (cached 10 min).

    Falls back to env + in-repo defaults when the binary is unavailable
    (e.g. local dev without opencode installed).
    """
    global _OPENCODE_MODELS_CACHE
    now = time.monotonic()
    cached_at, cached = _OPENCODE_MODELS_CACHE
    if cached and now - cached_at < 600:
        return list(cached)
    # Primary source: T3 Code's own provider cache (older EC2 thread build).
    try:
        from . import provider_models

        cached_models = [
            m for m in (provider_models.models("opencode").get("models") or [])
            if isinstance(m, str) and m.startswith("opencode/")
        ]
        if cached_models:
            _OPENCODE_MODELS_CACHE = (now, list(cached_models))
            return list(cached_models)
    except Exception as exc:
        logger.info("provider model cache unavailable: %s", exc)
    models: list[str] = []
    binary = os.getenv("COMMAND_CENTRE_OPENCODE_BIN", "").strip()
    if not binary:
        import shutil

        binary = shutil.which("opencode") or "/home/ubuntu/.opencode/bin/opencode"
    try:
        import subprocess

        result = subprocess.run([binary, "models"], capture_output=True, text=True, timeout=20)
        if result.returncode == 0:
            for line in (result.stdout or "").splitlines():
                slug = line.strip()
                if slug.startswith("opencode/") and " " not in slug:
                    models.append(slug)
    except Exception as exc:
        logger.info("opencode model discovery failed: %s", exc)
    if not models:
        models = [m.strip() for m in os.getenv("COMMAND_CENTRE_OPENCODE_MODELS", "").split(",") if m.strip()]
        for candidate in ("opencode/iceman-free", "opencode/hy4-flash-free"):
            if candidate not in models:
                models.append(candidate)
    _OPENCODE_MODELS_CACHE = (now, list(models))
    return models


@app.get("/api/agents/config")
async def agents_config(request: Request):
    """Built-agent settings for the Agent Playground (tenant-scoped)."""
    u = current_user(request)
    rows = []
    for aid, spec in _AGENT_SPECS.items():
        if u["is_owner"] or (spec.get("tenant_id") or "") == u["tenant_id"]:
            rows.append({
                "id": aid,
                "name": spec.get("name") or aid,
                "description": spec.get("description") or "",
                "instructions": spec.get("instructions") or "",
                "model": spec.get("model") or "",
                "provider": spec.get("provider") or spec.get("kind") or "ollama",
                "tools": spec.get("tools") or [],
                "enabled": bool(spec.get("enabled")),
                "tenant_id": spec.get("tenant_id") or "",
            })
    # Provider catalog for the playground composer. OpenCode is a first-class
    # provider: its models come from env + the known free defaults in-repo.
    oc_default = os.getenv("COMMAND_CENTRE_OPENCODE_MODEL", "opencode/iceman-free").strip()
    oc_models = await asyncio.to_thread(_discover_opencode_models)
    if oc_default and oc_default not in oc_models:
        oc_models.insert(0, oc_default)
    # Built agents may also carry provider models worth offering.
    for spec in _AGENT_SPECS.values():
        m = str(spec.get("model") or "").strip()
        if m and (spec.get("provider") == "opencode" or spec.get("kind") == "opencode") and m not in oc_models:
            oc_models.append(m)
    # System OpenCode agent pseudo-config so the playground always has an
    # OpenCode row (with its model catalog) even with no built agents.
    rows.insert(0, {
        "id": "opencode",
        "name": "OpenCode (T3 Code)",
        "description": "Real T3 Code / OpenCode agent on this host",
        "instructions": "",
        "model": oc_default,
        "models": oc_models,
        "provider": "opencode",
        "kind": "opencode",
        "tools": [],
        "enabled": True,
        "tenant_id": "",
    })
    for row in rows:
        if row.get("provider") == "opencode" or row.get("id") == "opencode":
            row.setdefault("models", oc_models)
            row["kind"] = "opencode"
    return {
        "agents": rows,
        "providers": {
            "opencode": {"models": oc_models, "default_model": oc_default},
        },
        "default_opencode_model": oc_default,
    }


@app.patch("/api/agents/{agent_id}/settings")
async def agent_settings(agent_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    """Update a built agent's role/system prompt/skills from the playground."""
    u = current_user(request)
    spec = _AGENT_SPECS.get(agent_id)
    if not isinstance(spec, dict):
        raise HTTPException(404, "Unknown built agent")
    if not u["is_owner"] and (spec.get("tenant_id") or "") != u["tenant_id"]:
        raise HTTPException(404, "Unknown built agent")
    for key in ("name", "description", "instructions", "model"):
        if key in body:
            spec[key] = str(body.get(key) or "")[:8000 if key == "instructions" else 500]
    if "tools" in body and isinstance(body.get("tools"), list):
        spec["tools"] = [str(t)[:80] for t in body["tools"]][:40]
    if "enabled" in body:
        spec["enabled"] = bool(body.get("enabled"))
        if agent_id in agents:
            agents[agent_id].enabled = spec["enabled"]
            agents[agent_id].state = AgentState.idle if spec["enabled"] else AgentState.stopped
            agents[agent_id].name = str(spec.get("name") or agent_id)
            agents[agent_id].description = str(spec.get("description") or "")
    _save_built_agents()
    _write_agent_skill(spec)
    return {"ok": True, "agent": {"id": agent_id, **{k: spec.get(k) for k in ("name","description","instructions","model","provider","tools","enabled")}}}


@app.get("/api/agents/detailed")
async def detailed_agents():
    """Get detailed public adapter status and Docker integration."""
    import subprocess
    
    docker_status_result = "unknown"
    try:
        result = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            docker_status_result = result.stdout.strip().splitlines() if result.stdout.strip() else []
    except Exception:
        pass
    
    detailed = []
    for agent_id, agent in agents.items():
        if agent_id not in PUBLIC_AGENT_IDS:
            continue
        # Check if Codex worker can run
        codex_enabled = os.getenv("COMMAND_CENTRE_CODEX_ENABLED", "false").lower() == "true"
        detailed.append({
            "id": agent.id,
            "name": agent.name,
            "kind": agent.kind,
            "state": agent.state.value,
            "description": agent.description,
            "requires_approval": agent.requires_approval,
            "codex_enabled": codex_enabled,
            "docker_containers_running": len(docker_status_result) if isinstance(docker_status_result, list) else 0,
        })
    return {"agents": detailed, "docker_status": docker_status_result}


@app.post("/api/tools/proposals", status_code=202)
async def propose_tool(body: ToolProposal):
    known = {item["name"]: item for item in local_tool_catalog()}
    spec = known.get(body.tool)
    if not spec:
        raise HTTPException(400, "Unknown tool")
    proposal_id = str(uuid.uuid4())
    tool_proposals[proposal_id] = body
    if requires_approval(body):
        return {"id": proposal_id, "status": "awaiting_approval", "tool": body.tool, "arguments": body.arguments, "approval_required": True}
    try:
        result = await execute_local_tool(body)
        return {"id": proposal_id, "status": "completed", "tool": body.tool, "result": result, "approval_required": False}
    except WorkerError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/tools/proposals/{proposal_id}/approval")
async def approve_tool(proposal_id: str, body: ApprovalDecision):
    proposal = tool_proposals.pop(proposal_id, None)
    if proposal is None:
        raise HTTPException(404, "Unknown or already decided proposal")
    if not body.approved:
        return {"id": proposal_id, "status": "rejected", "tool": proposal.tool}
    try:
        result = await execute_local_tool(proposal)
        return {"id": proposal_id, "status": "completed", "tool": proposal.tool, "result": result}
    except WorkerError as exc:
        return {"id": proposal_id, "status": "failed", "tool": proposal.tool, "error": str(exc)}


@app.post("/api/agents/{agent_id}/start", response_model=Agent)
async def start_agent(agent_id: str, request: Request):
    u = current_user(request)
    if agent_id not in agents:
        raise HTTPException(404, "Unknown agent")
    spec = _AGENT_SPECS.get(agent_id, {})
    if spec.get("built") and not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
        raise HTTPException(404, "Unknown agent")
    agents[agent_id].state = AgentState.idle
    if spec.get("built"):
        agents[agent_id].enabled = True
        spec["enabled"] = True
        _save_built_agents()
        prompt = (
            f"You are agent {spec.get('name')}. Follow these instructions:\n"
            f"{spec.get('instructions', '')}\n\n"
            "Available Hivedeck tools and tabs are in the deck context. "
            "Use the Hivedeck MCP tools to control machines, music, lights, PS5 and n8n. "
            "When a workflow needs an AI model, use the existing n8n OpenRouter instance "
            "credential named 'n8n Assistant model' with an OpenRouter model. Never ask for "
            "a new API key. Report progress through task events."
        )
        task = Task(
            id=str(uuid.uuid4()), prompt=prompt, agent_id=agent_id,
            status="queued", mode="opencode",
            reason=f"Starting built {spec.get('provider', 'opencode')} agent.", plan=[],
            tenant_id=u["tenant_id"], owner_email=u["email"],
        )
        tasks[task.id] = task
        launch_job(task.id, execute(task.id))
        await publish(Event(type="agent.started", task_id=task.id,
                            payload={"agent_id": agent_id, "name": spec.get("name")}))
    return agents[agent_id]


@app.delete("/api/agents/{agent_id}")
async def delete_agent(agent_id: str, request: Request):
    """Remove a built agent permanently. Registered/preview agents cannot be deleted."""
    u = current_user(request)
    spec = _AGENT_SPECS.get(agent_id)
    if not spec or not spec.get("built"):
        raise HTTPException(404, "Built agent not found")
    if not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
        raise HTTPException(404, "Built agent not found")
    agents.pop(agent_id, None)
    _AGENT_SPECS.pop(agent_id, None)
    _save_built_agents()
    try:
        skill_path = _agent_skill_path(spec)
        if skill_path.exists():
            skill_path.unlink()
    except Exception:
        pass
    # Clean up the deleted agent's playground conversations + T3 thread
    # mappings for the caller's tenant so orphan rows don't linger in the list.
    try:
        data = store.read_json("playground_conversations.json", {}) or {}
        if isinstance(data, dict):
            tenant_rows = dict(data.get(spec.get("tenant_id", "") or u["tenant_id"]) or {})
            if tenant_rows.pop(agent_id, None) is not None:
                data[spec.get("tenant_id", "") or u["tenant_id"]] = tenant_rows
                store.write_json("playground_conversations.json", data)
    except Exception:
        pass
    try:
        threads = store.read_json("t3_agent_threads.json", {}) or {}
        if isinstance(threads, dict):
            doomed = [k for k in threads if _thread_key_owner(str(k))[1] == agent_id]
            for key in doomed:
                threads.pop(key, None)
            if doomed:
                store.write_json("t3_agent_threads.json", threads)
    except Exception:
        pass
    return {"ok": True, "id": agent_id}


@app.post("/api/agents/{agent_id}/stop", response_model=Agent)
async def stop_agent(agent_id: str, request: Request):
    u = current_user(request)
    if agent_id not in agents:
        raise HTTPException(404, "Unknown agent")
    spec = _AGENT_SPECS.get(agent_id, {})
    if spec.get("built") and not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
        raise HTTPException(404, "Unknown agent")
    agents[agent_id].state = AgentState.stopped
    return agents[agent_id]


@app.get("/api/swarm/status")
async def swarm_status():
    """Return whether the whole swarm is paused."""
    active = [t for t in tasks.values() if t.status in {"routing", "queued", "running", "awaiting_approval"}]
    return {"paused": swarm_paused, "active_tasks": len(active)}


@app.post("/api/swarm/pause")
async def swarm_pause():
    """Pause the swarm: block new dispatches and stop active jobs."""
    global swarm_paused
    swarm_paused = True
    cancelled = 0
    for task in list(tasks.values()):
        if task.status in {"routing", "queued", "running", "awaiting_approval"}:
            job = running_jobs.get(task.id)
            if job and not job.done():
                job.cancel()
            task.status = "cancelled"
            task.error = "Paused by operator"
            cancelled += 1
            await publish(Event(type="task.cancelled", task_id=task.id))
    return {"paused": True, "cancelled": cancelled}


@app.post("/api/swarm/resume")
async def swarm_resume():
    """Resume the swarm so new tasks can be dispatched again."""
    global swarm_paused
    swarm_paused = False
    return {"paused": False}


@app.post("/api/tasks", response_model=Task, status_code=202)
async def create_task(body: TaskCreate, request: Request):
    global swarm_paused
    u = current_user(request)
    if swarm_paused:
        raise HTTPException(409, "Swarm is paused - resume it before dispatching tasks")
    if body.agent_id not in agents:
        raise HTTPException(404, "Unknown agent")
    agent = agents[body.agent_id]
    if agent.state == AgentState.stopped:
        raise HTTPException(409, "Agent is stopped")
    task_id = str(uuid.uuid4())
    requires = requires_major_deletion_approval(body.prompt) and not body.approved
    task = Task(id=task_id, prompt=body.prompt, agent_id=body.agent_id, approval_required=requires, tenant_id=u["tenant_id"], owner_email=u["email"])
    tasks[task_id] = task
    if requires:
        task.status = "awaiting_approval"
        await publish(Event(type="task.awaiting_approval", task_id=task_id))
    else:
        launch_job(task_id, execute(task_id))
    return task


@app.get("/api/tasks", response_model=list[Task])
async def list_tasks(request: Request, agent_id: str | None = None):
    """Return recent tasks for the current tenant."""
    u = current_user(request)
    rows = [task for task in tasks.values() if (agent_id is None or task.agent_id == agent_id) and (u["is_owner"] or task.tenant_id == u["tenant_id"])]
    for task in rows:
        await _recover_restart_interrupted_reply(task)
    return sorted(rows, key=lambda task: task.created_at, reverse=True)[:100]


_RESTART_INTERRUPTION = "Backend restarted while this task was running."


async def _recover_restart_interrupted_reply(task: Task) -> None:
    """Backfill the result of a restart-interrupted OpenCode task from T3.

    When the backend restarts mid-run, lifespan recovery marks the task
    cancelled with an empty result, but the T3 run continues server-side
    and produces its final reply. On read, recover that reply (once),
    flip the task to completed, persist it, and record the outcome in the
    brain like a normal completion. User-cancelled tasks are untouched.
    """
    if (task.result or "").strip() or task.error != _RESTART_INTERRUPTION:
        return
    agent = agents.get(task.agent_id)
    if not agent or agent.kind != "opencode":
        return
    try:
        threads = await asyncio.to_thread(store.read_json, "t3_agent_threads.json", {}) or {}
    except Exception:
        return
    if not isinstance(threads, dict):
        return
    exact_key = f"{task.tenant_id or 'local'}|{task.owner_email or 'shared'}|{task.agent_id}"
    candidates: list[str] = []
    if threads.get(exact_key):
        candidates.append(str(threads[exact_key]))
    for key, tid in threads.items():
        parts = str(key).split("|")
        if len(parts) == 3 and parts[2] == task.agent_id and parts[0] == (task.tenant_id or "local") and str(tid) not in candidates:
            candidates.append(str(tid))
    # Fallback: an interrupted run never wrote its mapping (the worker stores
    # it only after the CLI returns). Its T3 thread still exists under the
    # agent's name, created around the task's start time.
    try:
        from datetime import datetime, timedelta, timezone

        def _parse_iso(value: object) -> datetime | None:
            try:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except Exception:
                return None

        start = task.created_at if isinstance(task.created_at, datetime) else _parse_iso(task.created_at)
        if start is not None:
            titled = await asyncio.to_thread(_t3_threads_by_title, agent.name)
            for tid, created in titled:
                created_dt = _parse_iso(created)
                if created_dt is None:
                    continue
                if start - timedelta(minutes=2) <= created_dt <= start + timedelta(hours=1) and tid not in candidates:
                    candidates.append(tid)
    except Exception:
        pass
    for tid in candidates:
        try:
            reply = await asyncio.to_thread(_t3_final_reply, tid)
        except Exception:
            reply = ""
        if not reply:
            continue
        task.result = reply
        task.status = "completed"
        task.error = ""
        try:
            await asyncio.to_thread(task_persistence.save_task, snapshot(task))
        except Exception:
            pass
        try:
            await asyncio.to_thread(
                second_brain.remember,
                f"Completed task: {task.prompt[:300]} -> {reply[:3500]}",
                "task_outcome", "task", ["task", task.agent_id], task.tenant_id,
            )
            await asyncio.to_thread(brain_vector.record_outcome, task.prompt, reply, agent.name, task.tenant_id)
        except Exception:
            pass
        logger.info("[%s] recovered final reply from T3 thread after backend restart", task.id)
        return


@app.get("/api/tasks/{task_id}", response_model=Task)
async def get_task(task_id: str, request: Request):
    u = current_user(request)
    if task_id not in tasks:
        raise HTTPException(404, "Unknown task")
    task = tasks[task_id]
    if not u["is_owner"] and task.tenant_id != u["tenant_id"]:
        raise HTTPException(404, "Unknown task")
    await _recover_restart_interrupted_reply(task)
    return task


@app.get("/api/events")
async def event_stream(
    request: Request,
    after: int = 0,
    authorization: str | None = Header(default=None),
    x_command_centre_token: str | None = Header(default=None),
):
    """Authenticated backend-wide event feed for dashboard clients."""
    if not remote_access_authorized(authorization, x_command_centre_token, request.cookies.get("command_centre_remote_token")):
        raise HTTPException(401, "Authenticated remote access is required for the global event feed")
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Global event feed is owner-only")
    queue: asyncio.Queue[tuple[int, str]] = asyncio.Queue(maxsize=200)
    global_event_subscribers.add(queue)

    async def generate():
        try:
            for sequence, message in list(global_event_history):
                if sequence > after:
                    yield f"id: {sequence}\nevent: command-centre\ndata: {message}\n\n"
            while True:
                try:
                    sequence, message = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"id: {sequence}\nevent: command-centre\ndata: {message}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            global_event_subscribers.discard(queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.get("/api/audit")
async def api_audit(
    request: Request,
    limit: int = 500,
    task_id: str | None = None,
    authorization: str | None = Header(default=None),
    x_command_centre_token: str | None = Header(default=None),
):
    """Return persisted backend events only to an authenticated dashboard client."""
    if not remote_access_authorized(authorization, x_command_centre_token, request.cookies.get("command_centre_remote_token")):
        raise HTTPException(401, "Authenticated remote access is required for the audit feed")
    return {"events": await asyncio.to_thread(audit.list_events, limit, task_id)}


@app.post("/api/tasks/{task_id}/stream-ticket")
async def stream_ticket(task_id: str, request: Request):
    """Get a ticket for streaming task updates via WebSocket."""
    u = current_user(request)
    if task_id not in tasks:
        raise HTTPException(404, "Unknown task")
    task = tasks[task_id]
    if not u["is_owner"] and task.tenant_id != u["tenant_id"]:
        raise HTTPException(404, "Unknown task")
    # One-use, short-lived grant bound to this task and caller. The browser
    # WebSocket handshake cannot carry the Clerk header, so it presents this.
    now = time.time()
    for stale in [key for key, value in _ws_tickets.items() if value["expires_at"] < now]:
        _ws_tickets.pop(stale, None)
    ticket = uuid.uuid4().hex
    _ws_tickets[ticket] = {
        "task_id": task_id,
        "tenant_id": u["tenant_id"],
        "is_owner": u["is_owner"],
        "expires_at": now + _WS_TICKET_TTL,
    }
    return {"ticket": ticket, "expires_in": _WS_TICKET_TTL}


async def execute_approved_tool(task_id: str) -> None:
    task = tasks[task_id]
    try:
        logger.info("[%s] approval received; starting approved tool=%s", task_id, task.tool_proposal.get("tool"))
        await publish(Event(type="task.started", task_id=task_id, payload={
            "agent": "Windows Desktop Agent", "text": "Starting the approved Windows desktop worker.", "snapshot": snapshot(task),
        }))
        result = await execute_local_tool(ToolProposal.model_validate(task.tool_proposal))
        task.status = "completed"
        task.result = result if isinstance(result, str) else json.dumps(result)
        await publish(Event(type="task.completed", task_id=task_id, payload={"result": task.result, "snapshot": snapshot(task)}))
        logger.info("[%s] approved tool completed", task_id)
        asyncio.create_task(remember_task_outcome(task.prompt, task.result))
        if task.tool_proposal and task.tool_proposal.get("tool") == "openclaw_task":
            asyncio.create_task(learn_procedure_from_success(task.prompt, task.result, tool="openclaw_task"))
    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = "Stopped by the user."
        await publish(Event(type="task.cancelled", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))
        raise
    except Exception as exc:
        if not isinstance(exc, (WorkerError, ValueError, TypeError, OSError)):
            logger.exception("Unexpected error while executing approved tool %s", task.tool_proposal.get("tool"))
        if task.tool_proposal.get("tool") == "openclaw_task":
            task.status = "failed"
            task.error = f"The desktop agent could not complete the task: {exc or type(exc).__name__}"
            await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))
            logger.error("[%s] Desktop task failed: %s", task_id, task.error)
            return
        repair_note = "The local model could not safely prepare a corrected action."
        repaired = None
        if task.repair_attempts == 0:
            try:
                repaired, repair_note = await asyncio.wait_for(
                    LocalOrchestrator().repair_tool_proposal(task.prompt, task.tool_proposal, str(exc)), timeout=30,
                )
            except (TimeoutError, WorkerError, ValueError, TypeError) as repair_exc:
                repair_note = f"Local diagnosis was unavailable: {repair_exc}"
        if repaired:
            try:
                corrected = ToolProposal.model_validate(repaired)
                spec = next((item for item in local_tool_catalog() if item["name"] == corrected.tool), None)
                if spec is not None and requires_approval(corrected):
                    task.tool_proposal = corrected.model_dump()
                    task.repair_attempts += 1
                    task.repair_note = f"{repair_note} Review the corrected action; it has not been run."
                    task.error = None
                    task.status = "awaiting_approval"
                    task.approval_required = True
                    await publish(Event(type="task.awaiting_approval", task_id=task_id, payload={"repair_note": task.repair_note, "tool_proposal": task.tool_proposal, "snapshot": snapshot(task)}))
                    return
            except (ValueError, TypeError, StopIteration):
                repair_note = "The model's correction did not match a registered approval-gated tool."
        task.status = "failed"
        task.error = f"The action failed: {exc or type(exc).__name__}. {repair_note}"
        await publish(Event(type="task.failed", task_id=task_id, payload={"error": task.error, "snapshot": snapshot(task)}))


@app.post("/api/tasks/{task_id}/approval", response_model=Task)
async def decide(task_id: str, body: ApprovalDecision, request: Request):
    u = current_user(request)
    if task_id not in tasks:
        raise HTTPException(404, "Unknown task")
    task = tasks[task_id]
    if not u["is_owner"] and task.tenant_id != u["tenant_id"]:
        raise HTTPException(404, "Unknown task")
    request.state.audit_target = task.agent_id
    request.state.audit_detail = {"task_id": task_id, "approved": bool(body.approved), "tool": (task.tool_proposal or {}).get("tool") if isinstance(task.tool_proposal, dict) else None}
    if task.status != "awaiting_approval":
        raise HTTPException(409, "Task is not awaiting approval")
    if not body.approved:
        task.status = "rejected"
        await publish(Event(type="task.rejected", task_id=task_id))
        return task
    if task.tool_proposal:
        task.status = "running"
        task.approval_required = False
        launch_job(task_id, execute_approved_tool(task_id))
        return task
    task.approval_required = False
    task.status = "queued"
    launch_job(task_id, execute(task_id))
    return task



# -- Evaluation metrics (tenant-scoped) ---------------------------------------

@app.get("/api/metrics")
async def api_metrics(request: Request):
    """Success rate, latency and reuse stats from durable task history."""
    u = current_user(request)
    rows = [t for t in tasks.values() if u["is_owner"] or t.tenant_id == u["tenant_id"]]
    by_status: dict[str, int] = {}
    by_agent: dict[str, int] = {}
    durations: list[float] = []
    for t in rows:
        by_status[t.status] = by_status.get(t.status, 0) + 1
        by_agent[t.agent_id] = by_agent.get(t.agent_id, 0) + 1
        if t.status == "completed" and t.created_at and t.updated_at:
            durations.append(max(0.0, (t.updated_at - t.created_at).total_seconds()))
    finished = sum(v for k, v in by_status.items() if k in {"completed", "failed", "cancelled", "rejected"})
    completed = by_status.get("completed", 0)
    try:
        outcomes = await asyncio.to_thread(brain_vector._rows, u["tenant_id"])
        reuse_hits = sum(int(r.get("hits") or 0) for r in outcomes)
    except Exception:
        outcomes, reuse_hits = [], 0
    return {
        "tasks_total": len(rows),
        "by_status": by_status,
        "by_agent": by_agent,
        "success_rate": round(completed / finished, 3) if finished else None,
        "avg_duration_seconds": round(sum(durations) / len(durations), 1) if durations else None,
        "brain_episodes": len(outcomes),
        "brain_reuse_hits": reuse_hits,
    }


# -- Agent Playground conversations (tenant-scoped) ---------------------------

def _conversation_messages(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [m for m in value if isinstance(m, dict)]
    if isinstance(value, dict) and isinstance(value.get("messages"), list):
        return [m for m in value["messages"] if isinstance(m, dict)]
    return []


def _t3_thread_messages(thread_id: str, limit: int = 80) -> list[dict[str, Any]]:
    """Fallback transcript for agents whose chat lives only in a T3 thread."""
    import subprocess

    binary = os.getenv("COMMAND_CENTRE_T3_BIN", "/home/ubuntu/.local/bin/t3")
    try:
        result = subprocess.run(
            [binary, "thread", "show", thread_id, "--json", "--messages", str(limit)],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            return []
        data = json.loads(result.stdout or "{}")
    except Exception:
        return []
    rows: list[dict[str, Any]] = []
    for m in data.get("messages") or []:
        if not isinstance(m, dict):
            continue
        text = str(m.get("text") or "").strip()
        if text:
            rows.append({"role": "assistant" if m.get("role") == "assistant" else "user", "text": text[:12000]})
    return rows


def _thread_key_owner(key: str) -> tuple[str, str]:
    """(tenant, agent_id) for a t3_agent_threads key.

    New keys are ``tenant|user|agent_id`` (per-profile isolation); legacy keys
    are the bare agent_id from the single-user era.
    """
    parts = str(key).split("|")
    if len(parts) >= 3:
        return parts[0], parts[-1]
    return "", str(key)


def _caller_thread_id(threads: dict[str, Any], tenant_id: str, is_owner: bool, agent_id: str) -> str:
    """The caller's own T3 thread id for an agent, never another tenant's."""
    direct = threads.get(agent_id)
    if direct:
        key_tenant, _ = _thread_key_owner(agent_id)
        if (key_tenant and (key_tenant == tenant_id or is_owner)) or (not key_tenant and is_owner):
            return str(direct)
    for key, tid in threads.items():
        key_tenant, key_agent = _thread_key_owner(str(key))
        if key_agent != agent_id:
            continue
        if key_tenant == tenant_id or (not key_tenant and is_owner):
            return str(tid)
    return ""


@app.get("/api/playground/conversations")
async def playground_conversations(request: Request, agent_id: str = ""):
    u = current_user(request)
    data = store.read_json("playground_conversations.json", {}) or {}
    row = (data.get(u["tenant_id"]) or {}) if isinstance(data, dict) else {}
    if not isinstance(row, dict):
        row = {}
    threads = store.read_json("t3_agent_threads.json", {}) or {}
    if not isinstance(threads, dict):
        threads = {}
    if agent_id:
        msgs = _conversation_messages(row.get(agent_id))
        origin = "hivedeck"
        tid = _caller_thread_id(threads, u["tenant_id"], bool(u["is_owner"]), agent_id)
        if not msgs and tid:
            msgs = await asyncio.to_thread(_t3_thread_messages, tid)
            origin = "t3"
        return {"agent_id": agent_id, "messages": msgs, "origin": origin}
    items = []
    seen = set()
    for aid, value in row.items():
        msgs = _conversation_messages(value)
        seen.add(aid)
        items.append({
            "agent_id": aid,
            "count": len(msgs),
            "updated_at": value.get("updated_at") if isinstance(value, dict) else "",
            "last_text": str(msgs[-1].get("text") or "")[:160] if msgs else "",
        })
    # Agents that only have a T3 thread must still be visible in the list —
    # but ONLY the caller's own threads. Thread keys embed tenant|user, and
    # listing them all leaked other accounts' keys into this list.
    for aid, tid in threads.items():
        key_tenant, key_agent = _thread_key_owner(str(aid))
        if key_agent in seen:
            continue
        if key_tenant:
            if key_tenant != u["tenant_id"]:
                continue
        elif not u["is_owner"]:
            continue  # legacy unscoped keys belong to the owner era only
        items.append({"agent_id": key_agent, "count": 0, "updated_at": "", "last_text": "T3 thread (not saved in Hivedeck yet)", "t3_thread": str(tid)})
        seen.add(key_agent)
    items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    return {"conversations": items}


@app.delete("/api/playground/conversations")
async def playground_conversations_delete(request: Request, agent_id: str = ""):
    if not agent_id:
        raise HTTPException(400, "agent_id is required")
    u = current_user(request)
    data = store.read_json("playground_conversations.json", {}) or {}
    if isinstance(data, dict):
        tenant = dict(data.get(u["tenant_id"]) or {})
        tenant.pop(agent_id, None)
        data[u["tenant_id"]] = tenant
        store.write_json("playground_conversations.json", data)
    # Also drop the caller's own T3 thread mapping so T3-only rows don't
    # reappear after deletion. Other tenants' mappings are never touched.
    threads = store.read_json("t3_agent_threads.json", {}) or {}
    if isinstance(threads, dict):
        doomed = [
            key for key in threads
            if _thread_key_owner(str(key))[1] == agent_id
            and (_thread_key_owner(str(key))[0] == u["tenant_id"] or (not _thread_key_owner(str(key))[0] and u["is_owner"]))
        ]
        for key in doomed:
            threads.pop(key, None)
        if doomed:
            store.write_json("t3_agent_threads.json", threads)
    return {"ok": True, "agent_id": agent_id}


@app.post("/api/playground/conversations")
async def playground_conversations_save(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    agent_id = str(body.get("agent_id") or "").strip()
    if not agent_id:
        raise HTTPException(400, "agent_id is required")
    messages = body.get("messages") if isinstance(body.get("messages"), list) else []
    clean = []
    for m in messages[:500]:
        if isinstance(m, dict):
            row = {"role": "assistant" if m.get("role") == "assistant" else "user", "text": str(m.get("text") or "")[:12000]}
            if isinstance(m.get("trace"), list):
                row["trace"] = m["trace"][:200]
            clean.append(row)
    data = store.read_json("playground_conversations.json", {}) or {}
    if not isinstance(data, dict):
        data = {}
    tenant = dict(data.get(u["tenant_id"]) or {})
    tenant[agent_id] = {"messages": clean, "updated_at": store.now_iso()}
    data[u["tenant_id"]] = tenant
    store.write_json("playground_conversations.json", data)
    return {"ok": True, "agent_id": agent_id, "messages": clean}


# -- Second Brain (tenant-scoped) --------------------------------------------

@app.get("/api/brain")
async def brain_view(request: Request, q: str = ""):
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    return await asyncio.to_thread(second_brain.view, q, tid)


@app.get("/api/brain/search")
async def brain_search(request: Request, q: str = "", limit: int = 5):
    """Vector-like retrieval over prior task outcomes (what the orchestrator uses)."""
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    if not q.strip():
        raise HTTPException(400, "q is required")
    hits = await asyncio.to_thread(brain_vector.search, q, tid, max(1, min(limit, 20)))
    return {"query": q, "hits": hits, "count": len(hits)}


@app.post("/api/brain/backfill")
async def brain_backfill(request: Request):
    """Import legacy auto-captured task facts into the reusable vector store."""
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    added = await asyncio.to_thread(brain_vector.backfill_from_facts, tid)
    return {"ok": True, "added": added}


@app.get("/api/brain/notes/{area}/{note_id}")
async def brain_read_note(area: str, note_id: str, request: Request):
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        return await asyncio.to_thread(second_brain.read_note, area, note_id, tid)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/brain/remember")
async def brain_remember(request: Request, body: dict[str, Any] = Body(default={})):
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        fact = await asyncio.to_thread(
            second_brain.remember,
            str(body.get("text") or ""),
            str(body.get("kind") or "fact"),
            str(body.get("source") or "manual"),
            body.get("tags") if isinstance(body.get("tags"), list) else [],
            tid,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "fact": fact, "brain": await asyncio.to_thread(second_brain.view, "", tid)}


@app.post("/api/brain/ingest")
async def brain_ingest(request: Request, body: dict[str, Any] = Body(default={})):
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        result = await asyncio.to_thread(
            second_brain.ingest,
            str(body.get("title") or "Untitled"),
            str(body.get("content") or ""),
            bool(body.get("remember", True)),
            tid,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, **result, "brain": await asyncio.to_thread(second_brain.view, "", tid)}


@app.post("/api/brain/notes")
async def brain_write_note(request: Request, body: dict[str, Any] = Body(default={})):
    tid = (getattr(request.state, "user", None) or {}).get("tenant_id")
    try:
        note = await asyncio.to_thread(
            second_brain.write_note,
            str(body.get("area") or "sources"),
            str(body.get("title") or ""),
            str(body.get("content") or ""),
            tid,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "note": note, "brain": await asyncio.to_thread(second_brain.view, "", tid)}


# -- Desktop companion relay (agent -> user's Electron browser pane) --
# The desktop app registers its loopback/Tailscale bridge endpoint once
# signed in; browser actions from agents are then proxied to the user's
# own app instead of EC2's headless Playwright. No registration (or
# unreachable) -> 409/502 and callers fall back to /api/browser/* below.

_DESKTOP_COMPANIONS_FILE = "desktop_companions.json"


def _desktop_companion(tenant_id: str) -> dict[str, Any]:
    try:
        data = store.read_json(_DESKTOP_COMPANIONS_FILE, {}) or {}
        if isinstance(data, dict):
            rec = data.get(tenant_id or "local") or {}
            return rec if isinstance(rec, dict) else {}
    except Exception:
        pass
    return {}


async def _call_companion(tenant_id: str, method: str, path: str, payload: Any = None, timeout: float = 35.0) -> Any:
    rec = _desktop_companion(tenant_id)
    base = str(rec.get("baseUrl") or "").rstrip("/")
    token = str(rec.get("token") or "")
    if not base or not token:
        raise HTTPException(
            409,
            "No desktop companion registered for this account "
            "(open the Hivedeck desktop app and sign in there first).",
        )
    import httpx

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(
                method,
                f"{base}{path}",
                headers={"x-hivedeck-desktop-token": token},
                json=payload if method.upper() == "POST" else None,
            )
    except Exception as exc:
        raise HTTPException(502, f"Desktop companion unreachable at {base}: {exc}") from exc
    try:
        data = resp.json()
    except Exception:
        raise HTTPException(502, f"Desktop companion returned non-JSON (HTTP {resp.status_code})")
    if resp.status_code >= 400:
        raise HTTPException(resp.status_code, str(data.get("error") or data)[:300])
    return data


@app.post("/api/desktop/register")
async def api_desktop_register(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    base_url = str(body.get("baseUrl") or "").rstrip("/")
    token = str(body.get("token") or "")
    if not token or not (
        base_url.startswith("http://127.0.0.1:")
        or base_url.startswith("http://localhost:")
        or base_url.startswith("http://100.")
    ):
        raise HTTPException(422, "baseUrl must be a loopback/Tailscale http URL and token is required")
    data = store.read_json(_DESKTOP_COMPANIONS_FILE, {}) or {}
    if not isinstance(data, dict):
        data = {}
    data[u["tenant_id"]] = {"baseUrl": base_url, "token": token, "updatedAt": time.time()}
    await asyncio.to_thread(store.write_json, _DESKTOP_COMPANIONS_FILE, data)
    return {"ok": True, "tenant_id": u["tenant_id"], "baseUrl": base_url}


@app.get("/api/desktop-browser/status")
async def api_desktop_browser_status(request: Request):
    u = current_user(request)
    rec = _desktop_companion(u["tenant_id"])
    if not rec.get("baseUrl"):
        return {"connected": False, "registered": False}
    try:
        health = await _call_companion(u["tenant_id"], "GET", "/health", timeout=5.0)
        return {"connected": True, "registered": True, "health": health}
    except HTTPException:
        return {"connected": False, "registered": True, "baseUrl": rec.get("baseUrl")}


@app.post("/api/desktop-browser/open")
async def api_desktop_browser_open(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    return await _call_companion(u["tenant_id"], "POST", "/browser/open", {"url": str(body.get("url") or "")})


@app.post("/api/desktop-browser/navigate")
async def api_desktop_browser_navigate(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    return await _call_companion(u["tenant_id"], "POST", "/browser/navigate", {"url": str(body.get("url") or "")})


@app.get("/api/desktop-browser/state")
async def api_desktop_browser_state(request: Request):
    u = current_user(request)
    return await _call_companion(u["tenant_id"], "GET", "/browser/state")


@app.get("/api/desktop-browser/screenshot")
async def api_desktop_browser_screenshot(request: Request):
    u = current_user(request)
    return await _call_companion(u["tenant_id"], "GET", "/browser/screenshot", timeout=40.0)


@app.post("/api/desktop-browser/click")
async def api_desktop_browser_click(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    payload = {k: body.get(k) for k in ("selector", "text", "x", "y") if body.get(k) is not None}
    return await _call_companion(u["tenant_id"], "POST", "/browser/click", payload)


@app.post("/api/desktop-browser/type")
async def api_desktop_browser_type(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    payload = {
        "text": str(body.get("text") or ""),
        "selector": body.get("selector"),
        "press_enter": bool(body.get("press_enter")),
    }
    return await _call_companion(u["tenant_id"], "POST", "/browser/type", payload)


@app.post("/api/desktop-browser/inspect")
async def api_desktop_browser_inspect(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    return await _call_companion(u["tenant_id"], "POST", "/browser/inspect", {"selector": str(body.get("selector") or "body")})


# -- Browser control (tenant-scoped; brain on EC2, execution local/agent-capable) --

@app.get("/api/browser/status")
async def api_browser_status(request: Request):
    u = current_user(request)
    return await asyncio.to_thread(browser_control.status, u["tenant_id"])


@app.post("/api/browser/session/start")
async def api_browser_start(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.start_session(u["tenant_id"], str(body.get("url") or ""))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/close")
async def api_browser_close(session_id: str, request: Request):
    u = current_user(request)
    try:
        return await browser_control.close_session(session_id, u["tenant_id"])
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/navigate")
async def api_browser_navigate(session_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.navigate(session_id, u["tenant_id"], str(body.get("url") or ""))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/browser/session/{session_id}/screenshot")
async def api_browser_screenshot(session_id: str, request: Request, full: bool = False):
    u = current_user(request)
    try:
        return await browser_control.screenshot(session_id, u["tenant_id"], full_page=full)
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/click")
async def api_browser_click(session_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.click(session_id, u["tenant_id"], selector=body.get("selector"), text=body.get("text"))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/type")
async def api_browser_type(session_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.type_text(session_id, u["tenant_id"], str(body.get("text") or ""), selector=body.get("selector"), press_enter=bool(body.get("press_enter")))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/inspect")
async def api_browser_inspect(session_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.inspect_dom(session_id, u["tenant_id"], str(body.get("selector") or "body"))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/pick")
async def api_browser_pick(session_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return await browser_control.pick_at(session_id, u["tenant_id"], float(body.get("x") or 0), float(body.get("y") or 0))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))

@app.post("/api/browser/session/{session_id}/back")
async def api_browser_back(session_id: str, request: Request):
    u = current_user(request)
    try:
        return await browser_control.go_back(session_id, u["tenant_id"])
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/forward")
async def api_browser_forward(session_id: str, request: Request):
    u = current_user(request)
    try:
        return await browser_control.go_forward(session_id, u["tenant_id"])
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/browser/session/{session_id}/reload")
async def api_browser_reload(session_id: str, request: Request):
    u = current_user(request)
    try:
        return await browser_control.reload_page(session_id, u["tenant_id"])
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


# -- T3 thread timeline (Swarm sync) + HTML artifact preview ------------------
@app.get("/api/agents/{agent_id}/t3-thread")
async def agent_t3_thread(agent_id: str, request: Request, limit_turns: int = 8):
    """Live T3 thread timeline for an agent (the Swarm conversation source).

    Mirrors what the T3 UI shows for the same thread: every run's user and
    assistant messages, activity trace, native subagents with final replies,
    and run statuses — including turns started from the T3 side.
    """
    u = current_user(request)
    agent = agents.get(agent_id)
    if not agent:
        raise HTTPException(404, "Unknown agent")
    spec = _AGENT_SPECS.get(agent_id, {})
    if spec.get("built") and not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
        raise HTTPException(404, "Unknown agent")
    if agent.kind != "opencode":
        return {"exists": False, "thread_id": "", "turns": [], "active": False}
    tenant_id = u["tenant_id"]
    owner_email = str(u.get("email") or "")
    if u["is_owner"] and spec.get("tenant_id"):
        tenant_id = str(spec.get("tenant_id"))
        owner_email = str(spec.get("owner_email") or owner_email)
    return await asyncio.to_thread(
        _t3_thread_timeline_for_agent, agent_id, agent.name, tenant_id, owner_email, limit_turns,
    )


@app.post("/api/agents/{agent_id}/t3-thread/rotate")
async def agent_t3_thread_rotate(agent_id: str, request: Request):
    """Rotate the agent to a fresh T3 thread (Swarm 'New conversation')."""
    u = current_user(request)
    agent = agents.get(agent_id)
    if not agent:
        raise HTTPException(404, "Unknown agent")
    spec = _AGENT_SPECS.get(agent_id, {})
    if spec.get("built") and not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
        raise HTTPException(404, "Unknown agent")
    tenant_id = u["tenant_id"]
    owner_email = str(u.get("email") or "")
    if u["is_owner"] and spec.get("tenant_id"):
        tenant_id = str(spec.get("tenant_id"))
        owner_email = str(spec.get("owner_email") or owner_email)
    deleted = await asyncio.to_thread(_rotate_t3_thread, agent_id, tenant_id, agent.name, owner_email)
    return {"ok": True, "rotated": deleted, "agent_id": agent_id}


@app.get("/api/t3/threads")
async def t3_threads_list(request: Request, limit: int = 60):
    """Live + recent T3 threads in the caller's agent workspace (Swarm sync)."""
    u = current_user(request)
    return await asyncio.to_thread(_t3_threads_list, u["tenant_id"], bool(u["is_owner"]), limit)


@app.get("/api/t3/threads/{thread_id}/timeline")
async def t3_thread_timeline(thread_id: str, request: Request, limit_turns: int = 8):
    """Timeline for one T3 thread by id (tenant-workspace scoped)."""
    u = current_user(request)
    thread_id = await asyncio.to_thread(_t3_canonical_thread_id, thread_id)
    workspace = await asyncio.to_thread(_t3_thread_workspace, thread_id)
    if not workspace:
        raise HTTPException(404, "Unknown T3 thread")
    if not u["is_owner"]:
        from .agents import _safe_segment

        base = Path(os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip())
        try:
            rel = Path(workspace).resolve().relative_to(base.resolve())
        except ValueError:
            raise HTTPException(404, "Unknown T3 thread") from None
        if not rel.parts or rel.parts[0] != _safe_segment(u["tenant_id"] or "local"):
            raise HTTPException(404, "Unknown T3 thread")
    timeline = await asyncio.to_thread(_t3_thread_timeline, thread_id, limit_turns)
    for turn in timeline.get("turns", []):
        for sub in turn.get("subagents", []):
            if sub.get("thread_id"):
                try:
                    sub["final_text"] = await asyncio.to_thread(_t3_final_reply, str(sub["thread_id"]))
                    sub["final_text"] = str(sub["final_text"] or "")[:6000]
                except Exception:
                    sub["final_text"] = ""
    return timeline


@app.get("/api/t3/threads/{thread_id}/lineage")
async def t3_thread_lineage(thread_id: str, request: Request):
    """Parent/child lineage of one T3 thread (tenant-workspace scoped)."""
    u = current_user(request)
    thread_id = await asyncio.to_thread(_t3_canonical_thread_id, thread_id)
    workspace = await asyncio.to_thread(_t3_thread_workspace, thread_id)
    if not workspace:
        raise HTTPException(404, "Unknown T3 thread")
    if not u["is_owner"]:
        from .agents import _safe_segment

        base = Path(os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace").strip())
        try:
            rel = Path(workspace).resolve().relative_to(base.resolve())
        except ValueError:
            raise HTTPException(404, "Unknown T3 thread") from None
        if not rel.parts or rel.parts[0] != _safe_segment(u["tenant_id"] or "local"):
            raise HTTPException(404, "Unknown T3 thread")
    return await asyncio.to_thread(_t3_thread_lineage, thread_id)


@app.get("/api/skills")
async def list_skills(request: Request, agent_id: str = ""):
    """Skills discoverable by this tenant's agents (workspace + global)."""
    u = current_user(request)
    tenant_id = u["tenant_id"]
    owner_email = str(u.get("email") or "")
    if agent_id:
        agent = agents.get(agent_id)
        if not agent:
            raise HTTPException(404, "Unknown agent")
        spec = _AGENT_SPECS.get(agent_id, {})
        if spec.get("built") and not u["is_owner"] and spec.get("tenant_id", "") != u["tenant_id"]:
            raise HTTPException(404, "Unknown agent")
        if u["is_owner"] and spec.get("tenant_id"):
            tenant_id = str(spec.get("tenant_id"))
            owner_email = str(spec.get("owner_email") or owner_email)
    skills = await asyncio.to_thread(_t3_skills_list, tenant_id, owner_email)
    return {"skills": skills}


@app.post("/api/artifacts/file-url")
async def artifact_file_url(request: Request, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    try:
        return browser_control.mint_file_ticket(u["tenant_id"], u["is_owner"], str(body.get("path") or ""))
    except WorkerError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/artifacts/file")
async def artifact_file(request: Request, ticket: str = ""):
    """Serve an agent HTML artifact by one-use ticket (deck Browser fetch)."""
    path = browser_control.consume_file_ticket(ticket)
    if path is None:
        raise HTTPException(404, "Preview link expired or already used")
    return FileResponse(
        path,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": "sandbox allow-scripts",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )

# -- Machine monitoring & control (local + future remote machines) --

@app.get("/api/machines")
async def api_machines(request: Request):
    u = current_user(request)
    owner_email = None if u["is_owner"] else u["tenant_id"]
    machines = machine_control.list_machines(owner_email)
    # annotate with quick stats for the local machine (owner only - it's the physical host)
    for m in machines:
        if m.get("kind") == "this_pc" and u["is_owner"]:
            try:
                vm = psutil.virtual_memory()
                m["cpu_percent"] = psutil.cpu_percent(interval=None)
                m["memory_percent"] = vm.percent
                m["memory_used_mb"] = round(vm.used / (1024 * 1024), 1)
                m["memory_total_mb"] = round(vm.total / (1024 * 1024), 1)
            except Exception:
                pass
    return {"machines": machines}


@app.get("/api/machines/{machine_id}/audio")
async def api_machine_audio(machine_id: str, request: Request):
    """Read the audio endpoint of a connected machine (local or LAN-reachable)."""
    u = current_user(request)
    owner_email = None if u["is_owner"] else u["tenant_id"]
    try:
        return await asyncio.to_thread(machine_control.audio_state, machine_id, owner_email)
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/machines/{machine_id}/audio")
async def api_machine_audio_set(machine_id: str, request: Request, body: dict[str, Any] = Body(default={})):
    """Set volume and/or mute on a connected machine."""
    u = current_user(request)
    owner_email = None if u["is_owner"] else u["tenant_id"]
    volume = body.get("volume")
    muted = body.get("muted")
    try:
        return await asyncio.to_thread(
            machine_control.set_audio, machine_id, volume=volume, muted=muted, owner_email=owner_email
        )
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/machines/{machine_id}/processes")
async def api_machine_processes(request: Request, machine_id: str, q: str = "", limit: int = 300):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    procs = await asyncio.to_thread(machine_control.list_processes, q, limit)
    return {"machine_id": machine_id, "processes": procs, "count": len(procs)}


@app.post("/api/machines/{machine_id}/processes/{pid}/kill")
async def api_machine_kill_process(request: Request, machine_id: str, pid: int):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        result = await asyncio.to_thread(machine_control.kill_process, pid)
        logger.info("Killed process pid=%s name=%s on %s", pid, result.get("name"), machine_id)
        return result
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/machines/{machine_id}/browser/tabs")
async def api_machine_browser_tabs(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    return await asyncio.to_thread(machine_control.list_browser_tabs)


@app.get("/api/machines/{machine_id}/workspace")
async def api_machine_workspace(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    task_rows = [task.model_dump(mode="json") for task in tasks.values()]
    return await asyncio.to_thread(workspace_items.list_items, task_rows)


@app.get("/api/machines/{machine_id}/windows")
async def api_machine_windows(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        windows = await asyncio.to_thread(window_control.list_windows)
        return {"machine_id": machine_id, "windows": windows, "count": len(windows)}
    except WorkerError as exc:
        raise HTTPException(501, str(exc))


@app.post("/api/machines/{machine_id}/windows/{handle}/{action}")
async def api_machine_window_action(request: Request, machine_id: str, handle: int, action: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        result = await asyncio.to_thread(window_control.act_window, handle, action)
        logger.info("Window action=%s handle=%s machine=%s", action, handle, machine_id)
        return result
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/machines/{machine_id}/windows/{handle}/layout")
async def api_machine_window_layout(machine_id: str, handle: int, body: dict[str, Any] = Body(default={})):
    """Move one window into a slot (left, right, full, ...) of its screen."""
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        return await asyncio.to_thread(
            window_control.move_window, handle, str(body.get("slot") or ""), body.get("screen")
        )
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/machines/{machine_id}/windows/{handle}/thumb")
async def api_machine_window_thumb(request: Request, machine_id: str, handle: int):
    """A JPEG of just this window, cropped from the desktop capture."""
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        bounds = await asyncio.to_thread(window_control.window_bounds, handle)
        if bounds.get("minimized"):
            raise HTTPException(409, "The window is minimized")
        data = await asyncio.to_thread(
            machine_control.capture_rect_jpeg,
            bounds["left"], bounds["top"], bounds["width"], bounds["height"],
        )
    except WorkerError as exc:
        raise HTTPException(400, str(exc))
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/machines/{machine_id}/window-layouts")
async def api_machine_window_layouts(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    return {
        "slots": list(window_control.SLOTS),
        "layouts": await asyncio.to_thread(window_control.load_layouts),
    }


@app.post("/api/machines/{machine_id}/window-layouts")
async def api_machine_window_layouts_action(machine_id: str, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    action = str(body.get("action") or "").strip()
    name = str(body.get("name") or "").strip()
    try:
        if action == "save":
            return await asyncio.to_thread(window_control.save_layout, name, body.get("place"))
        if action == "apply":
            return await asyncio.to_thread(window_control.apply_layout, name)
        if action == "delete":
            return await asyncio.to_thread(window_control.delete_layout, name)
    except WorkerError as exc:
        raise HTTPException(400, str(exc))
    raise HTTPException(400, "action: save, apply or delete")


@app.get("/api/machines/{machine_id}/window-spaces")
async def api_machine_window_spaces(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    return {"spaces": await asyncio.to_thread(window_control.list_spaces)}


@app.post("/api/machines/{machine_id}/window-spaces")
async def api_machine_window_spaces_action(machine_id: str, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    action = str(body.get("action") or "").strip()
    try:
        if action == "capture":
            return await asyncio.to_thread(window_control.capture_space, str(body.get("name") or ""))
        if action == "apply":
            return await asyncio.to_thread(window_control.apply_space, str(body.get("id") or ""))
        if action == "delete":
            return await asyncio.to_thread(window_control.delete_space, str(body.get("id") or ""))
    except WorkerError as exc:
        raise HTTPException(400, str(exc))
    raise HTTPException(400, "action: capture, apply or delete")


@app.get("/api/machines/{machine_id}/windows/{handle}/controls")
async def api_machine_window_controls(request: Request, machine_id: str, handle: int):
    """Return the real UI Automation descendants of a visible window."""
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        controls = await uia_control.controls(handle)
        return {"machine_id": machine_id, "handle": handle, "controls": controls, "count": len(controls)}
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/machines/{machine_id}/windows/{handle}/controls/invoke")
async def api_machine_window_control_invoke(machine_id: str, handle: int, body: dict[str, Any] = Body(default={})): 
    """Invoke or set a named UI Automation control; no arbitrary shell input."""
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    name = str(body.get("name") or "").strip()
    automation_id = str(body.get("automation_id") or "").strip()
    value = body.get("value")
    if not name and not automation_id:
        raise HTTPException(400, "name or automation_id is required")
    if value is not None and not isinstance(value, str):
        raise HTTPException(400, "value must be a string")
    try:
        result = await uia_control.invoke(handle, name=name, automation_id=automation_id, value=value)
        logger.info("UI Automation control action=%s name=%r automation_id=%r handle=%s", "set_value" if value is not None else "invoke", name, automation_id, handle)
        return result
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/machines/{machine_id}/browser/tabs/close")
async def api_machine_browser_close_tab(machine_id: str, body: dict[str, Any] = Body(default={})):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    target_id = str(body.get("id") or body.get("target_id") or "").strip()
    try:
        return await asyncio.to_thread(machine_control.close_browser_tab, target_id)
    except WorkerError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/machines/{machine_id}/screen.jpg")
async def api_machine_screen(request: Request, machine_id: str, quality: int = 55, width: int = 1280):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    try:
        data = await asyncio.to_thread(machine_control.capture_screen_jpeg, quality, width)
    except WorkerError as exc:
        raise HTTPException(500, str(exc))
    from fastapi.responses import Response
    return Response(content=data, media_type="image/jpeg")


@app.get("/api/machines/{machine_id}/remote-desktop")
async def api_machine_remote_desktop(request: Request, machine_id: str):
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    return await asyncio.to_thread(machine_control.remote_desktop_status)


@app.post("/api/remote/pair/start")
async def api_remote_pair_start(request: Request, body: dict[str, Any] = Body(default={})):
    ip = request.client.host if request.client else ""
    ua = request.headers.get("user-agent", "")
    return await asyncio.to_thread(remote_pairing.start, str(body.get("device_name") or "Browser device"), ip, ua)


@app.post("/api/remote/pair/poll")
async def api_remote_pair_poll(request: Request, response: Response, body: dict[str, Any] = Body(default={})):
    request_id = str(body.get("request_id") or "").strip()
    code = str(body.get("code") or "").strip()
    if not request_id or not code:
        raise HTTPException(400, "request_id and code are required")
    result = await asyncio.to_thread(remote_pairing.poll, request_id, code)
    if result.get("state") == "paired" and result.get("token"):
        # Keep the trusted device paired across iPad tab/browser restarts. The
        # raw token is returned once for compatibility, but future requests
        # use this HttpOnly cookie automatically.
        response.set_cookie(
            "command_centre_remote_token",
            str(result["token"]),
            max_age=30 * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=_cookie_secure(),
            path="/",
        )
        ip = request.client.host if request.client else ""
        await asyncio.to_thread(sessions.register, str(result["token"]), ip, request.headers.get("user-agent", ""), "approved")
    return result


@app.get("/api/remote/access/status")
async def api_remote_access_status(request: Request, authorization: str | None = Header(default=None)):
    """Tell a browser whether its persisted pairing is still valid without exposing the token."""
    paired = remote_access_authorized(authorization, None, request.cookies.get("command_centre_remote_token"))
    return {"paired": paired, "device": "paired browser" if paired else None}


@app.post("/api/remote/pair/approve")
async def api_remote_pair_approve(request: Request, body: dict[str, Any] = Body(default={})):
    # Any signed-in person may approve a device, but the device is bound to the
    # approver's identity, so approval can never exceed the approver's access.
    u = current_user(request)
    if not u["authenticated"]:
        raise HTTPException(401, "Sign in before approving a device")
    code = str(body.get("code") or "").strip()
    if not code:
        raise HTTPException(400, "code is required")
    result = await asyncio.to_thread(
        remote_pairing.approve, code,
        user_id=str(u.get("user_id") or u["tenant_id"] or ""),
        user_email=u["email"], tenant_id=u["tenant_id"],
    )
    if result.get("state") == "not_found":
        raise HTTPException(404, "Pairing code was not found or has expired")
    return result


@app.post("/api/remote/pair/revoke-all")
async def api_remote_pair_revoke_all(request: Request):
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(403, "Pair revocation must be performed from the Windows host")
    return await asyncio.to_thread(remote_pairing.revoke_all)


# -- Audit page (sessions, sign-in approvals, visit stats, export) --

def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _request_token(request: Request, authorization: str | None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return (request.cookies.get("command_centre_remote_token") or "").strip()


@app.get("/api/audit/sessions")
async def api_audit_sessions(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required for the audit page")
    token = _request_token(request, authorization)
    me = await asyncio.to_thread(sessions.touch, token, _client_ip(request), request.headers.get("user-agent"))
    return {
        "you": me,
        "devices": await asyncio.to_thread(sessions.listing, me),
        "log": await asyncio.to_thread(sessions.log, 300),
        "top": await asyncio.to_thread(sessions.top_pages),
        "names": {},
    }


@app.get("/api/audit/export")
async def api_audit_export(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required for the audit export")
    token = _request_token(request, authorization)
    me = await asyncio.to_thread(sessions.touch, token, _client_ip(request), request.headers.get("user-agent"))
    await asyncio.to_thread(
        sessions.act, "action", _client_ip(request), me or None,
        ua=sessions.ua_short(request.headers.get("user-agent")), method="GET", path="/api/audit/export", do={"do": "export"}, code=200,
    )
    document = await asyncio.to_thread(sessions.export)
    u = current_user(request)
    document["user_actions"] = await asyncio.to_thread(
        audit.list_actions, tenant_id=u["tenant_id"], is_owner=u["is_owner"], limit=2000,
    )
    name = time.strftime("board-audit-%Y-%m-%d.json")
    return JSONResponse(content=document, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/visits/top")
async def api_visits_top(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required for the visit stats")
    return {"days": 7, "pages": await asyncio.to_thread(sessions.top_pages)}


@app.post("/api/audit/visits")
async def api_audit_visits(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required to record visits")
    token = _request_token(request, authorization)
    me = await asyncio.to_thread(sessions.touch, token, _client_ip(request), request.headers.get("user-agent"))
    routes = body.get("routes") if isinstance(body, dict) else None
    kept = await asyncio.to_thread(
        sessions.visits, _client_ip(request), me or None, request.headers.get("user-agent"), routes
    )
    _record_visit_actions(current_user(request), routes)
    return {"kept": kept}


@app.post("/api/audit/logout")
async def api_audit_logout(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required to log a device out")
    device = str(body.get("id") or "") if isinstance(body, dict) else ""
    if not re.fullmatch(r"[0-9a-f]{12}", device):
        raise HTTPException(400, "send {id}")
    token = _request_token(request, authorization)
    me = await asyncio.to_thread(sessions.touch, token, _client_ip(request), request.headers.get("user-agent"))
    count = await asyncio.to_thread(sessions.revoke, device, _client_ip(request), me)
    return {"ok": True, "n": count}


@app.post("/api/audit/logout-all")
async def api_audit_logout_all(request: Request, response: Response, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required to log every device out")
    ip = _client_ip(request)
    token = _request_token(request, authorization)
    me = await asyncio.to_thread(sessions.touch, token, ip, request.headers.get("user-agent"))
    result = await asyncio.to_thread(sessions.revoke_all, ip, me)
    # This device stays in: issue a fresh pass and hand it back once.
    u = current_user(request)
    fresh = await asyncio.to_thread(
        remote_pairing.issue, "Browser device", ip, request.headers.get("user-agent", ""),
        user_id=str(u.get("user_id") or u["tenant_id"] or ""),
        user_email=u["email"], tenant_id=u["tenant_id"],
    )
    await asyncio.to_thread(sessions.register, str(fresh["token"]), ip, request.headers.get("user-agent", ""), "after log-out-all")
    response.set_cookie(
        "command_centre_remote_token", str(fresh["token"]), max_age=30 * 24 * 60 * 60,
        httponly=True, samesite="lax", secure=_cookie_secure(), path="/",
    )
    return {"ok": True, "token": fresh["token"], **result}


@app.get("/api/pair")
async def api_pair_list(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required to see sign-in requests")
    requests = await asyncio.to_thread(remote_pairing.pending)
    return {"requests": [{**item, "device": sessions.ua_short(item.get("ua"))} for item in requests]}


@app.post("/api/pair/decide")
async def api_pair_decide(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required to approve a sign-in")
    code = str(body.get("code") or "").strip() if isinstance(body, dict) else ""
    ok = bool(body.get("ok")) if isinstance(body, dict) else False
    if not re.fullmatch(r"[0-9]{6}", code):
        raise HTTPException(400, "send a 6-digit code")
    ip = _client_ip(request)
    u = current_user(request)
    if ok:
        result = await asyncio.to_thread(
            remote_pairing.approve, code,
            user_id=str(u.get("user_id") or u["tenant_id"] or ""),
            user_email=u["email"], tenant_id=u["tenant_id"],
        )
    else:
        result = await asyncio.to_thread(remote_pairing.deny, code)
    if result.get("state") == "not_found":
        raise HTTPException(404, "That code ran out or was already used")
    await asyncio.to_thread(sessions.audit, "pair-approve" if ok else "pair-deny", ip, code=code, by="audit-page", device_name=result.get("device_name"))
    return {"ok": True, "state": result.get("state"), "device_name": result.get("device_name")}


# -- Live changes feed (rows other chats post about live systems) --

def _review_authorized(request: Request, authorization: str | None) -> bool:
    supplied = (authorization or "")[7:].strip() if (authorization or "").lower().startswith("bearer ") else ""
    expected = os.getenv("COMMAND_CENTRE_REVIEW_TOKEN", "").strip()
    if supplied and expected and hmac.compare_digest(supplied.encode(), expected.encode()):
        return True
    if supplied and work.api_token_matches(supplied):
        return True
    return _client_ip(request) in {"127.0.0.1", "::1", "localhost"}


@app.post("/changes/rows")
async def api_changes_rows(request: Request, authorization: str | None = Header(default=None)):
    if not _review_authorized(request, authorization):
        return JSONResponse(status_code=401, content={"error": "needs Authorization: Bearer <review token>"}, headers={"WWW-Authenticate": "Bearer"})
    raw = await request.body()
    if len(raw) > changes.MAX_BODY:
        return JSONResponse(status_code=413, content={"error": "over 8 KB"})
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "send JSON"})
    # Auto-detect the machine that made the change when the sender did not say.
    if isinstance(body, dict) and not body.get("machine"):
        sender = request.headers.get("x-hivedeck-machine", "").strip()
        if not sender:
            ip = _client_ip(request)
            sender = "local / " + (os.getenv("COMMAND_CENTRE_LOCAL_MACHINE", "this machine"))
            if ip not in {"127.0.0.1", "::1", "localhost"}:
                sender = f"remote {ip}"
        body["machine"] = sender[:80]
    code, answer = await asyncio.to_thread(changes.upsert, body)
    await publish(Event(type="changes.row", task_id="system", payload={"rev": changes.rev()}))
    return JSONResponse(status_code=code, content=answer)


@app.post("/api/changes/rows")
async def api_changes_rows_alias(request: Request, authorization: str | None = Header(default=None)):
    """Same as /changes/rows but on the /api gateway prefix used by the deck."""
    return await api_changes_rows(request, authorization)


@app.get("/api/changes")
async def api_changes(
    request: Request,
    project: str = "",
    limit: int = 300,
    authorization: str | None = Header(default=None),
):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required for the changes feed")
    return await asyncio.to_thread(changes.listing, project[:40], limit)


@app.get("/api/changes/archive.json")
async def api_changes_archive(request: Request, authorization: str | None = Header(default=None)):
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required for the changes archive")
    document = await asyncio.to_thread(changes.archive_doc)
    name = f"live-changes-{changes.today()}.json"
    return JSONResponse(content=document, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/machines/{machine_id}/input")
async def api_machine_virtual_input(
    machine_id: str,
    request: Request,
    body: dict[str, Any] = Body(default={}),
    authorization: str | None = Header(default=None),
    x_command_centre_token: str | None = Header(default=None),
):
    """Inject virtual input only for an explicitly authenticated remote client."""
    u = current_user(request)
    if not u["is_owner"]:
        raise HTTPException(403, "Only the owner can control the local machine")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    if not remote_access_authorized(authorization, x_command_centre_token, request.cookies.get("command_centre_remote_token")):
        raise HTTPException(401, "Authenticated remote access is required for virtual input")
    action = str(body.get("action") or "")
    try:
        result = await asyncio.to_thread(input_control.send, action, x=body.get("x"), y=body.get("y"), button=str(body.get("button") or "left"), delta=int(body.get("delta") or 0), key=str(body.get("key") or ""), keys=body.get("keys") if isinstance(body.get("keys"), list) else None)
        await publish(Event(type="remote.virtual_input", task_id="system", payload={"action": action, "virtual": True}))
        return result
    except (WorkerError, ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))


def _ws_user(websocket: WebSocket) -> dict:
    """Identity for a WebSocket handshake (headers/cookies; no query secrets).

    Mirrors current_user() without a Request object, so the same verification
    rules apply before any data is sent. See F-03 in the security report.
    """
    client = websocket.client.host if websocket.client else ""
    is_local = client in auth.TRUSTED_PROXY_IPS
    principal = auth.principal_from_websocket(websocket)
    if principal:
        result = principal.as_dict()
        result["is_local"] = is_local
        return result
    paired = _paired_identity(websocket.cookies, websocket.headers)
    if paired:
        return paired
    if is_local and not auth.clerk_enabled() and not _production:
        return {"email": OWNER_EMAIL, "role": "owner", "is_owner": True,
                "tenant_id": OWNER_EMAIL, "is_local": True, "authenticated": True,
                "source": "local-dev"}
    return {"email": "", "role": "", "is_owner": False, "tenant_id": "",
            "is_local": is_local, "authenticated": False, "source": "anonymous"}


@app.post("/api/machines/{machine_id}/screen-ticket")
async def machine_screen_ticket(machine_id: str, request: Request):
    """One-use grant for the browser screen WebSocket (owner only)."""
    u = current_user(request)
    if not (u["authenticated"] and u["is_owner"]):
        raise HTTPException(403, "Owner access required")
    if machine_id != "local":
        raise HTTPException(404, "Only the local machine is available right now")
    ticket = uuid.uuid4().hex
    _ws_tickets[ticket] = {
        "machine_id": machine_id,
        "tenant_id": u["tenant_id"],
        "is_owner": True,
        "expires_at": time.time() + _WS_TICKET_TTL,
    }
    return {"ticket": ticket, "expires_in": _WS_TICKET_TTL}


@app.websocket("/ws/machines/{machine_id}/screen")
async def machine_screen_stream(websocket: WebSocket, machine_id: str):
    # Authenticate BEFORE accept: the screen of the physical host is owner-only.
    ticket = str(websocket.query_params.get("ticket") or "")
    grant = _ws_tickets.pop(ticket, None) if ticket else None
    if grant is not None:
        if grant.get("machine_id") != machine_id or grant["expires_at"] < time.time():
            await websocket.close(code=1008)
            return
    else:
        u = _ws_user(websocket)
        if not (u["authenticated"] and u["is_owner"]):
            await websocket.close(code=1008)
            return
    await websocket.accept()
    if machine_id != "local":
        await websocket.send_text(json.dumps({"type": "error", "error": "Only the local machine is available right now"}))
        await websocket.close(code=1008)
        return
    try:
        try:
            quality = max(40, min(int(websocket.query_params.get("quality", "78")), 90))
        except ValueError:
            quality = 78
        try:
            width = max(800, min(int(websocket.query_params.get("width", "1920")), 1920))
        except ValueError:
            width = 1920
        try:
            fps = max(1.0, min(float(websocket.query_params.get("fps", "4")), 8.0))
        except ValueError:
            fps = 4.0
        frame_delay = 1.0 / fps
        logger.info("screen stream connected: machine=%s quality=%s width=%s fps=%s", machine_id, quality, width, fps)
        # first frame quickly
        while True:
            try:
                frame = await asyncio.to_thread(machine_control.capture_screen_base64, quality, width)
                await websocket.send_text(json.dumps({"type": "frame", "ts": int(asyncio.get_event_loop().time() * 1000), "jpeg_b64": frame}))
            except WorkerError as exc:
                await websocket.send_text(json.dumps({"type": "error", "error": str(exc)}))
                await asyncio.sleep(2)
                continue
            except Exception as exc:
                await websocket.send_text(json.dumps({"type": "error", "error": f"Capture failed: {exc}"}))
                await asyncio.sleep(2)
                continue
            await asyncio.sleep(frame_delay)
    except WebSocketDisconnect:
        logger.info("screen stream disconnected: machine=%s", machine_id)
    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


@app.websocket("/ws/tasks/{task_id}")
async def task_events(websocket: WebSocket, task_id: str):
    # Authenticate and authorize the task's tenant before accepting. A
    # one-use ticket (issued over authenticated HTTP) is the browser path; the
    # header/cookie principal remains the fallback for local and paired devices.
    ticket = str(websocket.query_params.get("ticket") or "")
    grant = _ws_tickets.pop(ticket, None) if ticket else None
    task = tasks.get(task_id)
    if grant is not None:
        if grant.get("task_id") != task_id or grant["expires_at"] < time.time() or task is None:
            await websocket.close(code=1008)
            return
        u = {"authenticated": True, "tenant_id": grant["tenant_id"], "is_owner": grant["is_owner"]}
    else:
        u = _ws_user(websocket)
        if not u["authenticated"] or task is None or (not u["is_owner"] and task.tenant_id != u["tenant_id"]):
            await websocket.close(code=1008)
            return
    await websocket.accept()
    queue: asyncio.Queue[str] = asyncio.Queue()
    subscribers[task_id].add(queue)
    try:
        await websocket.send_text(json.dumps({"type": "task.snapshot", "task_id": task_id, "payload": task.model_dump(mode="json")}))
        while True:
            await websocket.send_text(await queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        subscribers[task_id].discard(queue)


# -- External compute providers (Kaggle / Colab / Fly / Railway) --

def _compute_guard(request: Request, authorization: str | None) -> None:
    if not _local_or_paired(request, authorization):
        raise HTTPException(401, "Authenticated access is required")


@app.get("/api/compute/status")
async def api_compute_status(request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    return await asyncio.to_thread(compute_providers.status)


@app.post("/api/compute/{provider}/config")
async def api_compute_config(provider: str, request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await asyncio.to_thread(compute_providers.save_provider, provider, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/compute/kaggle/test")
async def api_compute_kaggle_test(request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await compute_providers.kaggle_test()
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/compute/kaggle/kernels")
async def api_compute_kaggle_kernels(request: Request, page_size: int = 20, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await compute_providers.kaggle_kernels(page_size)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/compute/kaggle/kernel-status/{user}/{slug}")
async def api_compute_kaggle_kernel_status(user: str, slug: str, request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await compute_providers.kaggle_kernel_status(user, slug)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/compute/colab/session")
async def api_compute_colab_session(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    label = str(body.get("label") or "Colab")
    return await asyncio.to_thread(compute_providers.create_colab_session, label)


@app.get("/api/compute/colab/{session_id}/jobs")
async def api_compute_colab_jobs(session_id: str, request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await asyncio.to_thread(compute_providers.colab_jobs, session_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/compute/colab/{session_id}/enqueue")
async def api_compute_colab_enqueue(session_id: str, request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    command = str(body.get("command") or "").strip()
    if not command:
        raise HTTPException(400, "command is required")
    try:
        return await asyncio.to_thread(compute_providers.colab_enqueue, session_id, command)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


def _colab_bearer(authorization: str | None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


@app.post("/api/compute/colab/{session_id}/heartbeat")
async def api_compute_colab_heartbeat(session_id: str, authorization: str | None = Header(default=None)):
    token = _colab_bearer(authorization)
    try:
        return await asyncio.to_thread(compute_providers.colab_heartbeat, session_id, token)
    except ValueError as exc:
        raise HTTPException(401, str(exc))


@app.get("/api/compute/colab/{session_id}/poll")
async def api_compute_colab_poll(session_id: str, authorization: str | None = Header(default=None)):
    token = _colab_bearer(authorization)
    try:
        return await asyncio.to_thread(compute_providers.colab_poll, session_id, token)
    except ValueError as exc:
        raise HTTPException(401, str(exc))


@app.post("/api/compute/colab/{session_id}/result")
async def api_compute_colab_result(session_id: str, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    token = _colab_bearer(authorization)
    try:
        return await asyncio.to_thread(
            compute_providers.colab_result,
            session_id,
            token,
            str(body.get("job_id") or ""),
            bool(body.get("ok")),
            str(body.get("output") or ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/compute/{provider}/template")
async def api_compute_template(provider: str, request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await asyncio.to_thread(compute_providers.worker_template, provider)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


# -- Fan / thermal controls --

@app.get("/api/fan/status")
async def api_fan_status(request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    return await asyncio.to_thread(fan_control.status)


@app.get("/api/fan/hogs")
async def api_fan_hogs(request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    return await asyncio.to_thread(fan_control.find_cpu_hogs)


@app.post("/api/fan/power-plan")
async def api_fan_power_plan(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    try:
        return await asyncio.to_thread(fan_control.set_power_plan, str(body.get("plan") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/fan/cooler-boost")
async def api_fan_cooler_boost(request: Request, authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    return await asyncio.to_thread(fan_control.cooler_boost)


@app.post("/api/fan/folding")
async def api_fan_folding(request: Request, body: dict[str, Any] = Body(default={}), authorization: str | None = Header(default=None)):
    _compute_guard(request, authorization)
    return await asyncio.to_thread(fan_control.stop_folding, bool(body.get("enable", False)))

