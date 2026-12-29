"""Jarvis's voices hand back audio, and one player plays it and can stop at once."""
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

import core.speech as speech
from core.speech import Playback, Speaker, SpokenAudio, TTSSettings


class Clock:
    now = 100.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def sound(monkeypatch):
    """A stand-in for Windows' sound player."""
    calls = []
    fake = SimpleNamespace(
        SND_FILENAME=1, SND_ASYNC=2, SND_NODEFAULT=4, PlaySound=lambda path, flags: calls.append((path, flags))
    )
    clock = Clock()
    monkeypatch.setitem(sys.modules, "winsound", fake)
    monkeypatch.setattr(speech, "time", clock)
    return SimpleNamespace(calls=calls, clock=clock)


def audio(seconds=1.0, rate=16000):
    return SpokenAudio(np.full(int(seconds * rate), 1000, np.int16), rate)


def elevenlabs(monkeypatch, body, **options):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    request = httpx.Request("POST", "https://api.elevenlabs.io")
    monkeypatch.setattr(speech.httpx, "post", lambda *a, **k: httpx.Response(200, content=body, request=request))
    monkeypatch.setattr(speech.LocalPyttsx3Provider, "available", lambda self: True)
    monkeypatch.setattr(speech.LocalPyttsx3Provider, "synthesize", lambda self, text: audio(0.5))
    return Speaker(TTSSettings(provider="elevenlabs", fallback_provider="local", elevenlabs_voice_id="v", **options))


def test_prepare_returns_audio_without_playing(sound, monkeypatch):
    spoken = elevenlabs(monkeypatch, b"\x01\x00" * 16000).prepare("Good evening, sir.")
    assert spoken.seconds == 1.0
    assert sound.calls == []


def test_playback_starts_without_waiting_and_ends_by_itself(sound):
    playback = Playback(audio(1.0))
    playback.start()
    path, flags = sound.calls[0]
    assert flags & 2 and Path(path).exists()
    assert playback.playing
    sound.clock.now += 1.1
    assert playback.playing  # the sound card runs a little behind
    sound.clock.now += 0.15
    assert not playback.playing
    assert not Path(path).exists()


def test_stop_silences_at_once(sound):
    playback = Playback(audio(30))
    playback.start()
    path = sound.calls[0][0]
    playback.stop()
    assert sound.calls[-1][0] is None
    assert not playback.playing
    assert not Path(path).exists()


def test_say_waits_until_he_has_finished(sound, monkeypatch):
    before = sound.clock.now
    assert elevenlabs(monkeypatch, b"\x01\x00" * 32000).say("Good evening, sir.")
    assert sound.clock.now - before >= 2.0


def test_rate_follows_the_elevenlabs_format(sound, monkeypatch):
    speaker = elevenlabs(monkeypatch, b"\x01\x00" * 22050, elevenlabs_output_format="pcm_22050")
    spoken = speaker.prepare("hello")
    assert (spoken.rate, spoken.seconds) == (22050, 1.0)


def test_an_empty_reply_falls_back(sound, monkeypatch):
    speaker = elevenlabs(monkeypatch, b"")
    assert speaker.prepare("hello").seconds == 0.5
    assert speaker.last_provider_used == "local"
    assert "elevenlabs" in speaker.last_error


def test_a_cut_off_sample_is_dropped(sound, monkeypatch):
    assert len(elevenlabs(monkeypatch, b"\x01\x00\x01").prepare("hello").samples) == 1


def test_muted_gives_empty_audio(sound):
    speaker = Speaker(TTSSettings(enabled=False))
    assert len(speaker.prepare("hello").samples) == 0
    assert speaker.say("hello")
    assert sound.calls == []


def test_mp3_still_opens_the_default_player(sound, monkeypatch):
    opened = []
    monkeypatch.setattr(speech.os, "startfile", opened.append, raising=False)
    spoken = elevenlabs(monkeypatch, b"ID3", elevenlabs_output_format="mp3_44100").prepare("hello")
    assert len(spoken.samples) == 0 and len(opened) == 1
    Path(opened[0]).unlink()


def broken_player(monkeypatch, sound):
    def fail(path, flags):
        raise RuntimeError("Failed to play sound")

    monkeypatch.setattr(sys.modules["winsound"], "PlaySound", fail)


def test_no_sound_output_does_not_end_voice_mode(monkeypatch, sound):
    import core.voice as voice

    broken_player(monkeypatch, sound)
    warnings = []
    monkeypatch.setattr(voice.console, "print", lambda *args: warnings.append(str(args)))
    monkeypatch.setattr(voice, "_TTS_WARNINGS_SHOWN", set())
    voice.speak(SimpleNamespace(prepare=lambda text: audio(), last_error=""), "Hello, sir.")
    assert "Failed to play sound" in warnings[0]


def test_say_reports_that_nothing_could_be_played(monkeypatch, sound):
    broken_player(monkeypatch, sound)
    speaker = Speaker(TTSSettings(provider="none"))
    monkeypatch.setattr(speaker, "prepare", lambda text: audio())
    assert speaker.say("Hello, sir.") is False
    assert "Failed to play sound" in speaker.last_error
