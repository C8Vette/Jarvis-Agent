"""Knowing Ethan's voice, so Jarvis answers him and not the room.

Ethan says three sentences once ("learn my voice"). Jarvis keeps a voiceprint, 256 numbers in
data/voice_id/, and never the recordings. Everything here runs on this PC.

A check has three answers: OWNER, OTHER, or UNSURE (too short, no model, or something broke).
What to do about UNSURE is the caller's choice, because it differs: a request is let in, but
teaching him a new voice isn't.

`fbank`, `embed` and `speech_seconds` are adapted from OpenUltron
(https://github.com/codeWithNitish01/OpenUltron, Apache License 2.0), `src/ultron/voice_id.py`.
Changed: three answers instead of two, thresholds adjusted from Ethan's own clips, guest mode,
and damaged files handled. The model is WeSpeaker's ResNet34 (CC BY 4.0), unmodified.
See THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Callable

import httpx
import numpy as np

from core.config import ROOT, load_device_config

DIR = ROOT / "data" / "voice_id"
MODEL = DIR / "voxceleb_resnet34_LM.onnx"
MODEL_URL = (
    "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx"
)
MODEL_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"

SAMPLE_RATE = 16000
OWNER, OTHER, UNSURE = "owner", "other", "unsure"
DEFAULT_THRESHOLD = 0.30
DEFAULT_WAKE_CUTOFF = 0.15
LOWEST_LEARNED_THRESHOLD = 0.25
LEARNED_MARGIN = 0.05
MIN_SPEECH_SECONDS = 0.5  # shorter clips can't be judged
SURE_SPEECH_SECONDS = 0.8  # below this, a poor match is only doubt: his own short clips can score low
GUEST_HOURS = 4

_current_clip: np.ndarray | None = None
_learning_requested = False


def PRINT() -> Path:
    return DIR / "owner.npy"


def LEARNED() -> Path:
    return DIR / "voice.json"


def GUEST() -> Path:
    return DIR / "guest.json"


def IGNORED() -> Path:
    return DIR / "ignored.json"


@dataclass(frozen=True)
class Check:
    verdict: str
    score: float | None = None
    broken: bool = False


def _now() -> datetime:
    return datetime.now()


# ---------------------------------------------------------------- settings and files


def _setting(name: str, default: float) -> float:
    try:
        value = float((load_device_config().get("voice_id") or {}).get(name, default))
    except Exception:
        return default
    return value if 0 <= value <= 1 else default  # also catches "not a number"


def enabled() -> bool:
    try:
        return bool((load_device_config().get("voice_id") or {}).get("enabled", True))
    except Exception:
        return True


def threshold() -> float:
    """The score that counts as Ethan: the setting, or lower if learning his voice showed it should be."""
    setting = _setting("threshold", DEFAULT_THRESHOLD)
    learned = _read_json(LEARNED()).get("threshold")
    return min(setting, learned) if isinstance(learned, (int, float)) else setting


def wake_cutoff() -> float:
    return _setting("wake_cutoff", DEFAULT_WAKE_CUTOFF)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: bytes) -> None:
    """Replace the file in one go, so a crash can't leave half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(data)
    os.replace(partial, path)


def _write_json(path: Path, data: dict) -> None:
    _write(path, json.dumps(data).encode("utf-8"))


def _voiceprint() -> np.ndarray | None:
    try:
        with PRINT().open("rb") as handle:
            saved = np.load(handle, allow_pickle=False)
        return saved if saved.shape == (256,) and np.isfinite(saved).all() else None
    except Exception:
        return None


def has_voiceprint() -> bool:
    return _voiceprint() is not None


def model_present() -> bool:
    return MODEL.exists()


def checking() -> bool:
    """Whether other people are being ignored right now."""
    return enabled() and has_voiceprint() and model_present() and not guest_mode()


# ---------------------------------------------------------------- the model


@lru_cache(maxsize=1)
def _mel_bank() -> np.ndarray:
    """Kaldi's 80 triangular mel filters over 256 FFT bins (20 Hz to 8 kHz)."""

    def mel(frequency):
        return 1127.0 * np.log(1.0 + np.asarray(frequency) / 700.0)

    edges = np.linspace(mel(20.0), mel(SAMPLE_RATE / 2), 82)
    bins = mel(np.arange(256) * SAMPLE_RATE / 512)
    low, middle, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    rising = (bins - low) / (middle - low)
    falling = (high - bins) / (high - middle)
    return np.maximum(0.0, np.minimum(rising, falling))


def fbank(audio: np.ndarray) -> np.ndarray:
    """(frames, 80) log-mel features of 16-bit audio, mean-normalised, like Kaldi and WeSpeaker."""
    samples = np.asarray(audio, dtype=np.float64)
    count = 1 + (len(samples) - 400) // 160
    frames = samples[np.arange(400)[None, :] + 160 * np.arange(count)[:, None]]
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1].copy()
    frames[:, 0] *= 0.03
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85
    power = np.abs(np.fft.rfft(frames * window, 512)) ** 2
    features = np.log(np.maximum(power[:, :256] @ _mel_bank().T, 1.19e-7))
    return (features - features.mean(axis=0)).astype(np.float32)


@lru_cache(maxsize=1)
def _session():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    return onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])


def embed(audio: np.ndarray) -> np.ndarray:
    """A clip's voiceprint: 256 numbers, length 1."""
    vector = _session().run(None, {"feats": fbank(audio)[None]})[0][0]
    return vector / np.linalg.norm(vector)


def download() -> None:
    """Fetch the voice model (26.5 MB) from Hugging Face and check its fingerprint."""
    response = httpx.get(MODEL_URL, follow_redirects=True, timeout=120)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != MODEL_SHA256:
        raise RuntimeError("The voice model's fingerprint doesn't match, so it wasn't kept.")
    _write(MODEL, response.content)


# ---------------------------------------------------------------- checking


def speech_seconds(audio: np.ndarray) -> float:
    """Seconds of actual voice: 20 ms steps at least 15% as loud as the loudest."""
    samples = np.asarray(audio, dtype=np.float64)
    steps = samples[: len(samples) // 320 * 320].reshape(-1, 320)
    if not len(steps):
        return 0.0
    loudness = np.sqrt((steps**2).mean(axis=1))
    return float((loudness > 0.15 * loudness.max()).sum() * 0.02) if loudness.max() > 0 else 0.0


def check(audio: np.ndarray, cutoff: float | None = None) -> Check:
    """Whose voice is it? With a lower `cutoff`, scores between it and the threshold are UNSURE."""
    try:
        seconds = speech_seconds(audio)
        if seconds < MIN_SPEECH_SECONDS:
            return Check(UNSURE)
        saved = _voiceprint()
        if saved is None:
            return Check(UNSURE, broken=True)
        score = float(embed(audio) @ saved)
    except Exception:
        return Check(UNSURE, broken=True)
    limit = threshold()
    if cutoff is None and seconds < SURE_SPEECH_SECONDS:
        cutoff = wake_cutoff()
    if score >= limit:
        return Check(OWNER, score)
    return Check(OTHER if score < (limit if cutoff is None else cutoff) else UNSURE, score)


class VoiceGate:
    """Lets Ethan in and keeps other people out, for one conversation.

    `confirmed` turns on once any clip in the conversation is certainly his. After that, words too
    short to judge ("yes") are taken as his.
    """

    def __init__(self, say: Callable[[str], None] = lambda text: None) -> None:
        self.confirmed = False
        self._say = say  # every score goes in the voice log, so the limits can be tuned from real use
        self._broken = False
        self._unproven = np.array([], dtype=np.int16)  # the wake word, and anything unclear since

    @property
    def active(self) -> bool:
        return not self._broken and checking()

    def _check(self, audio: np.ndarray, cutoff: float | None = None) -> str:
        """A check that lets everyone in if voice ID breaks, so he never goes deaf."""
        result = check(audio, cutoff)
        if result.broken:
            self._broken = True
            self._say("[yellow]Voice ID isn't working, so I'm answering everyone.[/yellow]")
            return OWNER
        score = "too short to score" if result.score is None else f"score {result.score:.2f}"
        self._say(f"[dim]Voice ID: {result.verdict} ({score}).[/dim]")
        if result.verdict == OWNER:
            self.confirmed = True
        elif result.verdict == OTHER:
            note_ignored(result.score)
        return result.verdict

    def wake_allowed(self, audio: np.ndarray) -> bool:
        """"Hey Jarvis" is short, so only a voice that's clearly someone else's is turned away."""
        self._unproven = np.asarray(audio, dtype=np.int16).reshape(-1)
        return not self.active or self._check(audio, wake_cutoff()) != OTHER

    def allows_interruption(self, audio: np.ndarray) -> bool:
        return not self.active or self._check(audio) == OWNER

    def judge(self, audio: np.ndarray) -> str:
        """Whose voice is this part of a recording?"""
        return self._check(audio)

    def judge_short(self, audio: np.ndarray) -> str:
        """A whole request too short to judge alone: judge it with the wake word before it."""
        if self.confirmed:
            return OWNER
        self._unproven = np.concatenate([self._unproven, audio])
        return self._check(self._unproven)


# ---------------------------------------------------------------- learning


def _own_scores(prints: list[np.ndarray]) -> list[float]:
    """How well each clip matches the others."""
    scores = []
    for index, one in enumerate(prints):
        others = np.mean([other for i, other in enumerate(prints) if i != index], axis=0)
        scores.append(float(one @ others / max(np.linalg.norm(others), 1e-9)))
    return scores


def enroll(clips: list[np.ndarray]) -> bool:
    """Learn the voice in these clips. False, changing nothing, if they don't sound like one person."""
    prints = [embed(audio) for audio in clips]
    lowest = min(_own_scores(prints))
    if lowest < DEFAULT_WAKE_CUTOFF:
        return False
    learned = min(DEFAULT_THRESHOLD, max(LOWEST_LEARNED_THRESHOLD, lowest - LEARNED_MARGIN))
    mean = np.mean(prints, axis=0)
    partial = DIR / "owner.npy.part"
    DIR.mkdir(parents=True, exist_ok=True)
    with partial.open("wb") as handle:
        np.save(handle, (mean / np.linalg.norm(mean)).astype(np.float32))
    os.replace(partial, PRINT())
    _write_json(LEARNED(), {"learned_at": _now().isoformat(timespec="seconds"), "threshold": round(learned, 3)})
    return True


def forget() -> bool:
    """Delete the voiceprint, so he answers everyone. True if there was one."""
    had = PRINT().exists()
    for path in (PRINT(), LEARNED()):
        path.unlink(missing_ok=True)
    return had


def request_learning() -> None:
    global _learning_requested
    _learning_requested = True


def take_learning_request() -> bool:
    global _learning_requested
    taken, _learning_requested = _learning_requested, False
    return taken


# ---------------------------------------------------------------- guest mode


def start_guest_mode() -> None:
    _write_json(GUEST(), {"until": (_now() + timedelta(hours=GUEST_HOURS)).isoformat(timespec="seconds")})


def end_guest_mode() -> None:
    GUEST().unlink(missing_ok=True)


def _guest_until() -> datetime | None:
    try:
        until = datetime.fromisoformat(_read_json(GUEST())["until"])
        return until if _now() < until <= _now() + timedelta(hours=GUEST_HOURS) else None
    except (KeyError, TypeError, ValueError):
        return None


def guest_mode() -> bool:
    return _guest_until() is not None


# ---------------------------------------------------------------- what only Ethan may do


def set_current_clip(audio: np.ndarray | None) -> None:
    """The recording of the request being handled. None for typed commands and the Control Center."""
    global _current_clip
    _current_clip = audio


def heard_by_voice() -> bool:
    """Whether the request being handled came from the wake-word loop."""
    return _current_clip is not None


def current_is_owner() -> bool:
    """Whether the request being handled is certainly Ethan's. "Couldn't tell" is a no.

    Checked against his voiceprint even in guest mode or with voice ID switched off.
    """
    if _current_clip is None or not has_voiceprint():
        return True
    return check(_current_clip).verdict == OWNER


# ---------------------------------------------------------------- for the Control Center


def note_ignored(score: float | None) -> None:
    try:
        _write_json(IGNORED(), {"at": _now().isoformat(timespec="seconds"), "score": score})
    except OSError:
        pass


def status() -> dict:
    until = _guest_until()
    learned = has_voiceprint()
    return {
        "enabled": enabled(),
        "model_present": model_present(),
        "learned": learned,
        "learned_at": _read_json(LEARNED()).get("learned_at") if learned else None,
        "threshold": threshold(),
        "guest_mode": until is not None,
        "guest_until": until.isoformat(timespec="seconds") if until else None,
        "last_ignored": _read_json(IGNORED()) or None,
    }
