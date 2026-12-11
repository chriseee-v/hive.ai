"""Hivedeck voice brain: persistent memory + context for the voice agent.

Javis-inspired (lightweight port): facts/preferences, learned lessons from
outcomes, recent episodes, and a context builder that the LLM uses to decide
actions. Local JSON only (no DB/vector service required).
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("COMMAND_CENTRE_ADMIN_DIR", Path(__file__).resolve().parents[2] / ".run" / "hivedeck-admin"))
BRAIN_FILE = ROOT / "voice-brain.json"
MAX_EPISODES = 120
MAX_FACTS = 250
MAX_LESSONS = 120


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _default() -> dict[str, Any]:
    return {
        "version": 2,
        "updated_at": _now(),
        "profile": {
            "name": "Hivedeck Voice",
            "style": "direct, concise, action-first",
        },
        "facts": [],        # {id, text, tags, ts, source}
        "prefs": {},        # key -> value
        "lessons": [],      # {id, text, ts, source}
        "episodes": [],     # {id, ts, role/user/text/intent/tool/ok}
    }


def _load() -> dict[str, Any]:
    try:
        data = json.loads(BRAIN_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            base = _default()
            base.update({k: v for k, v in data.items() if k in base})
            base["version"] = 2
            return base
    except Exception:
        pass
    return _default()


def _save(data: dict[str, Any]) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _now()
    tmp = BRAIN_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(BRAIN_FILE)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _tokens(text: str) -> set[str]:
    stop = {"the","and","for","with","what","that","this","you","your","about","please","have","from","into","just","like","make","can"}
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2 and t not in stop}


def remember_fact(text: str, source: str = "voice", tags: list[str] | None = None) -> dict[str, Any]:
    data = _load()
    text = _norm(text)
    if not text:
        return {"ok": False, "error": "empty"}
    # dedupe by normalized text
    for f in data["facts"]:
        if _norm(f.get("text", "")).lower() == text.lower():
            f["ts"] = _now()
            f["source"] = source
            _save(data)
            return {"ok": True, "fact": f, "deduped": True}
    fact = {"id": uuid.uuid4().hex[:10], "text": text, "tags": tags or [], "ts": _now(), "source": source}
    data["facts"].append(fact)
    data["facts"] = data["facts"][-MAX_FACTS:]
    _save(data)
    try:
        from . import second_brain
        second_brain.remember(text, kind="voice_fact", source=source, tags=list(tags or ["voice"]), tenant_id="local")
    except Exception:
        pass
    return {"ok": True, "fact": fact}


def forget_fact(query: str) -> dict[str, Any]:
    data = _load()
    q = _tokens(query)
    before = len(data["facts"])
    kept = []
    removed = []
    for f in data["facts"]:
        text = f.get("text", "")
        hay = _tokens(text)
        score = len(q & hay)
        if score >= max(1, min(2, len(q))) and q:
            removed.append(text)
        else:
            kept.append(f)
    data["facts"] = kept
    if removed:
        _save(data)
    return {"ok": True, "removed": removed, "count": before - len(kept)}


def set_pref(key: str, value: Any) -> dict[str, Any]:
    data = _load()
    data["prefs"][key] = value
    _save(data)
    return {"ok": True, "key": key, "value": value}


def get_pref(key: str, default: Any = None) -> Any:
    return _load().get("prefs", {}).get(key, default)


def add_lesson(text: str, source: str = "voice") -> dict[str, Any]:
    data = _load()
    text = _norm(text)
    if not text:
        return {"ok": False}
    for item in data.get("lessons", []):
        if _norm(item.get("text", "")).lower() == text.lower():
            item["ts"] = _now()
            _save(data)
            return {"ok": True, "deduped": True}
    item = {"id": uuid.uuid4().hex[:10], "text": text, "ts": _now(), "source": source}
    data.setdefault("lessons", []).append(item)
    data["lessons"] = data["lessons"][-MAX_LESSONS:]
    _save(data)
    return {"ok": True, "lesson": item}


def log_episode(*, user_text: str, assistant_text: str, intent: str = "", tool: str = "", ok: bool = True, meta: dict[str, Any] | None = None) -> None:
    data = _load()
    ep = {
        "id": uuid.uuid4().hex[:10],
        "ts": _now(),
        "user": _norm(user_text)[:500],
        "assistant": _norm(assistant_text)[:800],
        "intent": intent,
        "tool": tool,
        "ok": ok,
    }
    if meta:
        ep["meta"] = meta
    data.setdefault("episodes", []).append(ep)
    data["episodes"] = data["episodes"][-MAX_EPISODES:]
    _save(data)


def recall(query: str, limit: int = 6) -> list[str]:
    data = _load()
    q = _tokens(query)
    scored: list[tuple[int, str]] = []
    for f in data.get("facts", []):
        text = f.get("text", "")
        hay = _tokens(text)
        score = len(q & hay)
        if score:
            scored.append((score, f"FACT: {text}"))
    for lesson in data.get("lessons", []):
        text = lesson.get("text", "")
        hay = _tokens(text)
        score = len(q & hay)
        if score:
            scored.append((score + 1, f"LESSON: {text}"))
    # include recent relevant episodes
    for ep in reversed(data.get("episodes", [])[-40:]):
        text = (ep.get("user","") + " " + ep.get("assistant","")).strip()
        hay = _tokens(text)
        score = len(q & hay)
        if score:
            scored.append((score, f"RECENT: user said '{ep.get('user','')}' -> assistant '{ep.get('assistant','')[:160]}'"))
    # merge second brain facts/notes (tenant-local voice context)
    try:
        from . import second_brain
        for f in second_brain.list_facts(q=query, limit=8, tenant_id="local"):
            text = str(f.get("text", ""))
            hay = _tokens(text)
            score = len(q & hay) if q else 1
            if score:
                scored.append((score, f"BRAIN: {text}"))
        for n in (second_brain.list_notes("wiki", q=query, limit=2, tenant_id="local") + second_brain.list_notes("sources", q=query, limit=2, tenant_id="local")):
            text = f"{n.get('title','')} {n.get('snippet','')}"
            hay = _tokens(text)
            score = len(q & hay) if q else 1
            if score:
                scored.append((score, f"BRAIN_NOTE: {n.get('title','')} - {n.get('snippet','')[:160]}"))
    except Exception:
        pass
    scored.sort(key=lambda x: -x[0])
    out = []
    seen = set()
    for _, item in scored:
        k = item.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def recent_episodes(n: int = 8) -> list[dict[str, Any]]:
    return list(_load().get("episodes", [])[-n:])


def build_context(query: str = "", context: dict[str, Any] | None = None) -> dict[str, Any]:
    data = _load()
    mem = recall(query, limit=6) if query else []
    ctx = context or {}
    return {
        "profile": data.get("profile", {}),
        "prefs": data.get("prefs", {}),
        "facts_count": len(data.get("facts", [])),
        "lessons_count": len(data.get("lessons", [])),
        "recent_episodes": recent_episodes(6),
        "recalled": mem,
        "current_tab": ctx.get("tab"),
        "music_target": ctx.get("musicTarget") or data.get("prefs", {}).get("music_target"),
    }


def snapshot() -> dict[str, Any]:
    data = _load()
    return {
        "version": data.get("version"),
        "updated_at": data.get("updated_at"),
        "profile": data.get("profile", {}),
        "prefs": data.get("prefs", {}),
        "facts_count": len(data.get("facts", [])),
        "lessons_count": len(data.get("lessons", [])),
        "episodes_count": len(data.get("episodes", [])),
        "recent_facts": [f.get("text") for f in data.get("facts", [])[-8:]],
        "recent_lessons": [x.get("text") for x in data.get("lessons", [])[-6:]],
    }


def clear() -> dict[str, Any]:
    data = _default()
    _save(data)
    return {"ok": True, "cleared": True}


def parse_preference(text: str) -> tuple[str, Any] | None:
    # "remember my default music device is Windows" / "my music target is ipad"
    m = re.search(r"\b(?:default\s+)?music\s+(?:device|target|speaker)\s+is\s+([a-z0-9 _-]+)", text, re.I)
    if m:
        return ("music_target", m.group(1).strip())
    m = re.search(r"\bmy name is\s+([a-z0-9 _-]+)", text, re.I)
    if m:
        return ("user_name", m.group(1).strip())
    return None


def auto_learn(user_text: str, assistant_text: str, intent: str, tool: str, ok: bool) -> list[str]:
    learned: list[str] = []
    pref = parse_preference(user_text)
    if pref:
        set_pref(pref[0], pref[1])
        learned.append(f"Saved preference {pref[0]}={pref[1]}")
    low = user_text.lower()
    if any(k in low for k in ["remember", "note that", "save this", "learn this"]):
        fact = re.sub(r"^(please\s+)?(remember|note that|save this|learn this)\s*(that)?\s*[:,-]?\s*", "", user_text, flags=re.I).strip()
        if fact:
            remember_fact(fact, source="voice")
            learned.append("Saved to memory")
    # Javis-like lesson capture from failures/successes
    if not ok and tool:
        add_lesson(f"When tool {tool} failed for request '{_norm(user_text)[:120]}', respond with the error and suggest a concrete next step.", source="auto")
    if ok and intent == "music_search_play":
        add_lesson("For music requests, prefer hivedeck_music_play with a clear query; route to preferred music_target when known.", source="auto")
    return learned
