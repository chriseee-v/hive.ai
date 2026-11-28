"""Project timers with pause, resume, switch and edit.

Mirrors the reference board's `hours.py`: one running timer at a time, time kept
as segments so pausing is exact, and a per-project / per-day summary for the
Hours page.  Entries are independent of the Work project table on purpose - a
project name is enough to track time.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from . import store
from .store import new_id, now, now_iso

OPEN = {"running", "paused"}


def _load() -> list[dict[str, Any]]:
    return store.read_json("hours.json", [])


def _save(entries: list[dict[str, Any]]) -> None:
    store.write_json("hours.json", entries[-2000:])


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _active(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((entry for entry in reversed(entries) if entry.get("status") in OPEN), None)


def _seconds(entry: dict[str, Any], at: datetime | None = None) -> float:
    at = at or now()
    total = 0.0
    for segment in entry.get("segments") or []:
        start = _parse(segment.get("start"))
        end = _parse(segment.get("end")) or at
        if start:
            total += max(0.0, (end - start).total_seconds())
    return total


def _close(entry: dict[str, Any]) -> None:
    at = now_iso()
    segments = list(entry.get("segments") or [])
    for index in range(len(segments) - 1, -1, -1):
        if not segments[index].get("end"):
            segments[index] = {**segments[index], "end": at}
            break
    entry["segments"] = segments


def _summary(entry: dict[str, Any], at: datetime | None = None) -> dict[str, Any]:
    seconds = _seconds(entry, at)
    return {**entry, "minutes": round(seconds / 60.0, 1), "elapsed_seconds": int(seconds)}


def _start(entries: list[dict[str, Any]], project: str, note: str = "") -> dict[str, Any]:
    project = project.strip()
    if not project:
        raise ValueError("A project name is required")
    entry = {
        "id": new_id(),
        "project": project[:80],
        "note": note.strip()[:300],
        "status": "running",
        "segments": [{"start": now_iso(), "end": None}],
        "created_at": now_iso(),
    }
    entries.append(entry)
    return entry


def start(project: str, note: str = "") -> dict[str, Any]:
    entries = _load()
    if _active(entries):
        raise ValueError("A timer is already running - pause, stop or switch it first")
    entry = _start(entries, project, note)
    _save(entries)
    return _summary(entry)


def pause(identifier: str | None = None) -> dict[str, Any]:
    entries = _load()
    entry = next((item for item in entries if item.get("id") == identifier), None) or _active(entries)
    if not entry:
        raise ValueError("No timer is running")
    if entry.get("status") != "running":
        raise ValueError("This timer is already paused")
    _close(entry)
    entry["status"] = "paused"
    _save(entries)
    return _summary(entry)


def resume(identifier: str | None = None) -> dict[str, Any]:
    entries = _load()
    entry = next((item for item in entries if item.get("id") == identifier), None) or _active(entries)
    if not entry:
        raise ValueError("No timer is paused")
    if entry.get("status") == "running":
        return _summary(entry)
    entry.setdefault("segments", []).append({"start": now_iso(), "end": None})
    entry["status"] = "running"
    _save(entries)
    return _summary(entry)


def stop(identifier: str | None = None) -> dict[str, Any]:
    entries = _load()
    entry = next((item for item in entries if item.get("id") == identifier), None) or _active(entries)
    if not entry:
        raise ValueError("No timer is running")
    if entry.get("status") == "running":
        _close(entry)
    entry["status"] = "done"
    entry["ended_at"] = now_iso()
    _save(entries)
    return _summary(entry)


def switch(project: str, note: str = "") -> dict[str, Any]:
    entries = _load()
    active = _active(entries)
    if active and active.get("status") == "running":
        _close(active)
        active["status"] = "done"
        active["ended_at"] = now_iso()
    entry = _start(entries, project, note)
    _save(entries)
    return {"entry": _summary(entry), "stopped": active.get("id") if active else None}


def edit(identifier: str, body: dict[str, Any]) -> dict[str, Any]:
    entries = _load()
    entry = next((item for item in entries if item.get("id") == identifier), None)
    if not entry:
        raise ValueError("Time entry was not found")
    if "project" in body:
        project = str(body.get("project") or "").strip()
        if not project:
            raise ValueError("A project name is required")
        entry["project"] = project[:80]
    if "note" in body:
        entry["note"] = str(body.get("note") or "").strip()[:300]
    if "minutes" in body and body.get("minutes") is not None:
        try:
            minutes = max(0.0, float(body["minutes"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("minutes must be a number") from exc
        if entry.get("status") in OPEN:
            raise ValueError("Stop the timer before editing its minutes")
        started = _parse(entry.get("segments", [{}])[0].get("start")) if entry.get("segments") else None
        started = started or now()
        ended = started + timedelta(minutes=minutes)
        entry["segments"] = [{"start": started.isoformat(), "end": ended.isoformat()}]
        entry["ended_at"] = ended.isoformat()
    _save(entries)
    return _summary(entry)


def delete(identifier: str) -> dict[str, Any]:
    entries = _load()
    _save([entry for entry in entries if entry.get("id") != identifier])
    return {"deleted": identifier}


def view(days: int = 14) -> dict[str, Any]:
    entries = _load()
    now_value = now()
    today = now_value.date()
    cutoff = (today - timedelta(days=max(1, min(days, 90)))).isoformat()
    recent = [entry for entry in entries if str(entry.get("created_at", ""))[:10] >= cutoff]
    active = _active(entries)

    by_day: dict[str, float] = defaultdict(float)
    by_project: dict[str, float] = defaultdict(float)
    for entry in recent:
        seconds = _seconds(entry, now_value)
        day = str(entry.get("created_at", ""))[:10]
        by_day[day] += seconds
        by_project[str(entry.get("project") or "unknown")] += seconds
    today_seconds = sum(_seconds(entry, now_value) for entry in entries if str(entry.get("created_at", ""))[:10] == today.isoformat())
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    week_seconds = sum(_seconds(entry, now_value) for entry in entries if str(entry.get("created_at", ""))[:10] >= week_start)

    return {
        "active": _summary(active, now_value) if active else None,
        "entries": [_summary(entry, now_value) for entry in sorted(recent, key=lambda item: item.get("created_at", ""), reverse=True)[:100]],
        "projects": sorted({str(entry.get("project")) for entry in entries if entry.get("project")}),
        "today_minutes": round(today_seconds / 60.0, 1),
        "week_minutes": round(week_seconds / 60.0, 1),
        "by_day": [{"date": day, "minutes": round(seconds / 60.0, 1)} for day, seconds in sorted(by_day.items())],
        "by_project": [{"project": name, "minutes": round(seconds / 60.0, 1)} for name, seconds in sorted(by_project.items(), key=lambda item: item[1], reverse=True)],
        "server_time": now_value.isoformat(),
    }


def apply(body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action") or "").strip()
    identifier = str(body.get("id") or "") or None
    if action == "start":
        return {"entry": start(str(body.get("project") or ""), str(body.get("note") or ""))}
    if action == "pause":
        return {"entry": pause(identifier)}
    if action == "resume":
        return {"entry": resume(identifier)}
    if action == "stop":
        return {"entry": stop(identifier)}
    if action == "switch":
        return switch(str(body.get("project") or ""), str(body.get("note") or ""))
    if action == "edit" and identifier:
        return {"entry": edit(identifier, body)}
    if action == "delete" and identifier:
        return delete(identifier)
    raise ValueError("Unknown hours action")
