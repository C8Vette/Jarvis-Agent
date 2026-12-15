"""Confirm-first actions by voice: code (not the AI) hears the yes."""
import pytest

import core.conversation as conversation
import core.router as router
import core.safety as safety
from core.confirm import is_yes, spoken_confirmer, use_spoken_confirmation


@pytest.fixture
def add_task_needs_yes(monkeypatch):
    monkeypatch.setattr(
        safety, "load_permissions", lambda: {"auto_allow": [], "require_confirmation": ["add_task", "gmail_connect"], "blocked": []}
    )
    monkeypatch.setattr(router, "log_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(safety, "confirmer", safety.confirmer)
    use_spoken_confirmation()
    ran = []
    monkeypatch.setitem(router.HANDLERS, "add_task", lambda target: ran.append(target) or "Added, sir.")
    return ran


def test_confirm_first_runs_only_after_spoken_yes(add_task_needs_yes):
    question = router._dispatch_action("add_task", "buy milk", "add a task to buy milk")
    assert question.endswith("Shall I?")
    assert add_task_needs_yes == []
    assert router.route_command("Yeah.", allow_llm=False) == "Added, sir."
    assert add_task_needs_yes == ["buy milk"]


def test_anything_else_cancels_the_confirmation(add_task_needs_yes):
    router._dispatch_action("add_task", "buy milk", "add a task to buy milk")
    assert conversation.handle_pending("what time is it", router._dispatch_action) is None
    assert add_task_needs_yes == []
    assert conversation.pending_summary() == ""


def test_expired_confirmation_does_not_run(add_task_needs_yes):
    router._dispatch_action("add_task", "buy milk", "add a task to buy milk")
    conversation._PENDING.created_at -= 301
    assert conversation.handle_pending("yes", router._dispatch_action) is None
    assert add_task_needs_yes == []


def test_gmail_connect_by_voice_points_to_control_center(add_task_needs_yes, monkeypatch):
    called = []
    monkeypatch.setitem(router.HANDLERS, "gmail_connect", lambda target: called.append(target) or "connected")
    reply = router._dispatch_action("gmail_connect", "", "connect my gmail")
    assert "Control Center" in reply
    assert called == []
    assert conversation.pending_summary() == ""


def test_blocked_action_never_runs(monkeypatch):
    monkeypatch.setattr(safety, "load_permissions", lambda: {"auto_allow": [], "require_confirmation": [], "blocked": ["add_task"]})
    monkeypatch.setattr(safety, "get_action_definition", lambda action: None)
    monkeypatch.setattr(router, "log_action", lambda *args, **kwargs: None)
    ran = []
    monkeypatch.setitem(router.HANDLERS, "add_task", lambda target: ran.append(target) or "Added.")
    assert router._dispatch_action("add_task", "x", "add task x").startswith("Blocked")
    assert ran == []


@pytest.mark.parametrize(
    "text,expected",
    [("Yes, Jarvis.", True), ("go ahead sir", True), ("Yes please", True), ("do it", True),
     ("yes but later", False), ("no", False), ("", False)],
)
def test_is_yes(text, expected):
    assert is_yes(text) is expected


def test_spoken_confirmer_question_names_the_action(add_task_needs_yes):
    assert "add task buy milk" in spoken_confirmer("add_task", "buy milk")
