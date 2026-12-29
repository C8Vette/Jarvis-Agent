"""Knowing Ethan's voice. The model is a stand-in: a clip's loudness decides whose voice it is."""
import json
from datetime import datetime, timedelta

import numpy as np
import pytest

import core.voice_id as voice_id
from core.voice_id import OTHER, OWNER, UNSURE

OWNER_PRINT = np.eye(256, dtype=np.float32)[0]


def clip(score, seconds=2.0):
    """Speech that will score `score` against Ethan's voiceprint."""
    return np.full(int(seconds * 16000), int(1000 + score * 1000), np.int16)


def fake_embed(audio):
    score = (float(np.abs(audio).max()) - 1000) / 1000
    vector = np.zeros(256, np.float32)
    vector[0], vector[1] = score, np.sqrt(max(0.0, 1 - score**2))
    return vector


@pytest.fixture(autouse=True)
def model(monkeypatch):
    settings = {"enabled": True, "threshold": 0.3, "wake_cutoff": 0.15}
    monkeypatch.setattr(voice_id, "embed", fake_embed)
    monkeypatch.setattr(voice_id, "model_present", lambda: True)
    monkeypatch.setattr(voice_id, "load_device_config", lambda: {"voice_id": settings})
    return settings


@pytest.fixture
def known():
    assert voice_id.enroll([clip(1.0)] * 3)


def test_the_tests_never_touch_the_real_voiceprint():
    assert "jarvis-agent" not in str(voice_id.DIR)


def test_three_answers(known):
    assert voice_id.check(clip(0.5)).verdict == OWNER
    assert voice_id.check(clip(0.2)).verdict == OTHER
    assert voice_id.check(clip(0.5, seconds=0.4)).verdict == UNSURE
    assert voice_id.check(clip(0.5)).score == pytest.approx(0.5, abs=0.01)


def test_a_lower_cutoff_leaves_room_for_doubt(known):
    assert voice_id.check(clip(0.2), cutoff=0.15).verdict == UNSURE
    assert voice_id.check(clip(0.1), cutoff=0.15).verdict == OTHER
    assert voice_id.check(clip(0.5), cutoff=0.15).verdict == OWNER


def test_a_short_clip_can_confirm_him_but_rarely_rules_him_out(known):
    """Between 0.5 and 0.8 s a match can be trusted, but a poor score can still be him."""
    assert voice_id.check(clip(0.5, seconds=0.6)).verdict == OWNER
    assert voice_id.check(clip(0.2, seconds=0.6)).verdict == UNSURE
    assert voice_id.check(clip(0.1, seconds=0.6)).verdict == OTHER


def test_quiet_around_a_word_is_not_speech(known):
    audio = np.concatenate([np.zeros(16000, np.int16), clip(0.5, 0.4), np.zeros(16000, np.int16)])
    assert voice_id.speech_seconds(audio) == pytest.approx(0.4, abs=0.05)
    assert voice_id.check(audio).verdict == UNSURE


def test_a_broken_model_cannot_tell(known, monkeypatch):
    def broken(audio):
        raise RuntimeError("no such model")

    monkeypatch.setattr(voice_id, "embed", broken)
    result = voice_id.check(clip(0.5))
    assert (result.verdict, result.broken) == (UNSURE, True)


def test_when_he_checks_voices(known, model, monkeypatch):
    assert voice_id.checking()
    model["enabled"] = False
    assert not voice_id.checking()
    model["enabled"] = True
    voice_id.start_guest_mode()
    assert not voice_id.checking()
    voice_id.end_guest_mode()
    monkeypatch.setattr(voice_id, "model_present", lambda: False)
    assert not voice_id.checking()


def test_no_voiceprint_means_no_checking():
    assert not voice_id.has_voiceprint()
    assert not voice_id.checking()


@pytest.mark.parametrize("damage", [b"", b"not a voiceprint", b"\x93NUMPY broken"])
def test_corrupt_files_never_make_him_deaf(known, damage):
    voice_id.PRINT().write_bytes(damage)
    voice_id.GUEST().write_bytes(damage)
    voice_id.LEARNED().write_bytes(damage)
    assert not voice_id.has_voiceprint()
    assert not voice_id.checking()
    assert not voice_id.guest_mode()
    assert voice_id.check(clip(0.5)).verdict == UNSURE
    assert voice_id.status()["learned"] is False


def test_learning_never_raises_the_bar(known):
    assert voice_id.threshold() == pytest.approx(0.3)


def test_learning_lowers_the_bar_a_little_when_his_own_clips_vary(monkeypatch):
    prints = iter(np.eye(3, 256, dtype=np.float32) * 0.83 + 0.0345)  # alike, but only just
    vectors = []
    for vector in prints:
        vectors.append(vector / np.linalg.norm(vector))
    monkeypatch.setattr(voice_id, "_own_scores", lambda embedded: [0.33, 0.4, 0.5])
    monkeypatch.setattr(voice_id, "embed", lambda audio, left=iter(vectors): next(left))
    assert voice_id.enroll([clip(1.0)] * 3)
    assert voice_id.threshold() == pytest.approx(0.28)


@pytest.mark.parametrize("lowest, expected", [(0.2, 0.25), (0.9, 0.3)])
def test_the_bar_stays_in_range(monkeypatch, lowest, expected):
    monkeypatch.setattr(voice_id, "_own_scores", lambda embedded: [lowest, 0.9, 0.9])
    assert voice_id.enroll([clip(1.0)] * 3)
    assert voice_id.threshold() == pytest.approx(expected)


def test_a_lower_setting_still_counts_after_learning(known, model):
    model["threshold"] = 0.2
    assert voice_id.threshold() == pytest.approx(0.2)


def test_clips_that_do_not_sound_alike_are_refused(known, monkeypatch):
    before = voice_id.PRINT().read_bytes()
    monkeypatch.setattr(voice_id, "_own_scores", lambda embedded: [0.1, 0.5, 0.5])
    assert not voice_id.enroll([clip(0.9)] * 3)
    assert voice_id.PRINT().read_bytes() == before


def test_own_scores_compare_each_clip_with_the_others():
    a, b = np.eye(2, 256, dtype=np.float32)
    assert voice_id._own_scores([a, a, a]) == pytest.approx([1, 1, 1])
    assert min(voice_id._own_scores([a, a, b])) == pytest.approx(0)


def test_no_recording_is_kept(known):
    kept = {path.name: path.stat().st_size for path in voice_id.DIR.iterdir()}
    assert set(kept) == {"owner.npy", "voice.json"}
    assert kept["owner.npy"] < 3000


def test_forgetting(known):
    assert voice_id.forget()
    assert not voice_id.has_voiceprint()
    assert not voice_id.forget()
    assert not list(voice_id.DIR.iterdir())


def test_guest_mode_ends_by_itself(monkeypatch):
    now = datetime(2026, 12, 29, 20, 0)
    monkeypatch.setattr(voice_id, "_now", lambda: now)
    voice_id.start_guest_mode()
    now += timedelta(hours=3, minutes=59)
    assert voice_id.guest_mode()
    now += timedelta(minutes=2)
    assert not voice_id.guest_mode()


def test_guest_mode_far_in_the_future_is_not_believed():
    voice_id.DIR.mkdir(parents=True, exist_ok=True)
    voice_id.GUEST().write_text(json.dumps({"until": "2099-01-01T00:00:00"}))
    assert not voice_id.guest_mode()


def test_only_ethan(known, model):
    assert voice_id.current_is_owner()  # typed, or the Control Center
    voice_id.set_current_clip(clip(0.5))
    assert voice_id.current_is_owner()
    voice_id.set_current_clip(clip(0.2))
    assert not voice_id.current_is_owner()
    voice_id.set_current_clip(clip(0.5, seconds=0.4))
    assert not voice_id.current_is_owner()


def test_only_ethan_holds_in_guest_mode_when_off_and_when_broken(known, model, monkeypatch):
    voice_id.set_current_clip(clip(0.2))
    voice_id.start_guest_mode()
    assert not voice_id.current_is_owner()
    model["enabled"] = False
    assert not voice_id.current_is_owner()
    monkeypatch.setattr(voice_id, "embed", lambda audio: 1 / 0)
    voice_id.set_current_clip(clip(0.5))
    assert not voice_id.current_is_owner()


def test_anyone_may_teach_him_first():
    voice_id.set_current_clip(clip(0.2))
    assert voice_id.current_is_owner()


def test_status_for_the_control_center(known):
    voice_id.note_ignored(0.12)
    voice_id.start_guest_mode()
    status = voice_id.status()
    assert status["learned"] and status["learned_at"]
    assert status["enabled"] and status["guest_mode"] and status["guest_until"]
    assert status["model_present"]
    assert status["threshold"] == pytest.approx(0.3)
    assert status["last_ignored"]["score"] == pytest.approx(0.12)


def test_a_broken_setting_uses_the_default(known, model):
    model["threshold"] = "loud"
    assert voice_id.threshold() == pytest.approx(0.3)


def test_fbank_shape():
    assert voice_id.fbank(np.random.default_rng(0).normal(0, 1000, 16000).astype(np.int16)).shape == (98, 80)


def test_a_download_with_the_wrong_fingerprint_is_refused(monkeypatch):
    class Response:
        content = b"not the model"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(voice_id.httpx, "get", lambda *a, **k: Response())
    with pytest.raises(RuntimeError, match="fingerprint"):
        voice_id.download()
    assert not voice_id.MODEL.exists()
