"""Persistent project and work-session records for the Command Centre.

The reference app stores project activity separately from agent tasks.  This
Windows implementation keeps the same useful boundary with a small local
SQLite database so it works without a cloud account and never invents rows.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

STATUSES = ("todo", "doing", "waiting", "done")
PRIORITIES = ("high", "normal", "low")
COLORS = ("blue", "green", "amber", "purple", "teal", "pink", "grey")


def _db_path() -> Path:
    configured = os.getenv("COMMAND_CENTRE_WORK_DB", "").strip()
    path = Path(configured) if configured else Path(__file__).resolve().parents[2] / ".run" / "command-centre-work.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            root TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS work_entries (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            note TEXT NOT NULL DEFAULT '',
            started_at TEXT NOT NULL,
            ended_at TEXT,
            minutes REAL
        );
        CREATE INDEX IF NOT EXISTS work_entries_project_started ON work_entries(project_id, started_at DESC);
        CREATE TABLE IF NOT EXISTS work_tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            project_id TEXT,
            status TEXT NOT NULL DEFAULT 'todo',
            priority TEXT NOT NULL DEFAULT 'normal',
            due TEXT,
            today TEXT,
            today_at REAL,
            waiting_on TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            ref TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            order_at REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL DEFAULT 'page',
            done_at TEXT,
            prev_status TEXT
        );
        CREATE INDEX IF NOT EXISTS work_tasks_status ON work_tasks(status, order_at);
        CREATE INDEX IF NOT EXISTS work_tasks_project ON work_tasks(project_id);
        CREATE INDEX IF NOT EXISTS work_tasks_today ON work_tasks(today);
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
    if "client" not in columns:
        conn.execute("ALTER TABLE projects ADD COLUMN client TEXT NOT NULL DEFAULT ''")
    if "color" not in columns:
        conn.execute("ALTER TABLE projects ADD COLUMN color TEXT NOT NULL DEFAULT 'blue'")
    return conn


def _project(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def list_projects() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT id, name, root, client, color, active, created_at FROM projects ORDER BY active DESC, created_at DESC").fetchall()
        return [_project(row) for row in rows]


def create_project(name: str, root: str = "", client: str = "", color: str = "blue") -> dict[str, Any]:
    project = {
        "id": str(uuid.uuid4()),
        "name": name.strip(),
        "root": root.strip(),
        "client": client.strip(),
        "color": color if color in COLORS else "blue",
        "active": 1,
        "created_at": _now(),
    }
    if not project["name"]:
        raise ValueError("Project name is required")
    with _connect() as conn:
        conn.execute(
            "INSERT INTO projects(id, name, root, client, color, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (project["id"], project["name"], project["root"], project["client"], project["color"], project["active"], project["created_at"]),
        )
    return project


def list_entries(project_id: str | None = None) -> list[dict[str, Any]]:
    with _connect() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM work_entries WHERE project_id = ? ORDER BY started_at DESC LIMIT 500", (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM work_entries ORDER BY started_at DESC LIMIT 500").fetchall()
        return [dict(row) for row in rows]


def start_entry(project_id: str, note: str = "") -> dict[str, Any]:
    entry = {"id": str(uuid.uuid4()), "project_id": project_id, "note": note.strip(), "started_at": _now(), "ended_at": None, "minutes": None}
    with _connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id = ? AND active = 1", (project_id,)).fetchone():
            raise ValueError("Active project was not found")
        active = conn.execute("SELECT id FROM work_entries WHERE ended_at IS NULL LIMIT 1").fetchone()
        if active:
            raise ValueError("A work timer is already running")
        conn.execute("INSERT INTO work_entries(id, project_id, note, started_at, ended_at, minutes) VALUES (?, ?, ?, ?, ?, ?)", tuple(entry.values()))
    return entry


def stop_entry(entry_id: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM work_entries WHERE id = ?", (entry_id,)).fetchone()
        if not row:
            raise ValueError("Work entry was not found")
        if row["ended_at"]:
            return dict(row)
        ended = datetime.now(timezone.utc)
        started = datetime.fromisoformat(str(row["started_at"]).replace("Z", "+00:00"))
        minutes = max(0.0, round((ended - started).total_seconds() / 60.0, 2))
        conn.execute("UPDATE work_entries SET ended_at = ?, minutes = ? WHERE id = ?", (ended.isoformat(), minutes, entry_id))
        result = dict(conn.execute("SELECT * FROM work_entries WHERE id = ?", (entry_id,)).fetchone())
        return result


# --- task model -------------------------------------------------------------
#
# Tasks live in the same SQLite file as projects and work entries, but in their
# own table.  The field set and the two entry points mirror the reference
# tracker: `apply()` is the page's one-change call and the `api_*` functions are
# the token-scoped /api/v1 surface used by chats and the `tools/work` CLI.

API_FIELDS = {"title", "project", "status", "priority", "due", "today", "note", "waiting_on", "link", "ref"}


def _text(value: Any, limit: int) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value or "")).strip()
    return cleaned[:limit]


def _day(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", raw):
        return None
    try:
        date.fromisoformat(raw)
    except ValueError:
        return None
    return raw


def _today_iso() -> str:
    return date.today().isoformat()


def _resolve_day(value: Any) -> str | None:
    raw = str(value or "").strip().lower()
    if raw == "today":
        return _today_iso()
    if raw == "tomorrow":
        return (date.fromisoformat(_today_iso()) + timedelta(days=1)).isoformat()
    return _day(raw)


def _projects_by_id(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {row["id"]: dict(row) for row in conn.execute("SELECT * FROM projects").fetchall()}


def _task_dict(row: sqlite3.Row | dict[str, Any], projects: dict[str, dict[str, Any]]) -> dict[str, Any]:
    task = dict(row)
    project = projects.get(str(task.get("project_id") or ""))
    task["project"] = task.get("project_id")
    task["project_name"] = project.get("name") if project else None
    task["project_client"] = project.get("client") if project else None
    return task


def _find_project(value: Any, projects: list[dict[str, Any]]) -> dict[str, Any]:
    wanted = " ".join(str(value or "").lower().split())
    if not wanted:
        raise LookupError("no project given")
    live = [item for item in projects if item.get("active")]
    tests = (
        lambda item: str(item.get("id")) == str(value),
        lambda item: " ".join(str(item.get("name") or "").lower().split()) == wanted,
        lambda item: " ".join(str(item.get("name") or "").lower().split()).startswith(wanted),
        lambda item: " ".join(str(item.get("client") or "").lower().split()).startswith(wanted),
    )
    for test in tests:
        hits = [item for item in live if test(item)] or [item for item in projects if test(item)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            names = ", ".join(str(item.get("name")) for item in hits)
            raise LookupError(f"'{value}' matches more than one project: {names}")
    names = ", ".join(str(item.get("name")) for item in live)
    raise LookupError(f"no project '{value}'; projects are: {names}")


def list_tasks(project: str | None = None, status: str | None = None, q: str | None = None, open_only: bool = False, today: str | None = None) -> list[dict[str, Any]]:
    with _connect() as conn:
        projects = _projects_by_id(conn)
        rows = conn.execute("SELECT * FROM work_tasks").fetchall()
    tasks = [_task_dict(row, projects) for row in rows]
    if today:
        wanted = _resolve_day(today)
        if not wanted:
            raise ValueError("today must be YYYY-MM-DD, today or tomorrow")
        tasks = [task for task in tasks if task.get("today") == wanted]
    if project:
        match = _find_project(project, list(projects.values()))
        tasks = [task for task in tasks if task.get("project_id") == match["id"]]
    if status:
        wanted_statuses = {part.strip() for part in str(status).split(",") if part.strip()}
        if wanted_statuses - set(STATUSES):
            raise ValueError("status must be one of " + ", ".join(STATUSES))
        tasks = [task for task in tasks if task.get("status") in wanted_statuses]
    if open_only:
        tasks = [task for task in tasks if task.get("status") != "done"]
    if q:
        needle = " ".join(str(q).lower().split())
        tasks = [task for task in tasks if any(needle in " ".join(str(task.get(key) or "").lower().split()) for key in ("title", "note", "ref", "waiting_on"))]
    if today:
        tasks.sort(key=lambda task: (task.get("status") == "done", task.get("today_at") or 0, task.get("order_at") or 0))
    else:
        rank = {"doing": 0, "todo": 1, "waiting": 2, "done": 3}
        tasks.sort(key=lambda task: (rank.get(str(task.get("status")), 9), task.get("project_id") or "", task.get("order_at") or 0))
    return tasks


def get_task(identifier: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM work_tasks WHERE id = ?", (identifier,)).fetchone()
        if not row:
            raise LookupError(f"no task {identifier}")
        return _task_dict(row, _projects_by_id(conn))


def _stamp(old: Any, line: Any) -> str:
    note = str(old or "").rstrip()
    note = (note + "\n" if note else "") + f"{_today_iso()}: {_text(line, 1000)}"
    return note[-4000:]


def save_task(body: dict[str, Any], by: str = "page") -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("Task must be an object")
    with _connect() as conn:
        projects = _projects_by_id(conn)
        existing = None
        if body.get("id"):
            row = conn.execute("SELECT * FROM work_tasks WHERE id = ?", (str(body["id"]),)).fetchone()
            existing = dict(row) if row else None
        now = _now()
        stamp = time.time()
        task: dict[str, Any] = dict(existing or {})
        task.update({
            "id": task.get("id") or "t" + uuid.uuid4().hex[:10],
            "title": task.get("title") or "",
            "project_id": task.get("project_id"),
            "status": task.get("status") or "todo",
            "priority": task.get("priority") or "normal",
            "due": task.get("due"),
            "today": task.get("today"),
            "today_at": task.get("today_at"),
            "waiting_on": task.get("waiting_on") or "",
            "link": task.get("link") or "",
            "ref": task.get("ref") or "",
            "source": task.get("source") or "",
            "note": task.get("note") or "",
            "order_at": task.get("order_at") or stamp,
            "created_at": task.get("created_at") or now,
            "updated_at": now,
            "updated_by": by,
            "done_at": task.get("done_at"),
            "prev_status": task.get("prev_status"),
        })
        if "title" in body:
            task["title"] = _text(body.get("title"), 200)
        if not task["title"]:
            raise ValueError("A task needs a title")
        if "project" in body:
            raw_project = str(body.get("project") or "").strip()
            if not raw_project:
                task["project_id"] = None
            elif raw_project in projects:
                task["project_id"] = raw_project
            else:
                task["project_id"] = _find_project(raw_project, list(projects.values()))["id"]
        if "status" in body:
            status = str(body.get("status") or "").strip()
            if status not in STATUSES:
                raise ValueError("status must be one of " + ", ".join(STATUSES))
            if status == "done" and task.get("status") != "done":
                task["done_at"] = now
                task["prev_status"] = task.get("status") or "todo"
            if status != "done":
                task["done_at"] = None
                task["prev_status"] = None
            task["status"] = status
        if "priority" in body:
            priority = str(body.get("priority") or "").strip()
            if priority not in PRIORITIES:
                raise ValueError("priority must be one of " + ", ".join(PRIORITIES))
            task["priority"] = priority
        if "due" in body:
            due = str(body.get("due") or "").strip()
            if due and not _day(due):
                raise ValueError("due must be YYYY-MM-DD (or empty to clear it)")
            task["due"] = _day(due)
        if "today" in body:
            planned = _resolve_day(body.get("today"))
            if str(body.get("today") or "").strip() and not planned:
                raise ValueError("today must be YYYY-MM-DD, today or tomorrow (or empty to take it off the Today list)")
            if planned != task.get("today"):
                task["today_at"] = stamp if planned else None
            task["today"] = planned
        if "waiting_on" in body:
            task["waiting_on"] = _text(body.get("waiting_on"), 60)
        if "link" in body:
            link = _text(body.get("link"), 500)
            task["link"] = link if re.match(r"https?://", link) else ""
        if "ref" in body:
            task["ref"] = _text(body.get("ref"), 80)
        if "source" in body:
            task["source"] = _text(body.get("source"), 60)
        if "note" in body:
            task["note"] = _text(body.get("note"), 4000)
        if "order" in body and isinstance(body.get("order"), (int, float)):
            task["order_at"] = float(body["order"])
        columns = (
            "id", "title", "project_id", "status", "priority", "due", "today", "today_at",
            "waiting_on", "link", "ref", "source", "note", "order_at", "created_at",
            "updated_at", "updated_by", "done_at", "prev_status",
        )
        values = tuple(task.get(column) for column in columns)
        if existing:
            assignments = ", ".join(f"{column} = ?" for column in columns[1:])
            conn.execute(f"UPDATE work_tasks SET {assignments} WHERE id = ?", values[1:] + (task["id"],))
        else:
            conn.execute(
                f"INSERT INTO work_tasks({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                values,
            )
        fresh = conn.execute("SELECT * FROM work_tasks WHERE id = ?", (task["id"],)).fetchone()
        return _task_dict(fresh, _projects_by_id(conn))


def delete_task(identifier: str) -> dict[str, Any]:
    with _connect() as conn:
        conn.execute("DELETE FROM work_tasks WHERE id = ?", (identifier,))
    return {"deleted": identifier}


def plan_tasks(ids: list[Any], day: Any) -> dict[str, Any]:
    raw = str(day or "").strip()
    if raw and not _resolve_day(raw):
        raise ValueError("today must be a date")
    planned = _resolve_day(raw) if raw else None
    changed = []
    for identifier in [value for value in ids if isinstance(value, str)][:200]:
        try:
            changed.append(save_task({"id": identifier, "today": planned or ""}))
        except LookupError:
            continue
    return {"planned": planned, "tasks": changed}


def save_project(body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("Project must be an object")
    with _connect() as conn:
        existing = None
        if body.get("id"):
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (str(body["id"]),)).fetchone()
            existing = dict(row) if row else None
        now = (existing or {}).get("created_at") or _now()
        project = {
            "id": (existing or {}).get("id") or str(uuid.uuid4()),
            "name": _text(body.get("name", (existing or {}).get("name")), 60),
            "root": _text(body.get("root", body.get("workspace", (existing or {}).get("root", ""))), 200),
            "client": _text(body.get("client", (existing or {}).get("client", "")), 80),
            "color": str(body.get("color", (existing or {}).get("color", "blue"))),
            "active": 0 if bool(body.get("archived", not (existing or {}).get("active", 1))) else 1,
            "created_at": now,
        }
        if project["color"] not in COLORS:
            project["color"] = "blue"
        if not project["name"]:
            raise ValueError("A project needs a name")
        if existing:
            conn.execute(
                "UPDATE projects SET name = ?, root = ?, client = ?, color = ?, active = ? WHERE id = ?",
                (project["name"], project["root"], project["client"], project["color"], project["active"], project["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO projects(id, name, root, client, color, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project["id"], project["name"], project["root"], project["client"], project["color"], project["active"], project["created_at"]),
            )
        return project


def delete_project(identifier: str) -> dict[str, Any]:
    with _connect() as conn:
        open_tasks = conn.execute("SELECT COUNT(*) FROM work_tasks WHERE project_id = ?", (identifier,)).fetchone()[0]
        if open_tasks:
            conn.execute("UPDATE projects SET active = 0 WHERE id = ?", (identifier,))
            return {"archived": identifier}
        conn.execute("DELETE FROM projects WHERE id = ?", (identifier,))
        return {"deleted": identifier}


def snapshot() -> dict[str, Any]:
    with _connect() as conn:
        projects = [dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY active DESC, created_at DESC").fetchall()]
        by_id = {project["id"]: project for project in projects}
        tasks = [_task_dict(row, by_id) for row in conn.execute("SELECT * FROM work_tasks ORDER BY order_at").fetchall()]
    return {"rev": int(time.time() * 1000), "updated": _now(), "projects": projects, "tasks": tasks}


def apply(body: dict[str, Any]) -> dict[str, Any]:
    """One page change, mirroring the reference tracker's op names."""
    op = str(body.get("op") or "").strip()
    if op == "task.save":
        save_task(body.get("task") or {})
    elif op == "task.delete":
        delete_task(str(body.get("id") or ""))
    elif op == "tasks.plan":
        if "today" not in body:
            raise ValueError('tasks.plan needs today (a date, or "" to take them off)')
        plan_tasks(body.get("ids") if isinstance(body.get("ids"), list) else [], body.get("today"))
    elif op == "project.save":
        save_project(body.get("project") or {})
    elif op == "project.delete":
        delete_project(str(body.get("id") or ""))
    else:
        raise ValueError("Unknown work action")
    return snapshot()


def api_projects() -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    with _connect() as conn:
        projects = [dict(row) for row in conn.execute("SELECT * FROM projects").fetchall()]
        for row in conn.execute("SELECT project_id, COUNT(*) AS n FROM work_tasks WHERE status != 'done' GROUP BY project_id").fetchall():
            counts[str(row["project_id"])] = int(row["n"])
    return [
        {
            "id": project["id"],
            "name": project.get("name"),
            "client": project.get("client", ""),
            "workspace": project.get("root") or "",
            "color": project.get("color") or "blue",
            "archived": not bool(project.get("active", 1)),
            "open_tasks": counts.get(project["id"], 0),
        }
        for project in projects
    ]


def _api_check(body: Any, create: bool) -> str | None:
    if not isinstance(body, dict):
        return "send a JSON object"
    bad = set(body) - API_FIELDS - {"source"}
    if bad:
        return "unknown field(s): " + ", ".join(sorted(bad)) + "; allowed: " + ", ".join(sorted(API_FIELDS | {"source"}))
    for key, value in body.items():
        if value is not None and not isinstance(value, str):
            return f"{key} must be a string"
    if "status" in body and body["status"] not in STATUSES:
        return "status must be one of " + ", ".join(STATUSES)
    if "priority" in body and body["priority"] not in PRIORITIES:
        return "priority must be one of " + ", ".join(PRIORITIES)
    if body.get("due") and not _day(body["due"]):
        return "due must be YYYY-MM-DD (or empty to clear it)"
    if body.get("today") and not _resolve_day(body["today"]):
        return "today must be YYYY-MM-DD, today or tomorrow (or empty to take it off the Today list)"
    if body.get("link") and not re.match(r"https?://", str(body["link"])):
        return "link must start with http:// or https://"
    if (create or "title" in body) and not _text(body.get("title"), 200):
        return "a task needs a title"
    return None


def _load_projects() -> list[dict[str, Any]]:
    with _connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM projects").fetchall()]


def api_add(body: dict[str, Any]) -> dict[str, Any]:
    problem = _api_check(body, True)
    if problem:
        raise ValueError(problem)
    source = _text(body.get("source"), 60)
    by = f"api:{source}" if source else "api"
    projects = _load_projects()
    values = {key: value for key, value in body.items() if value is not None}
    if values.get("project"):
        values["project"] = _find_project(values["project"], projects)["id"]
    elif source:
        matched = next((item for item in projects if " ".join(str(item.get("root") or "").lower().split()) == " ".join(source.lower().split())), None)
        values["project"] = matched["id"] if matched else None
    else:
        values["project"] = None
    by_id = {item["id"]: item for item in projects}
    existing = None
    if values.get("project") or values.get("ref") or values.get("title"):
        for row in list_tasks():
            if row.get("status") == "done" or row.get("project_id") != values.get("project"):
                continue
            same_ref = values.get("ref") and " ".join(str(row.get("ref") or "").lower().split()) == " ".join(str(values["ref"]).lower().split())
            same_title = " ".join(str(row.get("title") or "").lower().split()) == " ".join(str(values.get("title") or "").lower().split())
            if same_ref or same_title:
                existing = row
                break
    if existing:
        values.pop("source", None)
        if " ".join(str(existing.get("title") or "").lower().split()) == " ".join(str(values.get("title") or "").lower().split()):
            values.pop("title", None)
        if values.get("note") and " ".join(str(values["note"]).lower().split()) not in " ".join(str(existing.get("note") or "").lower().split()):
            values["note"] = _stamp(existing.get("note"), values["note"]) if existing.get("note") else values["note"]
        elif "note" in values:
            values.pop("note", None)
    elif source:
        values["source"] = source
    if values.get("waiting_on") and "status" not in values:
        values["status"] = "waiting"
    values["id"] = (existing or {}).get("id") or "t" + uuid.uuid4().hex[:10]
    task = save_task(values, by)
    return {"created": existing is None, "task": task}


def api_update(identifier: str, body: dict[str, Any], done: bool = False, note: str | None = None) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("send a JSON object")
    values = dict(body)
    source = _text(values.pop("source", None), 60)
    if note is not None:
        if not isinstance(note, str) or not _text(note, 1000):
            raise ValueError('send {"text": "..."}')
        values = {}
    problem = _api_check(values, False)
    if problem:
        raise ValueError(problem)
    existing = get_task(identifier)
    if values.get("project"):
        values["project"] = _find_project(values["project"], _load_projects())["id"]
    if done:
        values["status"] = "done"
    if note is not None:
        values["note"] = _stamp(existing.get("note"), note)
    if values.get("waiting_on") and "status" not in values:
        values["status"] = "waiting"
    values["id"] = identifier
    return save_task(values, f"api:{source}" if source else "api")


# --- /api/v1 token ----------------------------------------------------------


def _token_path() -> Path:
    configured = os.getenv("COMMAND_CENTRE_WORK_TOKEN_FILE", "").strip()
    if configured:
        path = Path(configured)
    else:
        path = _db_path().parent / "admin" / "work-api-token"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def api_token(create: bool = True) -> str:
    configured = os.getenv("COMMAND_CENTRE_WORK_API_TOKEN", "").strip()
    if configured:
        return configured
    path = _token_path()
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    if not create:
        return ""
    value = secrets.token_urlsafe(32)
    path.write_text(value + "\n", encoding="utf-8")
    return value


def api_token_matches(value: str) -> bool:
    expected = api_token(create=False)
    if not expected or not value:
        return False
    return hmac.compare_digest(value.encode(), expected.encode())


def rotate_api_token() -> dict[str, Any]:
    if os.getenv("COMMAND_CENTRE_WORK_API_TOKEN", "").strip():
        raise ValueError("The token is set by COMMAND_CENTRE_WORK_API_TOKEN; change that to rotate it")
    path = _token_path()
    value = secrets.token_urlsafe(32)
    path.write_text(value + "\n", encoding="utf-8")
    return {"token": value, "file": str(path)}


def token_fingerprint() -> str:
    token = api_token(create=False)
    return hashlib.sha256(token.encode()).hexdigest()[:12] if token else ""


def token_file() -> str:
    return str(_token_path())



