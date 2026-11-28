"""Windows equivalents for the reference's tabs, projects, and agent panes."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from . import machine_control


_WINDOWS_PATH = re.compile(r"(?P<path>[A-Za-z]:\\[^\"\r\n]+)")


def _vscode_projects() -> list[dict[str, Any]]:
    projects: dict[str, dict[str, Any]] = {}
    for proc in machine_control.list_processes(query="", limit=1000):
        name = str(proc.get("name") or "").lower()
        if name not in {"code.exe", "code-insiders.exe", "codium.exe"}:
            continue
        command = str(proc.get("cmdline") or "")
        for match in _WINDOWS_PATH.finditer(command):
            raw = match.group("path").rstrip(" ,)")
            candidate = Path(raw)
            if not candidate.is_dir():
                continue
            key = str(candidate.resolve())
            projects[key] = {
                "id": f"project:{key}",
                "path": key,
                "name": candidate.name or key,
                "open": True,
                "client": name.removesuffix(".exe"),
                "pid": proc.get("pid"),
            }
    return list(projects.values())


def list_items(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    browser = machine_control.list_browser_tabs()
    panes = [
        {
            "id": f"task:{task.get('id')}",
            "pane": str(task.get("id")),
            "label": str(task.get("prompt") or "Untitled task")[:120],
            "status": str(task.get("status") or "unknown"),
            "agent": str(task.get("agent_id") or "unknown"),
            "client": "command-centre",
        }
        for task in tasks
        if str(task.get("status")) not in {"completed", "failed", "cancelled"}
    ]
    return {
        "tabs": browser.get("tabs", []) if isinstance(browser, dict) else [],
        "browser_available": bool(browser.get("available")) if isinstance(browser, dict) else False,
        "projects": _vscode_projects(),
        "panes": panes,
    }
