"""Voice Studio (on this PC) as the backup voice when ElevenLabs can't speak."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

import core.control_center as control_center
import core.router as router
import core.speech as speech
import skills.settings as settings_skill
from core.speech import Speaker, TTSSettings

PCM = b"\x01\x00" * 1600


class FakeVoiceStudio(BaseHTTPRequestHandler):
    def _send(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        voices = [{"voice_id": "default", "name": "Default"}] + self.server.voices
        self._send(200, json.dumps({"voices": voices}).encode(), "application/json")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.spoken.append((self.path, body["text"], dict(self.headers)))
        self._send(self.server.status, PCM if self.server.status == 200 else b"{}", "audio/pcm")

    def log_message(self, *args):
        pass


@pytest.fixture
def studio():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeVoiceStudio)
    server.voices = [{"voice_id": "v123", "name": "Jarvis"}, {"voice_id": "v9", "name": "Alfred"}]
    server.spoken, server.status = [], 200
    server.url = f"http://127.0.0.1:{server.server_port}/elevenlabs"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def played(monkeypatch):
    """What each voice said, without making a sound."""
    log = []
    plain = speech.SpokenAudio.from_pcm(b"\x07\x00")

    def play(audio):
        if audio is not plain:
            log.append(("audio", audio.samples.tobytes()))

    monkeypatch.setattr(speech, "play_audio", play)
    monkeypatch.setattr(speech.LocalPyttsx3Provider, "available", lambda self: True)
    monkeypatch.setattr(speech.LocalPyttsx3Provider, "synthesize", lambda self, text: log.append(("plain", text)) or plain)
    return log


def backup(studio, **changes):
    """ElevenLabs first (it has no key in tests, so it can't speak), Voice Studio second."""
    options = dict(provider="elevenlabs", fallback_provider="voicestudio", voicestudio_url=studio.url)
    return Speaker(TTSSettings(**{**options, **changes}))


def test_voice_studio_speaks_when_elevenlabs_cannot(studio, played, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    speaker = backup(studio)
    assert speaker.say("Good evening, sir.")
    assert speaker.last_provider_used == "voicestudio"
    path, text, _ = studio.spoken[0]
    assert path == "/elevenlabs/v1/text-to-speech/v123?output_format=pcm_16000"
    assert text == "Good evening, sir."
    assert played == [("audio", PCM)]


def test_a_withdrawn_elevenlabs_voice_moves_on_to_voice_studio(studio, played, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    real_post = httpx.post

    def post(url, **kwargs):
        if "api.elevenlabs.io" in url:
            return httpx.Response(404, text='{"detail":{"status":"voice_not_found"}}', request=httpx.Request("POST", url))
        return real_post(url, **kwargs)

    monkeypatch.setattr(speech.httpx, "post", post)
    speaker = backup(studio, elevenlabs_voice_id="gone")
    assert speaker.say("Good evening, sir.")
    assert speaker.last_provider_used == "voicestudio"
    assert "voice_not_found" in speaker.last_error  # still reported in the log


def test_elevenlabs_key_is_never_sent_to_voice_studio(studio, played, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    speaker = Speaker(TTSSettings(provider="voicestudio", voicestudio_url=studio.url))
    assert speaker.say("hello")
    assert "test-key-not-real" not in str(studio.spoken)


def test_plain_voice_is_the_last_resort_when_voice_studio_is_closed(played, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    speaker = Speaker(
        TTSSettings(provider="elevenlabs", fallback_provider="voicestudio", voicestudio_url="http://127.0.0.1:9/elevenlabs")
    )
    assert speaker.say("Still here, sir.")
    assert played == [("plain", "Still here, sir.")]
    assert "voicestudio" in speaker.last_error


def test_plain_voice_when_voice_studio_fails_to_speak(studio, played, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    studio.status = 500
    assert backup(studio).say("Still here, sir.")
    assert played == [("plain", "Still here, sir.")]


def test_uses_the_configured_voice_by_name(studio, played):
    speaker = Speaker(TTSSettings(provider="voicestudio", voicestudio_url=studio.url, voicestudio_voice="alfred"))
    assert speaker.say("hello")
    assert "/v9?" in studio.spoken[0][0]


def test_missing_voice_is_explained(studio, played):
    studio.voices = []
    speaker = Speaker(TTSSettings(provider="voicestudio", fallback_provider="none", voicestudio_url=studio.url))
    assert not speaker.say("hello")
    assert 'no voice called "Jarvis"' in speaker.last_error


def test_no_last_resort_when_the_fallback_is_off(played, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert not Speaker(TTSSettings(provider="elevenlabs", fallback_provider="none")).say("hello")
    assert played == []


def test_settings_come_from_the_config(monkeypatch):
    config = {"tts": {"voicestudio": {"url": "http://127.0.0.1:4000/elevenlabs", "voice": "Alfred"}}}
    monkeypatch.setattr(speech, "load_device_config", lambda: config)
    settings = TTSSettings.from_config()
    assert (settings.voicestudio_url, settings.voicestudio_voice) == ("http://127.0.0.1:4000/elevenlabs", "Alfred")


@pytest.mark.parametrize("name", ["voice studio", "VoiceStudio"])
def test_can_switch_to_voice_studio_by_name(monkeypatch, name):
    saved = {}
    monkeypatch.setattr(settings_skill, "load_device_config", lambda: {"tts": {}})
    monkeypatch.setattr(settings_skill, "save_device_config", saved.update)
    settings_skill.set_tts_provider(name)
    assert saved["tts"]["provider"] == "voicestudio"


def test_keyword_path_knows_voice_studio(monkeypatch):
    calls = []
    monkeypatch.setattr(router, "_dispatch_action", lambda action, target, command, confirmed=False: calls.append((action, target)) or "ok")
    router._local_route("use voice studio", "use voice studio")
    assert calls == [("set_tts_provider", "voicestudio")]


def test_control_center_offers_voice_studio_and_keeps_its_settings():
    page = (control_center.ROOT / "ui" / "control_center" / "index.html").read_text(encoding="utf-8")
    assert page.count('<option value="voicestudio">') == 2  # main voice and fallback
