"""A noisy moment at startup must not leave Jarvis half-deaf (2026-12-26: floor 678, threshold 1628)."""
import contextlib
from types import SimpleNamespace

import numpy as np
import pytest

import core.voice as voice
from core.voice import MicLevels, VoiceSettings

FRAME = 1280  # 80 ms at 16 kHz, what the wake loop reads


def frame(level):
    return np.full((FRAME, 1), int(level), dtype=np.int16)


def levels(*runs, startup=678.0):
    mic = MicLevels(startup)
    for level, count in runs:
        for _ in range(count):
            mic.add(frame(level))
    return mic


def test_threshold_recovers_after_a_noisy_startup():
    mic = levels((30, 150), (2000, 12))
    assert mic.speech_threshold(VoiceSettings()) == 120  # the usual quiet-room minimum


def test_steady_noise_still_raises_the_threshold():
    mic = levels((300, 150), (3000, 12), startup=30.0)
    assert mic.speech_threshold(VoiceSettings()) == 720  # 300 x 2.4


def test_never_needs_more_than_half_the_wake_word_loudness():
    """In a loud room, speech as loud as his "hey Jarvis" must still count."""
    mic = levels((600, 150), (1600, 12))
    assert mic.speech_threshold(VoiceSettings()) == 800  # not 600 x 2.4 = 1440


def test_threshold_stays_above_the_noise():
    """Otherwise the noise counts as speech and he records for the full 45 seconds."""
    mic = levels((600, 150), (900, 12))
    assert mic.speech_threshold(VoiceSettings()) > 600


def test_uses_the_startup_measurement_until_he_has_listened_a_while():
    mic = levels((3000, 12), startup=100.0)
    assert mic.speech_threshold(VoiceSettings()) == 240


def test_old_noise_is_forgotten():
    mic = levels((5000, 200), (30, 160), (2000, 12))
    assert mic.speech_threshold(VoiceSettings()) == 120


def test_a_fixed_threshold_in_the_settings_wins():
    mic = levels((600, 150), (1600, 12))
    assert mic.speech_threshold(VoiceSettings(speech_rms_threshold=333)) == 333


def test_wake_loop_listens_with_an_up_to_date_threshold(monkeypatch):
    """The whole loop: noise while starting, quiet for a while, then "hey Jarvis"."""
    script = iter([678] * 10 + [30] * 150 + [2000] * 12)
    current = {"level": 0}

    class Stream:
        def read(self, frames):
            current["level"] = next(script)
            return frame(current["level"]), False

    class Model:
        def __init__(self, **kwargs):
            self.loud = 0

        def reset(self):
            pass

        def predict(self, audio):
            self.loud += current["level"] == 2000
            return {"hey jarvis": 0.95 if self.loud == 12 else 0.0}

    heard = []

    def session(stream, settings, speech_threshold, speaker, **kwargs):
        heard.append(speech_threshold)
        raise KeyboardInterrupt  # ends the loop

    sd = SimpleNamespace()
    monkeypatch.setattr(voice, "open_microphone", lambda sd, blocksize: contextlib.nullcontext(Stream()))
    monkeypatch.setattr(voice, "_require_audio_stack", lambda: (sd, Model, SimpleNamespace(download_models=lambda: None)))
    monkeypatch.setattr(voice, "use_spoken_confirmation", lambda: None)
    monkeypatch.setattr(voice, "make_console_safe", lambda: None)
    monkeypatch.setattr(voice, "send_voice_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(voice, "Speaker", lambda: SimpleNamespace(provider_status="fake"))
    monkeypatch.setattr(voice, "_run_conversation_session", session)
    monkeypatch.setattr(voice.VoiceSettings, "from_config", classmethod(lambda cls: cls()))

    voice.run_voice_loop("conversation")
    assert heard == [120]
