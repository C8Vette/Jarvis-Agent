"""Voice ID, guest mode and interrupting in the Control Center: the way back in if his voice changes."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

import core.control_center as cc
import core.voice_id as voice_id


@pytest.fixture
def post():
    server = ThreadingHTTPServer(("127.0.0.1", 0), cc._handler("tok"))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(path, body, token="tok"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}",
            data=json.dumps(body).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "X-Jarvis-Control-Token": token},
        )
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    yield send
    server.shutdown()


@pytest.fixture
def learned(monkeypatch):
    monkeypatch.setattr(voice_id, "embed", lambda audio: np.eye(256, dtype=np.float32)[0])
    assert voice_id.enroll([np.full(16000, 1000, np.int16)] * 3)


def test_guest_mode_from_the_page(post, learned):
    code, reply = post("/api/voice-id", {"action": "guest_on"})
    assert code == 200 and reply["voice_id"]["guest_mode"] and voice_id.guest_mode()
    code, reply = post("/api/voice-id", {"action": "guest_off"})
    assert code == 200 and not reply["voice_id"]["guest_mode"] and not voice_id.guest_mode()


def test_forgetting_from_the_page(post, learned):
    code, reply = post("/api/voice-id", {"action": "forget"})
    assert code == 200 and not reply["voice_id"]["learned"] and not voice_id.has_voiceprint()


def test_the_token_is_needed(post, learned):
    assert post("/api/voice-id", {"action": "forget"}, token="wrong")[0] == 403
    assert voice_id.has_voiceprint()


@pytest.mark.parametrize("body", [{}, {"action": "explode"}, {"action": ["forget"]}])
def test_an_unknown_action_is_refused(post, learned, body):
    assert post("/api/voice-id", body)[0] == 400
    assert voice_id.has_voiceprint()


def test_the_switches_are_saved(post, monkeypatch):
    saved = {}
    current = {"voice_id": {"enabled": True, "threshold": 0.3}, "interrupt": {"enabled": True}, "tts": {"enabled": True}}
    monkeypatch.setattr(cc, "load_device_config", lambda: current)
    monkeypatch.setattr(cc, "save_device_config", saved.update)
    code, _ = post("/api/device", {"voice_id": {"enabled": False, "nonsense": 1}, "interrupt": {"enabled": False}})
    assert code == 200
    assert saved["voice_id"] == {"enabled": False, "threshold": 0.3}
    assert saved["interrupt"] == {"enabled": False}
    assert saved["tts"] == {"enabled": True}


@pytest.mark.parametrize("bad", ["loud", None, float("nan"), 7])
def test_a_bad_number_is_refused(post, monkeypatch, bad):
    saved = []
    monkeypatch.setattr(cc, "load_device_config", dict)
    monkeypatch.setattr(cc, "save_device_config", saved.append)
    assert post("/api/device", {"voice_id": {"threshold": bad}})[0] == 400
    assert saved == []


def test_a_nonsense_threshold_in_the_file_uses_the_default(monkeypatch):
    monkeypatch.setattr(voice_id, "load_device_config", lambda: {"voice_id": {"threshold": float("nan")}})
    assert voice_id.threshold() == pytest.approx(0.3)


def test_the_page_shows_it_all():
    page = (cc.UI_ROOT / "index.html").read_text(encoding="utf-8")
    for part in ("interruptEnabled", "voiceIdEnabled", "guestMode", "voiceIdStatus", "forgetVoice", "Hey Jarvis, learn my voice"):
        assert part in page
    assert '"voice_id": voice_id.status()' in (cc.ROOT / "core" / "control_center.py").read_text(encoding="utf-8")
