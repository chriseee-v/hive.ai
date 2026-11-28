"""Recurring bills and the cards they sit on.

Ported from the reference board's `payments.py`: a bill has a label, an amount,
a cadence and a next due date; marking it paid advances the due date and keeps a
short history.  Card numbers are never accepted - only a label and last four
digits, matching the reference's `has_pan` guard.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from . import store
from .store import new_id, now_iso

CADENCES = {"weekly": 7, "monthly": 30, "quarterly": 91, "yearly": 365, "once": 0}
PAN = re.compile(r"\d{12,19}")


def _has_pan(*values: Any) -> bool:
    return any(isinstance(value, str) and PAN.search(re.sub(r"[\s-]", "", value)) for value in values)


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _advance(day: date, cadence: str, steps: int = 1) -> date:
    if cadence == "weekly":
        return day + timedelta(days=7 * steps)
    if cadence == "monthly":
        month = day.month - 1 + steps
        year = day.year + month // 12
        month = month % 12 + 1
        for candidate in range(day.day, 0, -1):
            try:
                return date(year, month, candidate)
            except ValueError:
                continue
        return day
    if cadence == "quarterly":
        return _advance(day, "monthly", 3 * steps)
    if cadence == "yearly":
        try:
            return day.replace(year=day.year + steps)
        except ValueError:  # 29 February
            return day.replace(year=day.year + steps, day=28)
    return day


def _clean_payment(body: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(existing or {})
    label = str(body.get("label", base.get("label", ""))).strip()
    if not label:
        raise ValueError("A bill needs a label")
    if _has_pan(label, body.get("notes", "")):
        raise ValueError("Card numbers are not stored - use the last four digits only")
    cadence = str(body.get("cadence", base.get("cadence", "monthly"))).lower()
    if cadence not in CADENCES:
        raise ValueError(f"cadence must be one of {', '.join(CADENCES)}")
    try:
        amount = round(float(body.get("amount", base.get("amount", 0)) or 0), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError("amount must be a number") from exc
    if amount < 0:
        raise ValueError("amount cannot be negative")
    due = _parse_date(body.get("due")) or _parse_date(base.get("due")) or date.today()
    currency = str(body.get("currency", base.get("currency", "GBP"))).strip().upper()[:3] or "GBP"
    return {
        **base,
        "id": base.get("id") or new_id(),
        "label": label,
        "amount": amount,
        "currency": currency,
        "cadence": cadence,
        "due": due.isoformat(),
        "card_id": str(body.get("card_id", base.get("card_id", "")) or ""),
        "url": str(body.get("url", base.get("url", "")) or "").strip(),
        "notes": str(body.get("notes", base.get("notes", "")) or "").strip()[:400],
        "active": bool(body.get("active", base.get("active", True))),
        "history": list(base.get("history", [])),
        "created_at": base.get("created_at") or now_iso(),
    }


def _clean_card(body: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(existing or {})
    label = str(body.get("label", base.get("label", ""))).strip()
    if not label:
        raise ValueError("A card needs a label")
    if _has_pan(label, body.get("last4", "")):
        raise ValueError("Only the last four digits of a card are stored")
    last4 = re.sub(r"\D", "", str(body.get("last4", base.get("last4", ""))))[-4:]
    return {
        **base,
        "id": base.get("id") or new_id(),
        "label": label,
        "last4": last4,
        "kind": str(body.get("kind", base.get("kind", "card")) or "card").strip()[:24],
        "created_at": base.get("created_at") or now_iso(),
    }


def _monthly(amount: float, cadence: str) -> float:
    if cadence == "weekly":
        return amount * 52 / 12
    if cadence == "monthly":
        return amount
    if cadence == "quarterly":
        return amount / 3
    if cadence == "yearly":
        return amount / 12
    return 0.0


def view() -> dict[str, Any]:
    payments = store.read_json("payments.json", [])
    cards = store.read_json("cards.json", [])
    today = date.today()
    rows: list[dict[str, Any]] = []
    for payment in payments:
        due = _parse_date(payment.get("due")) or today
        days = (due - today).days
        rows.append({
            **payment,
            "days_until": days,
            "status": "overdue" if days < 0 else "due" if days <= 3 else "scheduled",
            "card": next((card for card in cards if card.get("id") == payment.get("card_id")), None),
        })
    rows.sort(key=lambda row: (not row.get("active"), row.get("due", "")))
    active = [row for row in rows if row.get("active")]
    return {
        "payments": rows,
        "cards": cards,
        "due_soon": [row for row in active if row["days_until"] <= 7],
        "monthly_total": round(sum(_monthly(float(row.get("amount") or 0), str(row.get("cadence"))) for row in active), 2),
        "today": today.isoformat(),
    }


def apply(body: dict[str, Any]) -> dict[str, Any]:
    op = str(body.get("op") or "").strip()
    payments = store.read_json("payments.json", [])
    cards = store.read_json("cards.json", [])

    if op == "payment.save":
        incoming = body.get("payment") or {}
        existing = next((item for item in payments if item.get("id") == incoming.get("id")), None)
        clean = _clean_payment(incoming, existing)
        if existing:
            payments[payments.index(existing)] = clean
        else:
            payments.append(clean)
        store.write_json("payments.json", payments)
        return {"payment": clean}

    if op == "payment.delete":
        identifier = str(body.get("id") or "")
        store.write_json("payments.json", [item for item in payments if item.get("id") != identifier])
        return {"deleted": identifier}

    if op == "payment.paid":
        identifier = str(body.get("id") or "")
        for index, item in enumerate(payments):
            if item.get("id") != identifier:
                continue
            cadence = str(item.get("cadence") or "monthly")
            due = _parse_date(item.get("due")) or date.today()
            history = list(item.get("history") or [])
            history.append({"paid_at": now_iso(), "due": due.isoformat(), "amount": item.get("amount")})
            updated = {**item, "due": _advance(due, cadence).isoformat(), "history": history[-24:]}
            payments[index] = updated
            store.write_json("payments.json", payments)
            return {"payment": updated}
        raise ValueError("Bill was not found")

    if op == "payment.unpaid":
        identifier = str(body.get("id") or "")
        for index, item in enumerate(payments):
            if item.get("id") != identifier:
                continue
            history = list(item.get("history") or [])
            last = history.pop() if history else None
            due = _parse_date(last.get("due")) if last else None
            updated = {**item, "due": (due or _parse_date(item.get("due")) or date.today()).isoformat(), "history": history}
            payments[index] = updated
            store.write_json("payments.json", payments)
            return {"payment": updated}
        raise ValueError("Bill was not found")

    if op == "card.save":
        incoming = body.get("card") or {}
        existing = next((item for item in cards if item.get("id") == incoming.get("id")), None)
        clean = _clean_card(incoming, existing)
        if existing:
            cards[cards.index(existing)] = clean
        else:
            cards.append(clean)
        store.write_json("cards.json", cards)
        return {"card": clean}

    if op == "card.delete":
        identifier = str(body.get("id") or "")
        store.write_json("cards.json", [item for item in cards if item.get("id") != identifier])
        return {"deleted": identifier}

    raise ValueError("Unknown payments action")
