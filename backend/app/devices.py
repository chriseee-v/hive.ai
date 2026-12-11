"""Devices, alarms and the notification centre.

The reference board rings every paired device when an alarm fires.  On a
Windows host the alarm is a wall-clock schedule; devices announce themselves by
heartbeat, and ringing is delivered to whatever client is open.  Nothing here
holds a push credential - a device token is an opaque id only.
"""
from __future__ import annotations

import contextvars
from datetime import datetime, timedelta
from typing import Any

from . import store
from .store import new_id, now_iso

_tenant_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("devices_tenant", default="")

def set_tenant(tenant_id: str = "") -> contextvars.Token:
    return _tenant_ctx.set((tenant_id or "").strip().lower())

def reset_tenant(token: contextvars.Token) -> None:
    _tenant_ctx.reset(token)

def _tfile(name: str) -> str:
    tid = "".join(ch for ch in (_tenant_ctx.get() or "").lower() if ch.isalnum() or ch in "@._-")
    return f"{name.rsplit('.',1)[0]}.{tid}.json" if tid else name

MAX_RINGS = 100


def _load_alarms() -> list[dict[str, Any]]:
    return store.read_json(_tfile("alarms.json"), [])


def _load_devices() -> list[dict[str, Any]]:
    return store.read_json(_tfile("devices.json"), [])


def _notifications() -> list[dict[str, Any]]:
    return store.read_json(_tfile("notifications.json"), [])


def _parse_time(value: Any) -> tuple[int, int]:
    text = str(value or "").strip()
    try:
        hour, minute = text.split(":", 1)
        hour_i, minute_i = int(hour), int(minute)
    except (ValueError, AttributeError) as exc:
        raise ValueError("time must be HH:MM") from exc
    if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
        raise ValueError("time must be a valid 24-hour clock value")
    return hour_i, minute_i


def _clean_days(value: Any) -> list[int]:
    if value in (None, "", []):
        return list(range(7))
    if not isinstance(value, (list, tuple)):
        raise ValueError("days must be a list of weekday numbers")
    days = sorted({int(day) for day in value if str(day).strip() != ""})
    if any(day < 0 or day > 6 for day in days):
        raise ValueError("days must be between 0 (Monday) and 6 (Sunday)")
    return days or list(range(7))


def _local(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _next_ring(alarm: dict[str, Any], at: datetime) -> datetime | None:
    if not alarm.get("enabled", True):
        return None
    snoozed = _local(alarm.get("snooze_until"))
    if snoozed and snoozed > at:
        return snoozed
    hour, minute = _parse_time(alarm.get("time"))
    days = set(alarm.get("days") or range(7))
    for offset in range(0, 8):
        candidate = (at + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= at or candidate.weekday() not in days:
            continue
        return candidate
    return None


def _last_ring(alarm: dict[str, Any]) -> datetime | None:
    return _local(alarm.get("last_ring"))


def _fire_due(alarms: list[dict[str, Any]], at: datetime) -> None:
    """Record the ring for any alarm that came due since it last rang.

    The client polls this view; firing here keeps the alarm useful without a
    second scheduler process.
    """
    changed = False
    for index, alarm in enumerate(alarms):
        if not alarm.get("enabled", True):
            continue
        created = _local(alarm.get("created_at"))
        candidate: datetime | None = None
        snoozed = _local(alarm.get("snooze_until"))
        if snoozed:
            if snoozed <= at:
                candidate = snoozed
        else:
            try:
                hour, minute = _parse_time(alarm.get("time"))
            except ValueError:
                continue
            today_at = at.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if today_at <= at and today_at.weekday() in set(alarm.get("days") or range(7)):
                candidate = today_at
        last = _last_ring(alarm)
        if candidate is None or (last is not None and last >= candidate) or (created is not None and candidate < created):
            continue
        rings = store.read_json(_tfile("rings.json"), [])
        rings.insert(0, {"id": new_id(), "alarm_id": alarm.get("id"), "label": alarm.get("label"), "at": now_iso(), "ack": False})
        store.write_json(_tfile("rings.json"), rings[:MAX_RINGS])
        notifications = _notifications()
        notifications.insert(0, {
            "id": new_id(),
            "title": alarm.get("label") or "Alarm",
            "body": "Alarm ringing" + (f" - {alarm.get('note')}" if alarm.get("note") else ""),
            "level": "alarm",
            "alarm_id": alarm.get("id"),
            "read": False,
            "at": now_iso(),
        })
        store.write_json(_tfile("notifications.json"), notifications[:200])
        alarms[index] = {**alarm, "last_ring": candidate.isoformat(), "snooze_until": None}
        changed = True
    if changed:
        store.write_json(_tfile("alarms.json"), alarms)


def view() -> dict[str, Any]:
    at = datetime.now()
    alarms = _load_alarms()
    _fire_due(alarms, at)
    alarms = _load_alarms()
    devices = _load_devices()
    notifications = _notifications()
    rows = []
    for alarm in alarms:
        nxt = _next_ring(alarm, at)
        rows.append({
            **alarm,
            "next_ring": nxt.isoformat() if nxt else None,
            "seconds_until": int((nxt - at).total_seconds()) if nxt else None,
        })
    rows.sort(key=lambda row: (not row.get("enabled", True), row.get("seconds_until") or 10**9))
    device_rows = []
    for device in devices:
        seen = _local(device.get("last_seen"))
        if seen is None:
            age = None
        else:
            age = (at - seen).total_seconds()
        device_rows.append({**device, "online": age is not None and age < 120, "age_seconds": int(age) if age is not None else None})
    device_rows.sort(key=lambda row: row.get("last_seen") or "", reverse=True)
    return {
        "alarms": rows,
        "devices": device_rows,
        "notifications": notifications[:50],
        "unread": sum(1 for item in notifications if not item.get("read")),
        "rings": store.read_json(_tfile("rings.json"), [])[:20],
        "server_time": at.isoformat(),
    }


def apply(body: dict[str, Any]) -> dict[str, Any]:
    op = str(body.get("op") or "").strip()
    alarms = _load_alarms()

    if op == "alarm.save":
        incoming = body.get("alarm") or {}
        existing = next((item for item in alarms if item.get("id") == incoming.get("id")), None)
        label = str(incoming.get("label", (existing or {}).get("label", ""))).strip()
        if not label:
            raise ValueError("An alarm needs a label")
        _parse_time(incoming.get("time", (existing or {}).get("time")))
        clean = {
            **(existing or {}),
            "id": (existing or {}).get("id") or new_id(),
            "label": label[:80],
            "time": str(incoming.get("time", (existing or {}).get("time"))).strip(),
            "days": _clean_days(incoming.get("days", (existing or {}).get("days"))),
            "enabled": bool(incoming.get("enabled", (existing or {}).get("enabled", True))),
            "sound": str(incoming.get("sound", (existing or {}).get("sound", "default")))[:32],
            "devices": list(incoming.get("devices", (existing or {}).get("devices", [])) or []),
            "note": str(incoming.get("note", (existing or {}).get("note", "")) or "").strip()[:200],
            "snooze_until": None if "snooze_until" in incoming else (existing or {}).get("snooze_until"),
            "created_at": (existing or {}).get("created_at") or now_iso(),
        }
        if existing:
            alarms[alarms.index(existing)] = clean
        else:
            alarms.append(clean)
        store.write_json(_tfile("alarms.json"), alarms)
        return {"alarm": clean}

    if op == "alarm.delete":
        identifier = str(body.get("id") or "")
        store.write_json(_tfile("alarms.json"), [item for item in alarms if item.get("id") != identifier])
        return {"deleted": identifier}

    if op == "alarm.toggle":
        identifier = str(body.get("id") or "")
        for index, item in enumerate(alarms):
            if item.get("id") == identifier:
                alarms[index] = {**item, "enabled": bool(body.get("enabled", not item.get("enabled", True)))}
                store.write_json(_tfile("alarms.json"), alarms)
                return {"alarm": alarms[index]}
        raise ValueError("Alarm was not found")

    if op in {"alarm.snooze", "alarm.ring"}:
        identifier = str(body.get("id") or "")
        for index, item in enumerate(alarms):
            if item.get("id") != identifier:
                continue
            rings = store.read_json(_tfile("rings.json"), [])
            rings.insert(0, {"id": new_id(), "alarm_id": identifier, "label": item.get("label"), "at": now_iso(), "ack": op == "alarm.snooze"})
            store.write_json(_tfile("rings.json"), rings[:MAX_RINGS])
            if op == "alarm.snooze":
                minutes = max(1, min(int(body.get("minutes") or 9), 240))
                snoozed = {**item, "snooze_until": (datetime.now() + timedelta(minutes=minutes)).isoformat()}
                alarms[index] = snoozed
                store.write_json(_tfile("alarms.json"), alarms)
                return {"alarm": snoozed, "ring": rings[0]}
            return {"alarm": item, "ring": rings[0]}
        raise ValueError("Alarm was not found")

    if op == "device.beat":
        devices = _load_devices()
        identifier = str(body.get("id") or "").strip()
        name = str(body.get("name") or "").strip()[:60] or "Unnamed device"
        existing = next((item for item in devices if item.get("id") == identifier), None)
        if not identifier:
            identifier = new_id()
        record = {
            **(existing or {}),
            "id": identifier,
            "name": name,
            "kind": str(body.get("kind") or (existing or {}).get("kind") or "browser")[:24],
            "last_seen": now_iso(),
            "created_at": (existing or {}).get("created_at") or now_iso(),
        }
        if existing:
            devices[devices.index(existing)] = record
        else:
            devices.append(record)
        store.write_json(_tfile("devices.json"), devices)
        return {"device": record}

    if op == "device.delete":
        identifier = str(body.get("id") or "")
        store.write_json(_tfile("devices.json"), [item for item in _load_devices() if item.get("id") != identifier])
        return {"deleted": identifier}

    if op == "notification.add":
        notifications = _notifications()
        item = {
            "id": new_id(),
            "title": str(body.get("title") or "Notification")[:120],
            "body": str(body.get("body") or "")[:400],
            "level": str(body.get("level") or "info")[:16],
            "alarm_id": str(body.get("alarm_id") or ""),
            "read": False,
            "at": now_iso(),
        }
        store.write_json(_tfile("notifications.json"), [item] + notifications[:199])
        return {"notification": item}

    if op in {"notification.read", "notification.read_all"}:
        notifications = _notifications()
        identifier = str(body.get("id") or "")
        if op == "notification.read_all":
            notifications = [{**item, "read": True} for item in notifications]
        else:
            notifications = [{**item, "read": True} if item.get("id") == identifier else item for item in notifications]
        store.write_json(_tfile("notifications.json"), notifications)
        return {"ok": True}

    raise ValueError("Unknown devices action")
