"""Local blueprint store, linter and starter templates.

Blueprints are deliberately data-driven JSON files.  An empty directory is a
valid empty state; no sample graph is generated for the dashboard.

Two shapes are accepted:

* the original single-level graph (``name``, ``nodes``, ``edges``);
* Blueprint v2 (``format: 2``, ``title``, zones/boxes/parts under ``nodes``,
  numbered ``flows`` and the ``views`` the canvas can show).

The v2 templates under ``blueprint_templates/`` are the reference board's
``tools/blueprint-templates`` files, served read-only so a chat or the MCP tool
can start from a valid document instead of writing JSON from nothing.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

STATUSES = ("planned", "building", "tested", "live")
KINDS = ("zone", "box", "part")
TEMPLATE_NAMES = ("architecture", "flow", "rollout")


def _dir() -> Path:
    configured = os.getenv("COMMAND_CENTRE_BLUEPRINT_DIR", "").strip()
    folder = Path(configured) if configured else Path(__file__).resolve().parents[2] / ".run" / "blueprints"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _template_dir() -> Path:
    return Path(__file__).resolve().with_name("blueprint_templates")


def _read_template(name: str) -> dict[str, Any]:
    if name not in TEMPLATE_NAMES:
        raise ValueError("template: architecture, flow or rollout")
    path = _template_dir() / f"{name}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Template {name} is unavailable") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Template {name} is not a JSON object")
    return data


def templates() -> list[dict[str, Any]]:
    """The starter templates, with just enough detail for a picker."""
    out: list[dict[str, Any]] = []
    for name in TEMPLATE_NAMES:
        try:
            data = _read_template(name)
        except ValueError:
            continue
        nodes = data.get("nodes") if isinstance(data.get("nodes"), list) else []
        views = data.get("views") if isinstance(data.get("views"), list) else []
        out.append({
            "name": name,
            "title": str(data.get("title") or name),
            "summary": str(data.get("summary") or ""),
            "node_count": len(nodes),
            "views": [str(view.get("type")) for view in views if isinstance(view, dict) and view.get("type")],
        })
    return out


def template(name: str) -> dict[str, Any]:
    return _read_template(name)


def _lint_v1(value: dict[str, Any], nodes: list[Any], edges: list[Any]) -> list[str]:
    problems: list[str] = []
    if not isinstance(value.get("name"), str) or not value["name"].strip():
        problems.append("name must be a non-empty string")
    ids: set[str] = set()
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            problems.append(f"nodes[{index}] must be an object")
            continue
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            problems.append(f"nodes[{index}].id must be a non-empty string")
        elif node_id in ids:
            problems.append(f"duplicate node id: {node_id}")
        else:
            ids.add(node_id)
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            problems.append(f"edges[{index}] must be an object")
            continue
        for field in ("source", "target"):
            if edge.get(field) not in ids:
                problems.append(f"edges[{index}].{field} references an unknown node")
    return problems


def _lint_v2(value: dict[str, Any], nodes: list[Any], flows: list[Any]) -> list[str]:
    problems: list[str] = []
    title = value.get("title") or value.get("name")
    if not isinstance(title, str) or not title.strip():
        problems.append("title must be a non-empty string")
    if not nodes:
        problems.append("nodes must not be empty")
    ids: dict[str, dict[str, Any]] = {}
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            problems.append(f"nodes[{index}] must be an object")
            continue
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            problems.append(f"nodes[{index}].id must be a non-empty string")
            continue
        if node_id in ids:
            problems.append(f"duplicate node id: {node_id}")
            continue
        ids[node_id] = node
        kind = node.get("kind")
        if kind is not None and kind not in KINDS:
            problems.append(f"nodes[{index}].kind must be one of {', '.join(KINDS)}")
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            continue
        parent = node.get("parent")
        if parent is not None and parent not in ids:
            problems.append(f"nodes[{index}].parent references an unknown node: {parent}")
    for index, flow in enumerate(flows):
        if not isinstance(flow, dict):
            problems.append(f"flows[{index}] must be an object")
            continue
        for field in ("from", "to"):
            if flow.get(field) not in ids:
                problems.append(f"flows[{index}].{field} references an unknown node")
    phases = value.get("phases")
    if phases is not None:
        if not isinstance(phases, list):
            problems.append("phases must be an array")
        else:
            for index, phase in enumerate(phases):
                if not isinstance(phase, dict) or not isinstance(phase.get("n"), (int, float)):
                    problems.append(f"phases[{index}] must be an object with a numeric n")
    views = value.get("views")
    if views is not None and not isinstance(views, list):
        problems.append("views must be an array")
    return problems


def lint(value: Any) -> list[str]:
    problems: list[str] = []
    if not isinstance(value, dict):
        return ["Blueprint must be a JSON object"]
    nodes = value.get("nodes")
    if not isinstance(nodes, list):
        problems.append("nodes must be an array")
        nodes = []
    if value.get("format") == 2 or any(
        isinstance(node, dict) and node.get("kind") in KINDS for node in nodes
    ):
        flows = value.get("flows", value.get("edges", []))
        if not isinstance(flows, list):
            problems.append("flows must be an array")
            flows = []
        return problems + _lint_v2(value, nodes, flows)
    edges = value.get("edges", [])
    if not isinstance(edges, list):
        problems.append("edges must be an array")
        edges = []
    return problems + _lint_v1(value, nodes, edges)


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")[:80] or str(uuid.uuid4())


def _name_of(data: Any, fallback: str) -> str:
    if isinstance(data, dict):
        for key in ("title", "name", "key"):
            if isinstance(data.get(key), str) and data[key].strip():
                return data[key]
    return fallback


def list_blueprints() -> list[dict[str, Any]]:
    items = []
    for path in sorted(_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            nodes = data.get("nodes") if isinstance(data, dict) and isinstance(data.get("nodes"), list) else []
            items.append({
                "id": path.stem,
                "name": _name_of(data, path.stem),
                "key": str(data.get("key") or path.stem) if isinstance(data, dict) else path.stem,
                "format": data.get("format", 1) if isinstance(data, dict) else 1,
                "node_count": len(nodes),
                "updated_at": path.stat().st_mtime,
                "valid": not lint(data),
            })
        except (OSError, json.JSONDecodeError):
            items.append({"id": path.stem, "name": path.stem, "key": path.stem, "format": 1, "node_count": 0, "updated_at": path.stat().st_mtime, "valid": False})
    return items


def get_blueprint(identifier: str) -> dict[str, Any]:
    path = _dir() / f"{_safe_id(identifier)}.json"
    if not path.is_file():
        raise ValueError("Blueprint was not found")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Blueprint contains invalid JSON") from exc
    return {"id": path.stem, "blueprint": data, "problems": lint(data)}


def save_blueprint(value: Any) -> dict[str, Any]:
    problems = lint(value)
    if problems:
        raise ValueError("; ".join(problems))
    assert isinstance(value, dict)
    identifier = _safe_id(str(value.get("key") or value.get("id") or value.get("name") or value.get("title") or uuid.uuid4()))
    path = _dir() / f"{identifier}.json"
    clean = dict(value)
    clean["id"] = identifier
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"id": identifier, "blueprint": clean, "problems": []}


def set_status(identifier: str, node_id: str, status: str) -> dict[str, Any]:
    """Light one node's status dot (planned | building | tested | live)."""
    if status not in STATUSES:
        raise ValueError("status: one of " + ", ".join(STATUSES))
    path = _dir() / f"{_safe_id(identifier)}.json"
    if not path.is_file():
        raise ValueError("Blueprint was not found")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Blueprint contains invalid JSON") from exc
    nodes = data.get("nodes") if isinstance(data, dict) and isinstance(data.get("nodes"), list) else []
    for node in nodes:
        if isinstance(node, dict) and node.get("id") == node_id:
            node["status"] = status
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return {"id": path.stem, "node": node_id, "status": status}
    raise ValueError("That node is not in this blueprint")
