"""A small speech-to-text model on this PC, for catching a quick "stop" while Jarvis speaks.

Requests still go to OpenAI, which is far more accurate. This one only has to know a few words
quickly, and nothing it hears leaves the PC.
"""
from __future__ import annotations

import threading
from typing import Callable

import numpy as np

from core.config import ROOT

MODEL_NAME = "tiny.en"
MODEL_DIR = ROOT / "data" / "speech_models" / MODEL_NAME

_model = None
_started = False


def download() -> None:
    """Fetch the model (about 76 MB) from Hugging Face."""
    from faster_whisper import download_model

    download_model(MODEL_NAME, output_dir=str(MODEL_DIR))


def start_loading(say: Callable[[str], None]) -> None:
    """Load the model in the background, so starting up isn't held up. Never raises."""
    global _started
    if _started:
        return
    _started = True

    def load() -> None:
        global _model
        try:
            from faster_whisper import WhisperModel

            if not (MODEL_DIR / "model.bin").exists():
                raise FileNotFoundError("it isn't downloaded; run: python main.py --get-voice-models")
            model = WhisperModel(str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=4)
            list(model.transcribe(np.zeros(SAMPLES_TO_WARM_UP, np.float32), language="en")[0])
            _model = model
        except Exception as exc:
            say(f"[yellow]A quick \"stop\" won't interrupt Jarvis:[/yellow] speech model: {exc}")

    threading.Thread(target=load, name="local-speech", daemon=True).start()


SAMPLES_TO_WARM_UP = 16000


def hear(audio: np.ndarray) -> str | None:
    """The words in a short clip, or None when there's no model to ask."""
    if _model is None:
        return None
    try:
        samples = np.asarray(audio, dtype=np.float32) / 32768.0
        samples = np.concatenate([samples, np.zeros(4000, np.float32)])  # it mishears clipped endings
        segments, _ = _model.transcribe(
            samples, language="en", beam_size=1, without_timestamps=True, condition_on_previous_text=False,
            hotwords="Jarvis, stop",
        )  # fmt: skip
        return " ".join(segment.text for segment in segments if segment.no_speech_prob < 0.8).strip()
    except Exception:
        return None
