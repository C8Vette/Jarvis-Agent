"""Answering only Ethan. A sound's loudness decides whose voice it is, so no model is needed."""
import contextlib
from types import SimpleNamespace

import numpy as np
import pytest

import core.voice as voice
import core.voice_id as voice_id
from core.assistant import AssistantSession, AssistantTurn
from core.speech import SpokenAudio
from tests.test_talk_over import Mic

ETHAN, UNSURE_VOICE, VIDEO = 1900, 1200, 1050  # scores 0.9, 0.2 and 0.05
QUIET = 10


def fake_embed(audio):
    loud = np.abs(audio[np.abs(audio) > 500])
    score = (float(np.median(loud)) - 1000) / 1000
    vector = np.zeros(256, np.float32)
    vector[0], vector[1] = score, np.sqrt(max(0.0, 1 - score**2))
    return vector


@pytest.fixture
def room(monkeypatch):
    r = SimpleNamespace(uploads=[], beeps=[], words="open Moodle", settings={"enabled": True})
    monkeypatch.setattr(voice_id, "embed", fake_embed)
    monkeypatch.setattr(voice_id, "model_present", lambda: True)
    monkeypatch.setattr(voice_id, "load_device_config", lambda: {"voice_id": r.settings})
    voice_id.enroll([np.full(32000, 2000, np.int16)] * 3)
    monkeypatch.setattr(voice, "transcribe_audio", lambda audio: r.uploads.append(audio) or r.words)
    monkeypatch.setattr(voice, "play_cue", lambda hz, ms, enabled=True: r.beeps.append(hz))
    monkeypatch.setattr(voice, "send_voice_state", lambda *args: None)
    r.gate = voice_id.VoiceGate()
    r.listen = lambda *runs, gate=r.gate: voice._listen_once(Mic(*runs), voice.VoiceSettings(), 100, None, gate)
    return r


def sound(level, seconds):
    return np.full(int(seconds * 16000), level, np.int16)


def seconds_of(audio, level):
    return np.count_nonzero(audio == level) / 16000


# ---- waking

def test_wake_from_ethan_confirms_him(room):
    assert room.gate.wake_allowed(sound(ETHAN, 0.6))
    assert room.gate.confirmed


def test_wake_from_someone_else_is_ignored_and_noted(room):
    assert not room.gate.wake_allowed(sound(VIDEO, 0.6))
    assert voice_id.status()["last_ignored"]["score"] == pytest.approx(0.05, abs=0.01)


@pytest.mark.parametrize("wake", [sound(UNSURE_VOICE, 0.6), sound(VIDEO, 0.3)])
def test_an_unsure_wake_is_let_in_but_not_confirmed(room, wake):
    assert room.gate.wake_allowed(wake)
    assert not room.gate.confirmed


# ---- requests

def test_ethan_is_heard(room):
    assert room.listen((ETHAN, 2.0), (QUIET, 5)) == "open Moodle"
    assert room.gate.confirmed
    assert room.beeps == [880, 660]


def test_someone_else_is_never_uploaded_and_gets_no_tone(room):
    assert room.listen((VIDEO, 2.0), (QUIET, 30)) == ""
    assert room.uploads == []
    assert room.beeps == [880]


def test_he_keeps_waiting_after_someone_else(room):
    assert room.listen((VIDEO, 3.0), (QUIET, 2.0), (ETHAN, 2.0), (QUIET, 5)) == "open Moodle"
    assert seconds_of(room.uploads[0], VIDEO) <= 0.5


def test_a_friend_who_scores_in_between_is_dropped_too(room):
    room.gate.wake_allowed(sound(ETHAN, 0.6))
    assert room.listen((UNSURE_VOICE, 2.5), (QUIET, 30)) == ""
    assert room.uploads == []


def test_a_short_request_is_judged_with_the_wake_word(room):
    room.gate.wake_allowed(np.concatenate([sound(ETHAN, 0.4), sound(QUIET, 0.2)]))
    assert not room.gate.confirmed
    assert room.listen((ETHAN, 0.36), (QUIET, 5)) == "open Moodle"
    assert room.gate.confirmed


def test_a_strangers_short_request_is_not_acted_on(room):
    room.gate.wake_allowed(sound(UNSURE_VOICE, 0.6))
    assert room.listen((UNSURE_VOICE, 0.36), (QUIET, 30)) in ("", voice.UNCLEAR)
    assert room.uploads == []


def test_a_short_yes_is_fine_once_he_is_confirmed(room):
    room.gate.wake_allowed(sound(ETHAN, 0.6))
    assert room.listen((ETHAN, 0.36), (QUIET, 5)) == "open Moodle"


# ---- more than one voice

def test_a_video_after_him_does_not_hold_it_open(room):
    assert room.listen((ETHAN, 3.0), (VIDEO, 60)) == "open Moodle"
    audio = room.uploads[0]
    assert seconds_of(audio, ETHAN) >= 2.9
    assert seconds_of(audio, VIDEO) <= 1.6


def test_a_video_before_him_is_cut_off(room):
    assert room.listen((VIDEO, 4.0), (ETHAN, 3.0), (QUIET, 5)) == "open Moodle"
    audio = room.uploads[0]
    assert seconds_of(audio, ETHAN) >= 2.9
    assert seconds_of(audio, VIDEO) <= 1.6


def test_endless_video_still_ends(room):
    mic = Mic((VIDEO, 120))
    assert voice._listen_once(mic, voice.VoiceSettings(), 100, None, room.gate) == ""
    assert room.uploads == []
    assert 120 - len(mic.audio) / 16000 <= 18


def test_someone_else_does_not_use_up_his_time(room):
    """Seven seconds of quiet in all, with a video in the middle: still inside the eight he gets."""
    assert room.listen((QUIET, 3.5), (VIDEO, 4.0), (QUIET, 3.0), (ETHAN, 2.0), (QUIET, 5)) == "open Moodle"


# ---- when voices aren't being checked

@pytest.mark.parametrize("case", ["no voiceprint", "guests", "off", "no model", "broken"])
def test_everyone_is_heard_exactly_as_before(room, monkeypatch, case):
    script = [(QUIET, 1.0), (VIDEO, 2.0), (QUIET, 1.0), (UNSURE_VOICE, 1.0), (QUIET, 5)]
    room.listen(*script, gate=None)
    if case == "no voiceprint":
        voice_id.forget()
    elif case == "guests":
        voice_id.start_guest_mode()
    elif case == "off":
        room.settings["enabled"] = False
    elif case == "no model":
        monkeypatch.setattr(voice_id, "model_present", lambda: False)
    else:
        monkeypatch.setattr(voice_id, "embed", lambda audio: 1 / 0)
    assert room.gate.wake_allowed(sound(VIDEO, 1.0))
    assert room.gate.allows_interruption(sound(VIDEO, 1.0))
    assert room.listen(*script) == "open Moodle"
    before, now = room.uploads
    assert np.array_equal(before, now)
    assert room.beeps == [880, 660, 880, 660]


# ---- interrupting

def test_only_he_can_interrupt(room):
    assert room.gate.allows_interruption(sound(ETHAN, 1.0))
    assert not room.gate.allows_interruption(sound(VIDEO, 1.0))
    assert not room.gate.allows_interruption(sound(UNSURE_VOICE, 1.0))


def conversation(room, monkeypatch, mic, replies, hear, mode="conversation"):
    requests, spoken = [], []

    class Playback:
        def __init__(self, audio):
            self.left = 60

        def start(self): ...

        @property
        def playing(self):
            self.left -= 1
            return self.left >= 0

        def stop(self):
            self.left = 0

    class Speaker:
        last_error = ""

        def prepare(self, text):
            spoken.append(text)
            return SpokenAudio(np.ones(16000, np.int16))

    def process(self, text):
        requests.append(text)
        self.turns.append(AssistantTurn(text, replies.pop(0), self.mode.name, "voice"))
        return self.turns[-1].response

    monkeypatch.setattr(voice, "Playback", Playback)
    monkeypatch.setattr(voice, "Speaker", Speaker)
    monkeypatch.setattr(voice.local_speech, "hear", hear)
    monkeypatch.setattr(voice, "interrupting_enabled", lambda: True)
    monkeypatch.setattr(AssistantSession, "process_text", process)
    settings = voice.VoiceSettings()
    ears = voice.Ears(mic, settings, 100, lambda frame: False, gate=room.gate)
    voice._run_conversation_session(mic, settings, 100, Speaker(), mode_name=mode, ears=ears)
    return requests, spoken


def test_a_video_talking_over_him_does_not_stop_him(room, monkeypatch):
    mic = Mic((ETHAN, 2.0), (QUIET, 3.1), (VIDEO, 4.0), (QUIET, 60))
    requests, spoken = conversation(room, monkeypatch, mic, ["A long answer, sir."], lambda audio: "and now the weather")
    assert requests == ["open Moodle"] and len(spoken) == 1


def test_wait_from_someone_else_goes_nowhere(room, monkeypatch):
    mic = Mic((ETHAN, 2.0), (QUIET, 3.1), (VIDEO, 0.4), (QUIET, 0.5), (VIDEO, 4.0), (QUIET, 60))
    requests, spoken = conversation(room, monkeypatch, mic, ["A long answer, sir."], lambda audio: "wait")
    assert requests == ["open Moodle"] and len(spoken) == 1


def test_he_asks_once_when_he_cannot_tell(room, monkeypatch):
    room.gate.wake_allowed(sound(QUIET, 0.6))
    mic = Mic(*[(ETHAN, 0.24), (QUIET, 6.0)] * 6)
    requests, spoken = conversation(room, monkeypatch, mic, [], lambda audio: "", mode="command")
    assert requests == [""] or requests == []
    assert len(spoken) == 1


def test_the_request_being_handled_is_known_and_then_forgotten(room, monkeypatch):
    seen = []
    monkeypatch.setattr(AssistantSession, "process_text", lambda self, text: seen.append(voice_id.current_is_owner()) or "Done.")
    session = SimpleNamespace(process_text=lambda text: seen.append(voice_id._current_clip is not None) or "Done.", should_speak=False)
    room.listen((ETHAN, 2.0), (QUIET, 5))
    voice._handle_command(session, None, "open moodle")
    assert seen == [True]
    assert voice_id._current_clip is None


def test_push_to_talk_is_never_checked(room):
    room.listen((VIDEO, 2.0), (QUIET, 5), gate=None)
    assert voice_id._current_clip is None
    assert len(room.uploads) == 1


# ---- the wake-word loop itself

def wake_loop(room, monkeypatch, *runs, sessions=1):
    """Run the real loop over this sound. The wake word "is heard" 0.6 s into each loud stretch."""
    started, logged = [], []

    class Script(Mic):
        def read(self, frames):
            if not len(self.audio):
                raise KeyboardInterrupt  # ends the loop
            return super().read(frames)

    class Model:
        def __init__(self, **kwargs):
            self.loud = 0

        def reset(self):
            self.loud = 0

        def predict(self, frame):
            self.loud = self.loud + 1 if np.abs(frame).max() > 500 else 0
            return {"hey jarvis": 0.95 if self.loud == 8 else 0.0}

    def session(stream, settings, threshold, speaker, mode_name=None, ears=None):
        started.append(ears.gate)
        return speaker

    parts = (SimpleNamespace(), Model, SimpleNamespace(download_models=lambda: None))
    monkeypatch.setattr(voice, "open_microphone", lambda sd, blocksize: contextlib.nullcontext(Script(*runs)))
    monkeypatch.setattr(voice, "_require_audio_stack", lambda: parts)
    monkeypatch.setattr(voice, "use_spoken_confirmation", lambda: None)
    monkeypatch.setattr(voice, "make_console_safe", lambda: None)
    monkeypatch.setattr(voice, "Speaker", lambda: SimpleNamespace(provider_status="fake"))
    monkeypatch.setattr(voice, "_run_conversation_session", session)
    monkeypatch.setattr(voice.VoiceSettings, "from_config", classmethod(lambda cls: cls()))
    monkeypatch.setattr(voice.console, "print", lambda *args, **kwargs: logged.append(str(args)))
    voice.run_voice_loop("conversation")
    return started, "\n".join(logged)


def test_someone_elses_hey_jarvis_does_not_wake_him(room, monkeypatch):
    started, log = wake_loop(room, monkeypatch, (QUIET, 3), (VIDEO, 0.8), (QUIET, 3))
    assert started == []
    assert "0.05" in log


def test_ethan_wakes_him_right_after_someone_else_tried(room, monkeypatch):
    started, log = wake_loop(room, monkeypatch, (QUIET, 3), (VIDEO, 0.8), (QUIET, 2.2), (ETHAN, 0.8), (QUIET, 1))
    assert [gate.confirmed for gate in started] == [True]
    assert "0.90" in log


def test_starting_the_loop_ends_guest_mode(room, monkeypatch):
    voice_id.start_guest_mode()
    wake_loop(room, monkeypatch, (QUIET, 3))
    assert not voice_id.guest_mode()


# ---- words too short to judge

def test_ethan_can_answer_after_a_friend_has_been_talking(room):
    room.gate.wake_allowed(sound(ETHAN, 0.6))
    assert room.listen((VIDEO, 2.0), *[(QUIET, 2.0), (ETHAN, 0.36)] * 3, (QUIET, 5)) == "open Moodle"


def test_a_friends_short_sounds_do_not_hold_it_open(room):
    mic = Mic((ETHAN, 2.0), *[(QUIET, 2.0), (VIDEO, 0.36)] * 20)
    assert voice._listen_once(mic, voice.VoiceSettings(), 100, None, room.gate) == "open Moodle"
    assert len(room.uploads[0]) / 16000 <= 7
