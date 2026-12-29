"""Talking over Jarvis: he stops, and what was said becomes the next request."""
from types import SimpleNamespace

import numpy as np
import pytest

import core.assistant as assistant
import core.chat as chat
import core.voice as voice
from core.assistant import AssistantSession, AssistantTurn
from core.interrupt import Interruption
from core.speech import SpokenAudio

FRAME = 1280


class Mic:
    """Plays a script of (loudness, seconds) as the room's sound."""

    def __init__(self, *runs):
        self.audio = np.concatenate([np.full(int(s * 16000), level, np.int16) for level, s in runs] or [np.zeros(0, np.int16)])
        self.cleared = 0
        self.late = 0  # samples that have arrived but haven't been read, because he was busy checking

    @property
    def waiting_seconds(self):
        return self.late / 16000

    def read(self, frames):
        self.late = max(0, self.late - frames)
        chunk, self.audio = self.audio[:frames], self.audio[frames:]
        chunk = np.concatenate([chunk, np.zeros(frames - len(chunk), np.int16)])
        return chunk.reshape(-1, 1), False

    def clear(self):
        self.cleared += 1
        self.audio, self.late = self.audio[self.late :], 0

    def push_back(self, audio):
        self.audio = np.concatenate([audio, self.audio])
        self.late += len(audio)


@pytest.fixture
def stage(monkeypatch):
    """Everything around the voice loop: his replies, what he hears, beeps and playback."""
    s = SimpleNamespace(replies=[], heard=[], requests=[], uploads=[], beeps=[], spoken=[], stopped=[], states=[], words="", enabled=True)

    class FakePlayback:
        def __init__(self, audio):
            self.left = round(audio.seconds / 0.08)

        def start(self):
            pass

        @property
        def playing(self):
            self.left -= 1
            return self.left >= 0

        def stop(self):
            if self.left > 0:
                s.stopped.append(True)
            self.left = 0

        def wait(self):
            self.left = 0

    class FakeSpeaker:
        last_error = ""

        def prepare(self, text):
            s.spoken.append(text)
            return SpokenAudio(np.ones(16000 * 5, np.int16))

    def process(self, text):
        s.requests.append(text)
        turn = AssistantTurn(text, s.replies.pop(0), self.mode.name, "voice")
        self.turns.append(turn)
        return turn.response

    def transcribe(audio):
        s.uploads.append(audio)
        return s.heard.pop(0) if s.heard else ""

    monkeypatch.setattr(voice, "Playback", FakePlayback)
    monkeypatch.setattr(voice, "Speaker", FakeSpeaker)
    monkeypatch.setattr(voice, "transcribe_audio", transcribe)
    monkeypatch.setattr(voice, "play_cue", lambda hz, ms, enabled=True: s.beeps.append(hz))
    monkeypatch.setattr(voice, "send_voice_state", lambda state, text="": s.states.append(state))
    monkeypatch.setattr(voice.local_speech, "hear", lambda audio: s.words)
    monkeypatch.setattr(voice, "interrupting_enabled", lambda: s.enabled)
    monkeypatch.setattr(AssistantSession, "process_text", process)

    def run(mic, mode="conversation", wake_at=None):
        frames = {"n": 0}

        def wake(frame):
            frames["n"] += 1
            return frames["n"] == wake_at

        settings = voice.VoiceSettings()
        s.ears = voice.Ears(mic, settings, 100, wake)
        voice._run_conversation_session(mic, settings, 100, FakeSpeaker(), mode_name=mode, ears=s.ears)

    s.run = run
    return s


LISTEN, DONE = 880, 660
ASK = [(1000, 2.0), (0, 3.1)]  # a request, then the pause that ends it


def test_a_longer_interruption_becomes_the_next_request(stage):
    stage.heard = ["what's on today", "what about tomorrow"]
    stage.replies = ["You have three tasks, sir.", "Nothing tomorrow, sir."]
    stage.words = "what about tomorrow"
    stage.run(Mic(*ASK, (0, 1.0), (2000, 3.0), (0, 40)))
    assert stage.requests == ["what's on today", "what about tomorrow"]
    assert stage.stopped == [True]
    assert np.count_nonzero(stage.uploads[1] == 2000) >= 2.9 * 16000  # from where he started, not from where Jarvis noticed
    assert stage.beeps.count(LISTEN) == 2  # the first request, and after the last reply: none over his words


def test_hey_jarvis_keeps_the_request_in_the_same_breath(stage):
    stage.heard = ["what's on today", "what about tomorrow"]
    stage.replies = ["You have three tasks, sir.", "Nothing tomorrow, sir."]
    stage.run(Mic(*ASK, (2000, 3.0), (0, 40)), wake_at=8)
    assert stage.requests[1] == "what about tomorrow"
    assert stage.beeps.count(LISTEN) == 2


def test_hey_jarvis_then_a_pause_plays_the_tone(stage):
    stage.heard = ["what's on today", "what about tomorrow"]
    stage.replies = ["You have three tasks, sir.", "Nothing tomorrow, sir."]
    stage.run(Mic(*ASK, (2000, 0.64), (0, 2.0), (2000, 2.0), (0, 40)), wake_at=8)
    assert stage.requests[1] == "what about tomorrow"
    assert stage.beeps.count(LISTEN) == 3


def test_wait_listens_without_a_tone(stage):
    stage.heard = ["what's on today", "make that Monday"]
    stage.replies = ["You have three tasks, sir.", "Monday it is, sir."]
    stage.words = "wait"
    stage.run(Mic(*ASK, (0, 1.0), (2000, 0.4), (0, 2.0), (2000, 2.0), (0, 40)))
    assert stage.requests[1] == "make that Monday"
    assert stage.beeps.count(LISTEN) == 2


def test_wait_then_nothing_goes_quiet(stage):
    stage.heard, stage.replies, stage.words = ["what's on today"], ["You have three tasks, sir."], "wait"
    stage.run(Mic(*ASK, (2000, 0.4), (0, 40)))
    assert stage.requests == ["what's on today"]
    assert stage.beeps.count(LISTEN) == 1


def test_stop_ends_it_with_nothing_more_said(stage):
    stage.heard, stage.replies, stage.words = ["what's on today", "again"], ["You have three tasks, sir.", "x"], "stop"
    stage.run(Mic(*ASK, (2000, 0.4), (0, 40)))
    assert stage.requests == ["what's on today"]
    assert stage.spoken == ["You have three tasks, sir."]
    assert stage.states[-1] == "idle"


def test_a_longer_stop_phrase_ends_it_too(stage):
    stage.heard = ["what's on today", "Jarvis, you can stop listening now"]
    stage.replies, stage.words = ["You have three tasks, sir.", "x"], "you can go on and listen now"
    stage.run(Mic(*ASK, (2000, 2.0), (0, 40)))
    assert stage.spoken == ["You have three tasks, sir."]


@pytest.mark.parametrize("second", ["so then Loki goes back in time", ""])
def test_not_for_him_stays_quiet(stage, second):
    stage.heard = ["what's on today", second, "again"]
    stage.replies, stage.words = ["You have three tasks, sir.", chat.IGNORE, "x"], "so then Loki goes back"
    stage.run(Mic(*ASK, (2000, 2.0), (0, 3.1), *ASK))
    assert stage.spoken == ["You have three tasks, sir."]
    assert "again" not in stage.requests


def test_interruption_gets_a_turn_in_command_mode(stage):
    stage.heard = ["what's on today", "what about tomorrow", "no more"]
    stage.replies, stage.words = ["Three tasks, sir.", "Nothing, sir.", "x"], "what about tomorrow"
    stage.run(Mic(*ASK, (2000, 3.0), (0, 40)), mode="command")
    assert stage.requests == ["what's on today", "what about tomorrow"]


def test_interruption_gets_a_turn_at_the_limit(stage):
    stage.heard = [f"request {i}" for i in range(20)]
    stage.replies = ["A long answer, sir."] * 20
    quiet_reply = [(0, 5.0)]
    stage.words = "what about tomorrow"
    stage.run(Mic(*(ASK + quiet_reply) * 7, *ASK, (2000, 3.0), (0, 60)))
    assert len(stage.requests) == 9


def test_words_as_he_finishes_are_kept(stage):
    stage.heard = ["what's on today", "open Moodle please"]
    stage.replies, stage.words = ["Three tasks, sir.", "Done, sir."], "open"
    stage.run(Mic(*ASK, (0, 4.6), (2000, 2.0), (0, 40)))
    assert stage.requests == ["what's on today", "open Moodle please"]
    assert np.count_nonzero(stage.uploads[1] == 2000) == 2.0 * 16000


def test_old_sound_is_cleared_when_he_speaks_and_when_he_finishes(stage):
    stage.heard, stage.replies = ["what's on today"], ["Three tasks, sir."]
    mic = Mic(*ASK, (0, 40))
    stage.run(mic)
    assert mic.cleared == 1


@pytest.mark.parametrize("started", [4.6, 4.92])
def test_nothing_is_lost_while_he_checks_a_word_as_he_finishes(stage, monkeypatch, started):
    """Each check takes a while, and what's said meanwhile waits in the queue."""
    stage.heard = ["what's on today", "open Moodle please"]
    stage.replies = ["Three tasks, sir.", "Done, sir."]
    mic = Mic(*ASK, (0, started - 0.96), (2000, 0.48), (0, 0.48), (2000, 2.4), (0, 40))

    def slow_check(audio):
        mic.late = int(0.4 * 16000)
        return ""

    monkeypatch.setattr(voice.local_speech, "hear", slow_check)
    stage.run(mic)
    assert stage.requests == ["what's on today", "open Moodle please"]
    assert np.count_nonzero(stage.uploads[1] == 2000) >= int(2.4 * 16000)


def test_interrupting_can_be_switched_off(stage):
    stage.enabled = False
    stage.heard, stage.replies, stage.words = ["what's on today"], ["Three tasks, sir."], "stop"
    stage.run(Mic(*ASK, (0, 60)))
    assert stage.stopped == []
    assert stage.ears.interruption is None


def test_the_orb_listens_as_soon_as_he_stops(stage):
    stage.heard, stage.replies, stage.words = ["hi", "x"], ["Hello, sir.", "y"], "what about tomorrow"
    stage.run(Mic(*ASK, (2000, 3.0), (0, 40)))
    after = stage.states[stage.states.index("speaking") + 1]
    assert after == "listening"


def test_ai_is_told_he_was_cut_off():
    turns = [AssistantTurn("a", "First.", "conversation", "voice", interrupted=True), AssistantTurn("b", "Second.", "conversation", "voice")]
    messages = chat.history_messages(turns)
    assert messages[1:3] == [
        {"role": "assistant", "content": "First."},
        {"role": "system", "content": "He interrupted you before you finished saying that."},
    ]
    assert messages[-1] == {"role": "assistant", "content": "Second."}


def test_the_turn_is_marked(stage):
    stage.heard, stage.replies, stage.words = ["hi"], ["Hello, sir."], "stop"
    turns = []
    original = voice.AssistantSession

    def session(*args, **kwargs):
        made = original(*args, **kwargs)
        turns.append(made)
        return made

    voice.AssistantSession, before = session, voice.AssistantSession
    try:
        stage.run(Mic(*ASK, (2000, 0.4), (0, 40)))
    finally:
        voice.AssistantSession = before
    assert turns[0].turns[0].interrupted
