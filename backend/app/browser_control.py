"""Lightweight browser control for Hivedeck.

V1: local Playwright/Chromium session controlled by backend endpoints.
Designed so the "brain" (routing/auth/tenancy) stays in Hivedeck backend while
execution can later move to a local hive agent for localhost/private targets.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import WorkerError


@dataclass
class BrowserSession:
    id: str
    tenant_id: str
    created_at: float = field(default_factory=time.time)
    url: str = "about:blank"
    title: str = ""
    _playwright: Any = None
    _browser: Any = None
    _context: Any = None
    _page: Any = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tenant_id": self.tenant_id,
            "url": self.url,
            "title": self.title,
            "created_at": self.created_at,
            "active": self._page is not None,
        }


_SESSIONS: dict[str, BrowserSession] = {}
_TENANT_SESSION: dict[str, str] = {}


def _tenant(tenant_id: str) -> str:
    return (tenant_id or "owner").strip().lower() or "owner"


async def _ensure_playwright():
    try:
        from playwright.async_api import async_playwright  # type: ignore
    except Exception as exc:
        raise WorkerError(
            "Browser control needs Playwright installed on the machine running this backend. "
            "Install with: pip install playwright && python -m playwright install chromium"
        ) from exc
    return async_playwright


async def start_session(tenant_id: str, url: str = "") -> dict[str, Any]:
    tid = _tenant(tenant_id)
    existing = _TENANT_SESSION.get(tid)
    if existing and existing in _SESSIONS:
        s = _SESSIONS[existing]
        if s._page is not None:
            if url:
                await navigate(s.id, tid, url)
            return s.snapshot()

    sid = uuid.uuid4().hex[:12]
    session = BrowserSession(id=sid, tenant_id=tid)
    async_playwright = await _ensure_playwright()
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=True)
    context = await browser.new_context(viewport={"width": 1280, "height": 800})
    page = await context.new_page()
    session._playwright = pw
    session._browser = browser
    session._context = context
    session._page = page
    _SESSIONS[sid] = session
    _TENANT_SESSION[tid] = sid
    if url:
        await navigate(sid, tid, url)
    else:
        await page.goto("about:blank")
    return session.snapshot()


def _get(session_id: str, tenant_id: str) -> BrowserSession:
    s = _SESSIONS.get(session_id)
    if not s or s.tenant_id != _tenant(tenant_id):
        raise WorkerError("Browser session not found")
    if s._page is None:
        raise WorkerError("Browser session is not active")
    return s


async def close_session(session_id: str, tenant_id: str) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        try:
            if s._context: await s._context.close()
            if s._browser: await s._browser.close()
            if s._playwright: await s._playwright.stop()
        finally:
            s._page = None
            _SESSIONS.pop(session_id, None)
            if _TENANT_SESSION.get(s.tenant_id) == session_id:
                _TENANT_SESSION.pop(s.tenant_id, None)
    return {"ok": True, "id": session_id}


async def navigate(session_id: str, tenant_id: str, url: str) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    target = (url or "").strip()
    if not target:
        raise WorkerError("url is required")
    if not re.match(r"^https?://", target):
        target = "https://" + target
    async with s._lock:
        await s._page.goto(target, wait_until="domcontentloaded", timeout=30000)
        s.url = s._page.url
        s.title = await s._page.title()
    return s.snapshot()


async def screenshot(session_id: str, tenant_id: str, full_page: bool = False, quality: int = 55) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        data = await s._page.screenshot(full_page=bool(full_page), type="jpeg", quality=max(30, min(90, int(quality))))
        s.url = s._page.url
        s.title = await s._page.title()
    return {"ok": True, "url": s.url, "title": s.title, "mime": "image/jpeg", "base64": base64.b64encode(data).decode("ascii")}


async def click(session_id: str, tenant_id: str, selector: str | None = None, text: str | None = None) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        if selector:
            await s._page.click(selector, timeout=8000)
        elif text:
            await s._page.get_by_text(text, exact=False).first.click(timeout=8000)
        else:
            raise WorkerError("selector or text is required")
        s.url = s._page.url
        s.title = await s._page.title()
    return s.snapshot()


async def type_text(session_id: str, tenant_id: str, text: str, selector: str | None = None, press_enter: bool = False) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    if not text:
        raise WorkerError("text is required")
    async with s._lock:
        if selector:
            await s._page.fill(selector, text, timeout=8000)
        else:
            await s._page.keyboard.type(text)
        if press_enter:
            await s._page.keyboard.press("Enter")
        s.url = s._page.url
        s.title = await s._page.title()
    return s.snapshot()


async def inspect_dom(session_id: str, tenant_id: str, selector: str = "body") -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        result = await s._page.evaluate(
            """(selector) => {
                const el = document.querySelector(selector);
                if (!el) return { found: false, selector };
                const r = el.getBoundingClientRect();
                const attrs = {};
                for (const a of (el.attributes || [])) attrs[a.name] = a.value;
                return {
                  found: true,
                  selector,
                  tag: el.tagName.toLowerCase(),
                  id: el.id || null,
                  classes: Array.from(el.classList || []),
                  text: (el.innerText || el.textContent || '').trim().slice(0, 500),
                  value: ('value' in el) ? (el.value || '') : null,
                  attrs,
                  box: { x: r.x, y: r.y, width: r.width, height: r.height },
                  childCount: el.children ? el.children.length : 0,
                };
            }""",
            selector,
        )
        return {"ok": True, "url": s._page.url, "title": await s._page.title(), "element": result}


async def pick_at(session_id: str, tenant_id: str, x: float, y: float) -> dict[str, Any]:
    """Inspect the element at a viewport point (used by UI click-to-pick)."""
    s = _get(session_id, tenant_id)
    async with s._lock:
        result = await s._page.evaluate(
            """({x,y}) => {
                const el = document.elementFromPoint(x, y);
                if (!el) return { found: false };
                const r = el.getBoundingClientRect();
                const attrs = {};
                for (const a of (el.attributes || [])) attrs[a.name] = a.value;
                // simple selector
                let sel = el.tagName.toLowerCase();
                if (el.id) sel = '#' + CSS.escape(el.id);
                else if (el.getAttribute('data-testid')) sel = `[data-testid="${el.getAttribute('data-testid')}"]`;
                else if (el.classList.length) sel += '.' + Array.from(el.classList).slice(0,2).map(c=>CSS.escape(c)).join('.');
                return {
                  found: true,
                  selector: sel,
                  tag: el.tagName.toLowerCase(),
                  id: el.id || null,
                  classes: Array.from(el.classList || []),
                  text: (el.innerText || el.textContent || '').trim().slice(0, 500),
                  outerHTML: (el.outerHTML || '').slice(0, 1200),
                  attrs,
                  box: { x: r.x, y: r.y, width: r.width, height: r.height },
                };
            }""",
            {"x": x, "y": y},
        )
        return {"ok": True, "url": s._page.url, "title": await s._page.title(), "element": result}


def status(tenant_id: str) -> dict[str, Any]:
    tid = _tenant(tenant_id)
    sid = _TENANT_SESSION.get(tid)
    s = _SESSIONS.get(sid) if sid else None
    return {"active": bool(s and s._page), "session": s.snapshot() if s else None}


async def go_back(session_id: str, tenant_id: str) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        await s._page.go_back(wait_until="domcontentloaded", timeout=15000)
        s.url = s._page.url; s.title = await s._page.title()
    return s.snapshot()


async def go_forward(session_id: str, tenant_id: str) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        await s._page.go_forward(wait_until="domcontentloaded", timeout=15000)
        s.url = s._page.url; s.title = await s._page.title()
    return s.snapshot()


async def reload_page(session_id: str, tenant_id: str) -> dict[str, Any]:
    s = _get(session_id, tenant_id)
    async with s._lock:
        await s._page.reload(wait_until="domcontentloaded", timeout=15000)
        s.url = s._page.url; s.title = await s._page.title()
    return s.snapshot()


# --- HTML artifact preview tickets -------------------------------------------
# Agents write HTML artifacts (e.g. carousel.html) into their EC2 workspaces.
# The deck Browser runs on the Windows PC, so it cannot open EC2 file paths.
# Minting a short-lived one-use ticket lets that browser fetch the file over
# HTTPS from the public deck origin instead.
_FILE_TICKETS: dict[str, dict[str, Any]] = {}
_FILE_TICKET_TTL = 300
_FILE_MAX_BYTES = 5 * 1024 * 1024


def _workspace_base() -> Path:
    return Path(os.getenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/home/ubuntu/hivedeck-agent-workspace")).resolve()


def validate_artifact_path(tenant_id: str, is_owner: bool, raw_path: str) -> Path:
    """Resolve an agent-workspace HTML path for this tenant or raise WorkerError."""
    from .agents import _safe_segment

    candidate = (raw_path or "").strip()
    if not candidate or not Path(candidate).is_absolute():
        raise WorkerError("path must be an absolute workspace file path")
    resolved = Path(candidate).resolve()
    if resolved.suffix.lower() not in {".html", ".htm"}:
        raise WorkerError("only HTML files can be previewed")
    try:
        rel = resolved.relative_to(_workspace_base())
    except ValueError:
        raise WorkerError("file is outside the agent workspace") from None
    if not is_owner:
        tenant_seg = _safe_segment(tenant_id or "local")
        if not rel.parts or rel.parts[0] != tenant_seg:
            raise WorkerError("file belongs to another profile")
    if not resolved.is_file():
        raise WorkerError("file not found")
    if resolved.stat().st_size > _FILE_MAX_BYTES:
        raise WorkerError("file is too large to preview")
    return resolved


def mint_file_ticket(tenant_id: str, is_owner: bool, raw_path: str) -> dict[str, Any]:
    resolved = validate_artifact_path(tenant_id, is_owner, raw_path)
    now = time.time()
    for stale in [t for t, rec in _FILE_TICKETS.items() if float(rec.get("exp") or 0) < now]:
        _FILE_TICKETS.pop(stale, None)
    ticket = uuid.uuid4().hex
    _FILE_TICKETS[ticket] = {
        "path": str(resolved), "tenant_id": _tenant(tenant_id),
        "exp": now + _FILE_TICKET_TTL,
    }
    public_base = os.getenv("HIVEDECK_PUBLIC_URL", "https://deck.hivedeck.online").strip().rstrip("/")
    return {"url": f"{public_base}/api/artifacts/file?ticket={ticket}", "expires_in": _FILE_TICKET_TTL}


def consume_file_ticket(ticket: str) -> Path | None:
    record = _FILE_TICKETS.pop(str(ticket or ""), None)  # one-use
    if not record or time.time() > float(record.get("exp") or 0):
        return None
    path = Path(str(record.get("path") or ""))
    try:
        path.resolve().relative_to(_workspace_base())
    except Exception:
        return None
    return path if path.is_file() else None
