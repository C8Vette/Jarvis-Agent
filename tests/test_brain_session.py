"""Sessions use the brain: stop, pending, fast path, brain, then the old path as fallback."""
import pytest

import core.assistant as assistant
import core.brain as brain
import core.conversation as conversation
import core.router as router
from core.assistant import AssistantSession
from core.brain import BrainResult


@pytest.fixture
def no_brain_calls(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the brain must not be called here")

    monkeypatch.setattr(brain, "think", refuse)


@pytest.fixture
def spy_brain(monkeypatch):
    seen = []

    def fake(text, history, follow_up, deadline, client=None):
        seen.append({"text": text, "history": [turn.user_text for turn in history], "follow_up": follow_up})
        return BrainResult("Shall I open Moodle, sir?", [])

    monkeypatch.setattr(brain, "think", fake)
    return seen


def test_fast_path_does_not_call_the_ai(no_brain_calls, monkeypatch):
    monkeypatch.setattr(router, "fast_route", lambda command: "Spotify is open, sir.")
    assert AssistantSession("command").process_text("open spotify") == "Spotify is open, sir."


def test_assist_mode_never_calls_the_brain(no_brain_calls, monkeypatch):
    monkeypatch.setattr(assistant, "route_command", lambda command, allow_llm=True, timeout=10.0: "local")
    assert AssistantSession("assist").process_text("I'm waiting on my grades") == "local"


def test_long_sentence_goes_to_the_brain(spy_brain):
    reply = AssistantSession("conversation").process_text("I'm waiting to hear back on my grades for Moodle")
    assert reply == "Shall I open Moodle, sir?"
    assert spy_brain[0]["text"] == "I'm waiting to hear back on my grades for Moodle"


def test_brain_none_falls_back_to_classic(monkeypatch):
    monkeypatch.setattr(brain, "think", lambda *args, **kwargs: None)
    monkeypatch.setattr(assistant, "route_command", lambda command, allow_llm=True, timeout=10.0: "old path")
    assert AssistantSession("command").process_text("do the thing with the stuff") == "old path"


def test_pending_task_question_bypasses_the_brain(no_brain_calls, monkeypatch):
    added = []
    monkeypatch.setattr(router, "log_action", lambda *args, **kwargs: None)
    monkeypatch.setitem(router.HANDLERS, "add_task", lambda target: added.append(target) or "Added, sir.")
    conversation.set_pending("add_task", "What task should I add?")
    assert AssistantSession("conversation").process_text("buy milk") == "Added, sir."
    assert added == ["buy milk"]


def test_stop_phrase_clears_pending(no_brain_calls):
    conversation.set_pending("add_task", "What task should I add?")
    AssistantSession("conversation").process_text("that's all")
    assert conversation.pending_summary() == ""


def test_history_survives_a_new_wake_within_5_minutes(spy_brain, monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(assistant, "_now", lambda: clock["now"])
    AssistantSession("command", source="voice").process_text("I'm waiting on my grades")
    clock["now"] += 60
    AssistantSession("command", source="voice").process_text("yeah, do that")
    assert spy_brain[1]["history"] == ["I'm waiting on my grades"]
    assert spy_brain[1]["follow_up"] is False
    clock["now"] += 301
    AssistantSession("command", source="voice").process_text("and another thing")
    assert spy_brain[2]["history"] == []


def test_follow_up_within_a_session(spy_brain):
    session = AssistantSession("conversation", source="voice")
    session.process_text("I'm waiting on my grades")
    session.process_text("so then he said")
    assert spy_brain[1]["follow_up"] is True


def test_classic_fallback_gets_what_is_left_of_the_turn(monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr(assistant, "_now", lambda: clock["now"])

    def slow_brain(*args, **kwargs):
        clock["now"] += 14.5  # the brain used nearly all of the turn, then failed
        return None

    seen = {}

    def route(command, allow_llm=True, timeout=10.0):
        seen.update(allow_llm=allow_llm, timeout=timeout)
        return "local"

    monkeypatch.setattr(brain, "think", slow_brain)
    monkeypatch.setattr(assistant, "route_command", route)
    AssistantSession("command").process_text("do the thing with the stuff")
    assert seen["allow_llm"] is False
