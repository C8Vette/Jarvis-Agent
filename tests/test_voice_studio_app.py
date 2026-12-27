"""Jarvis opens Voice Studio by himself and keeps it on while he's running."""
import contextlib
from types import SimpleNamespace

import httpx
import pytest

import core.voice as voice
import core.voice_studio as voice_studio
from core.speech import TTSSettings


@pytest.fixture
def app(monkeypatch):
    """A pretend Voice Studio: what was asked of it, and whether it's on."""
    state = SimpleNamespace(on=False, opened=0, pings=[], installed=True)

    def get(url, **kwargs):
        state.pings.append(url)
        if not state.on:
            raise httpx.ConnectError("closed")
        return httpx.Response(200, json={"voices": []}, request=httpx.Request("GET", url))

    def open_app():
        if not state.installed:
            raise OSError("not installed")
        state.opened += 1

    monkeypatch.setattr(voice_studio.httpx, "get", get)
    monkeypatch.setattr(voice_studio, "open_app", open_app)
    return state


def settings(**kwargs):
    return lambda: TTSSettings(**{"provider": "elevenlabs", "fallback_provider": "voicestudio", **kwargs})


def rounds(count, keeper):
    for _ in range(count):
        keeper.check()


def test_opens_it_when_it_is_the_backup_voice_and_closed(app):
    voice_studio.Keeper(settings()).check()
    assert app.opened == 1


def test_opens_it_when_it_is_the_main_voice(app):
    voice_studio.Keeper(settings(provider="voicestudio", fallback_provider="local")).check()
    assert app.opened == 1


def test_leaves_it_alone_when_jarvis_does_not_use_it(app):
    voice_studio.Keeper(settings(fallback_provider="local")).check()
    assert app.opened == 0 and app.pings == []


def test_leaves_it_alone_when_jarvis_is_muted(app):
    voice_studio.Keeper(settings(enabled=False)).check()
    assert app.opened == 0


def test_does_not_open_a_second_one(app):
    app.on = True
    voice_studio.Keeper(settings()).check()
    assert app.opened == 0


def test_checks_in_so_it_stays_on(app):
    app.on = True
    rounds(3, voice_studio.Keeper(settings()))
    # /health doesn't count as use in Voice Studio; listing voices does.
    assert app.pings == ["http://127.0.0.1:3900/elevenlabs/v1/voices"] * 3
    assert voice_studio.CHECK_SECONDS < 600  # it quits after 10 quiet minutes


def test_does_not_reopen_it_after_ethan_quits_it(app):
    keeper = voice_studio.Keeper(settings())
    keeper.check()
    app.on = True
    keeper.check()
    app.on = False
    rounds(3, keeper)
    assert app.opened == 1


def test_not_installed_is_reported_once_and_never_raises(app):
    app.installed = False
    said = []
    rounds(3, voice_studio.Keeper(settings(), say=said.append))
    assert len(said) == 1 and "Voice Studio" in said[0]


def test_never_opens_the_local_app_for_another_computers_address(app):
    voice_studio.Keeper(settings(voicestudio_url="http://192.168.1.20:3900/elevenlabs")).check()
    assert app.opened == 0


def test_a_broken_config_does_not_stop_the_checks(app):
    def broken():
        raise ValueError("typo in device.yaml")

    voice_studio.Keeper(broken).check()


def test_voice_loop_starts_the_checks(monkeypatch):
    started = []

    def no_audio():
        raise KeyboardInterrupt

    monkeypatch.setattr(voice, "keep_voice_studio_ready", lambda **kwargs: started.append(True))
    monkeypatch.setattr(voice, "use_spoken_confirmation", lambda: None)
    monkeypatch.setattr(voice, "make_console_safe", lambda: None)
    sd = SimpleNamespace(InputStream=lambda **kwargs: contextlib.nullcontext(None))
    monkeypatch.setattr(voice, "_require_audio_stack", lambda: (sd, None, SimpleNamespace(download_models=no_audio)))
    monkeypatch.setattr(voice, "Speaker", lambda: SimpleNamespace(provider_status="fake"))
    with contextlib.suppress(KeyboardInterrupt):
        voice.run_voice_loop("conversation")
    assert started == [True]
