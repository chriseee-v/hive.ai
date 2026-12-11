"""OpenRouter LLM call for Hivedeck voice brain (Javis-style decision layer).

Falls back on rate limit/quota errors to fallback models/providers.
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error
from typing import Any

OPENROUTER_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1/chat/completions")
DEFAULT_MODEL = os.getenv("HIVEDECK_VOICE_MODEL", "openai/gpt-4o-mini")
# Comma-separated fallbacks. On 429/402/quota errors we try these.
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "HIVEDECK_VOICE_FALLBACK_MODELS",
    "openrouter/free,meta-llama/llama-3.3-70b-instruct:free,google/gemini-2.0-flash-exp:free"
).split(",") if m.strip()]
# Optional OpenCode/other OpenAI-compatible fallback endpoint (no key needed if local)
OPENCODE_URL = os.getenv("HIVEDECK_VOICE_OPENCODE_URL", "").strip()  # e.g. http://127.0.0.1:4096/v1/chat/completions
OPENCODE_MODEL = os.getenv("HIVEDECK_VOICE_OPENCODE_MODEL", "").strip()


def _key() -> str:
    return (os.getenv("OPENROUTER_API_KEY") or os.getenv("OPEN_ROUTER_API_KEY") or os.getenv("COMMAND_CENTRE_OPENROUTER_API_KEY") or "").strip()


def available() -> bool:
    return bool(_key()) or bool(OPENCODE_URL)


def _do_chat(url: str, key: str, payload: dict[str, Any], timeout: int = 45) -> dict[str, Any]:
    headers = {"Content-Type": "application/json", "HTTP-Referer": "https://hivedeck.online", "X-Title": "Hivedeck Voice Brain"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:600]
        except Exception:
            pass
        err = RuntimeError(f"LLM HTTP {e.code}: {body}")
        err.status = e.code  # type: ignore[attr-defined]
        err.body = body  # type: ignore[attr-defined]
        raise err
    except Exception as e:
        raise RuntimeError(f"LLM error: {e}")
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    return {
        "ok": True,
        "model": data.get("model") or payload.get("model"),
        "content": (msg.get("content") or "").strip(),
        "tool_calls": msg.get("tool_calls") or [],
        "finish_reason": choice.get("finish_reason"),
        "usage": data.get("usage"),
        "raw": data,
    }


def _is_limit_error(err: Exception) -> bool:
    status = getattr(err, "status", None)
    if status in (429, 402, 503, 529):
        return True
    text = str(err).lower()
    return any(x in text for x in ["rate limit", "ratelimit", "quota", "too many requests", "insufficient", "limit exceeded", "credit"])


def chat(messages: list[dict[str, Any]], *, model: str | None = None, tools: list[dict[str, Any]] | None = None, temperature: float = 0.2, max_tokens: int = 500) -> dict[str, Any]:
    key = _key()
    payload_base: dict[str, Any] = {
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if tools:
        payload_base["tools"] = tools
        payload_base["tool_choice"] = "auto"

    errors = []

    # primary: OpenRouter configured model
    if key:
        primary = model or DEFAULT_MODEL
        models_to_try = [primary] + [m for m in FALLBACK_MODELS if m != primary]
        for m in models_to_try:
            payload = dict(payload_base)
            payload["model"] = m
            try:
                result = _do_chat(OPENROUTER_URL, key, payload)
                if m != primary:
                    result["fallback_from"] = primary
                return result
            except Exception as e:
                errors.append(f"{m}: {e}")
                if not _is_limit_error(e):
                    # non-limit error on primary model: still try fallbacks once
                    if m == primary:
                        continue
                    break
                # limit error -> try next fallback
                continue

    # secondary: local OpenCode-compatible endpoint (if configured)
    if OPENCODE_URL:
        payload = dict(payload_base)
        payload["model"] = OPENCODE_MODEL or "default"
        try:
            result = _do_chat(OPENCODE_URL, "", payload)
            result["fallback_from"] = "openrouter"
            return result
        except Exception as e:
            errors.append(f"opencode:{e}")

    if errors:
        raise RuntimeError("LLM failed. " + " | ".join(errors)[-1200:])
    raise RuntimeError("No LLM configured (set OPENROUTER_API_KEY or HIVEDECK_VOICE_OPENCODE_URL)")
