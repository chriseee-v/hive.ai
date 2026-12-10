"""Local text-to-speech using Piper with a Javis-style British voice.

Default voice: en_GB-alan-medium (rhasspy/piper-voices), tuned like JARVIS:
calm, precise pace (length_scale 0.9), smooth delivery (noise_scale 0.6),
sentence silence 0.3s.
"""
from __future__ import annotations

import io
import os
import threading
import wave
from pathlib import Path
from typing import Any

VOICE_DIR = Path(os.getenv("HIVEDECK_PIPER_VOICES_DIR", "/home/ubuntu/piper-voices"))
VOICE_NAME = os.getenv("HIVEDECK_PIPER_VOICE", "en_GB-alan-medium")

_lock = threading.Lock()
_voice: Any = None


def available() -> bool:
    return (VOICE_DIR / f"{VOICE_NAME}.onnx").exists()


def _get_voice():
    global _voice
    if _voice is None:
        from piper import PiperVoice

        model = VOICE_DIR / f"{VOICE_NAME}.onnx"
        config = model.with_suffix(".onnx.json")
        _voice = PiperVoice.load(
            str(model),
            config_path=str(config) if config.exists() else None,
        )
    return _voice


def synthesize(text: str) -> bytes:
    """Return WAV bytes for text using the Jarvis-style Piper voice."""
    text = (text or "").strip()
    if not text:
        raise ValueError("text is required")
    if not available():
        raise FileNotFoundError(
            f"Piper voice model not found: {VOICE_DIR / (VOICE_NAME + '.onnx')}"
        )
    from piper import SynthesisConfig

    try:
        length_scale = float(os.getenv("HIVEDECK_PIPER_LENGTH_SCALE", "0.9"))
        noise_scale = float(os.getenv("HIVEDECK_PIPER_NOISE_SCALE", "0.6"))
        noise_w = float(os.getenv("HIVEDECK_PIPER_NOISE_W", "0.8"))
        sentence_silence = float(os.getenv("HIVEDECK_PIPER_SENTENCE_SILENCE", "0.3"))
    except ValueError:
        length_scale, noise_scale, noise_w, sentence_silence = 0.9, 0.6, 0.8, 0.3
    config = SynthesisConfig(
        length_scale=length_scale,
        noise_scale=noise_scale,
        noise_w_scale=noise_w,
        sentence_silence=sentence_silence,
    )
    buf = io.BytesIO()
    with _lock:
        voice = _get_voice()
        with wave.open(buf, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file, syn_config=config)
    return buf.getvalue()
