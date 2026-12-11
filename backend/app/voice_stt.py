"""Local Whisper STT for Hivedeck voice control (runs on EC2, no browser speech service)."""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any

_MODEL_LOCK = threading.Lock()
_MODEL: Any = None


def _model_name() -> str:
    return (os.getenv("HIVEDECK_WHISPER_MODEL") or "small").strip() or "small"


def _model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        from faster_whisper import WhisperModel

        # CPU int8 for EC2; configurable model size.
        _MODEL = WhisperModel(
            _model_name(),
            device="cpu",
            compute_type="int8",
            cpu_threads=int(os.getenv("HIVEDECK_WHISPER_THREADS", "4")),
        )
        return _MODEL


def transcribe_audio(data: bytes, filename: str = "audio.webm", language: str | None = None) -> dict[str, Any]:
    if not data:
        raise ValueError("Empty audio")
    # Compatibility: PyAV/faster-whisper version mismatch on EC2.
    try:
        import av
        if not getattr(av.open, "_hivedeck_patched", False):
            _real_open = av.open
            def _open(*a, **kw):
                kw.pop("metadata_errors", None)
                return _real_open(*a, **kw)
            _open._hivedeck_patched = True  # type: ignore[attr-defined]
            av.open = _open
    except Exception:
        pass
    suffix = Path(filename or "audio.webm").suffix or ".webm"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(data)
        tmp.close()
        model = _model()
        # Greedy decoding + fixed English + no carry-over is much faster on CPU
        # and keeps short commands accurate; the prompt biases Hivedeck terms.
        segments, info = model.transcribe(
            tmp.name,
            language=language or "en",
            vad_filter=True,
            beam_size=1,
            best_of=1,
            temperature=0.0,
            condition_on_previous_text=False,
            initial_prompt=(
                "Hivedeck voice commands: Swarm, Brain, Browser, Work, Jobs, "
                "Machines, Docker, PS5, lights, music, agent, task, deploy, "
                "open, close, check status, transcribe, remember."
            ),
        )
        text = " ".join((seg.text or "").strip() for seg in segments).strip()
        return {
            "ok": True,
            "text": text,
            "model": f"whisper-{_model_name()}",
            "language": getattr(info, "language", None),
            "duration": getattr(info, "duration", None),
        }
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
