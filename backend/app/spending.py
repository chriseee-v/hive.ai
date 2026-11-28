"""Bank spending: CSV import plus manual entries.

The reference board parses bank SMS on the Mac; on Windows the practical input
is a CSV export.  Rows are normalised to date / merchant / amount / category and
de-duplicated on import, so re-importing the same statement is harmless.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from . import store
from .store import new_id, now_iso

DATE_KEYS = ("date", "transaction date", "posted", "posting date", "time", "value date")
AMOUNT_KEYS = ("amount", "value", "debit", "paid out", "money out", "amount (gbp)", "gbp")
MERCHANT_KEYS = ("merchant", "description", "narrative", "details", "payee", "reference", "name")
CATEGORY_KEYS = ("category", "type", "tag")

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%m/%d/%Y", "%m/%d/%y", "%d %b %Y", "%d %B %Y", "%Y%m%d")


def _text(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key, value in row.items():
        if key is None:
            continue
        if str(key).strip().lower() in keys and value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _parse_date(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if "T" in value:
        value = value.split("T", 1)[0]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value[:20], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_amount(value: str) -> float | None:
    cleaned = re.sub(r"[^0-9.,\-]", "", value or "")
    if not cleaned or cleaned in {"-", ".", ","}:
        return None
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        return round(abs(float(cleaned)), 2)
    except ValueError:
        return None


def _categorise(merchant: str, given: str) -> str:
    if given:
        return given.strip()[:32]
    name = merchant.lower()
    rules = (
        ("groceries", ("tesco", "sainsbury", "aldi", "lidl", "asda", "waitrose", "morrison", "co-op")),
        ("eating out", ("pret", "costa", "starbucks", "mcdonald", "deliveroo", "uber eats", "just eat", "restaurant", "cafe")),
        ("transport", ("tfl", "trainline", "uber", "lyft", "national rail", "petrol", "shell", "bp ")),
        ("software", ("github", "openai", "anthropic", "google", "microsoft", "adobe", "notion", "vercel", "railway", "digitalocean")),
        ("utilities", ("octopus", "british gas", "thames water", "vodafone", "ee ", "o2", "three", "sky", "bt ")),
        ("housing", ("rent", "mortgage", "council tax")),
    )
    for category, needles in rules:
        if any(needle in name for needle in needles):
            return category
    return "uncategorised"


def parse_csv(text: str) -> dict[str, Any]:
    text = text.lstrip("\ufeff")
    if not text.strip():
        raise ValueError("The CSV is empty")
    try:
        dialect = csv.Sniffer().sniff(text.splitlines()[0] + "\n" + (text.splitlines()[1] if len(text.splitlines()) > 1 else ""))
        rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    except csv.Error:
        rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise ValueError("No rows were found in the CSV")
    entries: list[dict[str, Any]] = []
    skipped = 0
    for row in rows:
        day = _parse_date(_text(row, DATE_KEYS))
        amount = _parse_amount(_text(row, AMOUNT_KEYS))
        merchant = _text(row, MERCHANT_KEYS)[:120]
        if not day or amount is None:
            skipped += 1
            continue
        entries.append({
            "id": new_id(),
            "date": day,
            "amount": amount,
            "merchant": merchant or "Unknown merchant",
            "category": _categorise(merchant, _text(row, CATEGORY_KEYS)),
            "source": "csv",
            "note": "",
            "created_at": now_iso(),
        })
    return {"entries": entries, "skipped": skipped}


def _key(entry: dict[str, Any]) -> tuple[str, float, str]:
    return (str(entry.get("date")), round(float(entry.get("amount") or 0), 2), str(entry.get("merchant") or "").strip().lower())


def view(days: int = 62) -> dict[str, Any]:
    entries = store.read_json("spending.json", [])
    cutoff = (date.today() - timedelta(days=max(1, min(days, 366)))).isoformat()
    recent = [entry for entry in entries if str(entry.get("date", "")) >= cutoff]
    recent.sort(key=lambda entry: (entry.get("date", ""), entry.get("created_at", "")), reverse=True)
    month = date.today().isoformat()[:7]
    month_entries = [entry for entry in recent if str(entry.get("date", "")).startswith(month)]
    by_category: dict[str, float] = defaultdict(float)
    by_day: dict[str, float] = defaultdict(float)
    for entry in month_entries:
        by_category[str(entry.get("category") or "uncategorised")] += float(entry.get("amount") or 0)
        by_day[str(entry.get("date"))] += float(entry.get("amount") or 0)
    return {
        "entries": recent,
        "count": len(recent),
        "month": month,
        "month_total": round(sum(by_category.values()), 2),
        "by_category": [{"category": key, "amount": round(value, 2)} for key, value in sorted(by_category.items(), key=lambda item: item[1], reverse=True)],
        "by_day": [{"date": key, "amount": round(value, 2)} for key, value in sorted(by_day.items())],
        "categories": sorted({str(entry.get("category") or "uncategorised") for entry in entries}),
    }


def import_csv(text: str) -> dict[str, Any]:
    parsed = parse_csv(text)
    existing = store.read_json("spending.json", [])
    seen = {_key(entry) for entry in existing}
    added = []
    for entry in parsed["entries"]:
        if _key(entry) in seen:
            continue
        seen.add(_key(entry))
        added.append(entry)
    if added:
        store.write_json("spending.json", existing + added)
    return {"added": len(added), "duplicates": len(parsed["entries"]) - len(added), "skipped": parsed["skipped"], "entries": added}


def apply(body: dict[str, Any]) -> dict[str, Any]:
    op = str(body.get("op") or "").strip()
    entries = store.read_json("spending.json", [])

    if op == "entry.save":
        incoming = body.get("entry") or {}
        identifier = str(incoming.get("id") or "")
        existing = next((entry for entry in entries if entry.get("id") == identifier), None)
        day = _parse_date(str(incoming.get("date") or "")) or date.today().isoformat()
        amount = _parse_amount(str(incoming.get("amount") or ""))
        if amount is None:
            raise ValueError("amount must be a number")
        clean = {
            **(existing or {}),
            "id": existing.get("id") if existing else new_id(),
            "date": day,
            "amount": amount,
            "merchant": str(incoming.get("merchant") or (existing or {}).get("merchant") or "Unknown merchant").strip()[:120],
            "category": str(incoming.get("category") or (existing or {}).get("category") or "uncategorised").strip()[:32],
            "note": str(incoming.get("note") or (existing or {}).get("note") or "").strip()[:300],
            "source": (existing or {}).get("source", "manual"),
            "created_at": (existing or {}).get("created_at") or now_iso(),
        }
        if existing:
            entries[entries.index(existing)] = clean
        else:
            entries.append(clean)
        store.write_json("spending.json", entries)
        return {"entry": clean}

    if op == "entry.delete":
        identifier = str(body.get("id") or "")
        store.write_json("spending.json", [entry for entry in entries if entry.get("id") != identifier])
        return {"deleted": identifier}

    if op == "entry.category":
        identifier = str(body.get("id") or "")
        category = str(body.get("category") or "uncategorised").strip()[:32]
        for index, entry in enumerate(entries):
            if entry.get("id") == identifier:
                entries[index] = {**entry, "category": category}
                store.write_json("spending.json", entries)
                return {"entry": entries[index]}
        raise ValueError("Entry was not found")

    raise ValueError("Unknown spending action")
