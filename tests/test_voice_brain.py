"""Voice loop: a question keeps the mic open for one answer, in command mode too."""
import pytest

import core.voice as voice
from core.assistant import AssistantTurn
from core.modes import load_mode_settings


class FakeSession:
    replies: list[str] = []

    def __init__(self, mode_name=None, source="voice"):
        self.mode = load_mode_settings(mode_name)
        self.source = source
        self.turns = []

    def is_stop_phrase(self, text):
        return False


@pytest.fixture
def run_session(monkeypatch):
    def run(mode_name, heard, replies):
        heard = iter(heard)
        replies = iter(replies)
        handled = []

        def handle(session, speaker, command):
            handled.append(command)
            session.turns.append(AssistantTurn(command, next(replies), session.mode.name, "voice"))
            return speaker

        monkeypatch.setattr(voice, "AssistantSession", FakeSession)
        monkeypatch.setattr(voice, "_listen_once", lambda *args: next(heard, ""))
        monkeypatch.setattr(voice, "_handle_command", handle)
        monkeypatch.setattr(voice, "send_voice_state", lambda *args, **kwargs: None)
        voice._run_conversation_session(None, None, 0, object(), mode_name=mode_name)
        return handled

    return run


def test_question_keeps_mic_open_in_command_mode(run_session):
    handled = run_session("command", ["I'm waiting on my grades", "yeah", "something else"], ["Shall I open Moodle, sir?", "Done, sir."])
    assert handled == ["I'm waiting on my grades", "yeah"]


def test_no_question_means_one_turn_in_command_mode(run_session):
    handled = run_session("command", ["open moodle for me", "something else"], ["Moodle is open, sir."])
    assert handled == ["open moodle for me"]


def test_extra_turn_given_once(run_session):
    handled = run_session("command", ["one", "two", "three"], ["Shall I?", "Are you sure, sir?", "x"])
    assert handled == ["one", "two"]


def test_voice_loops_use_spoken_confirmation():
    import inspect

    assert "use_spoken_confirmation()" in inspect.getsource(voice.run_voice_loop)
    assert "use_spoken_confirmation()" in inspect.getsource(voice.run_push_to_talk_loop)
