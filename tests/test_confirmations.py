import pytest

import skills.browser as browser
import skills.reminders as reminders
import skills.tasks as tasks
from core.assistant import AssistantSession, _router_missed_command
from core.persona import PHRASEBOOK, line

USER = {"profile": {"name": "Ethan"}}


@pytest.fixture(autouse=True)
def fixed_user(monkeypatch):
    monkeypatch.setattr("core.persona.load_user_config", lambda: USER)


def _filled(key):
    return {text.format(address="sir", address_title="Sir", title="", due_text="") for text in PHRASEBOOK[key]}


def test_add_task_confirmation_in_voice(monkeypatch):
    monkeypatch.setattr(tasks, "load_tasks", lambda: [])
    monkeypatch.setattr(tasks, "save_tasks", lambda _tasks: None)
    monkeypatch.setattr(tasks, "next_task_id", lambda _tasks: 7)
    reply = tasks.add_task("Essay due 2026-12-05")
    assert "Essay" in reply
    assert "2026-12-05" in reply
    assert "task 7" not in reply


def test_complete_reminder_confirmation_in_voice(monkeypatch):
    stored = [{"id": 3, "title": "Call coach", "status": "open"}]
    monkeypatch.setattr(reminders, "load_reminders", lambda: stored)
    monkeypatch.setattr(reminders, "save_reminders", lambda _items: None)
    reply = reminders.complete_reminder("coach")
    assert "Call coach" in reply
    assert not reply.startswith("Completed reminder")
    assert stored[0]["status"] == "done"


def test_open_named_site_speaks_its_name(monkeypatch):
    monkeypatch.setattr(browser, "load_device_config", lambda: {"websites": {"youtube": "https://youtube.com"}})
    monkeypatch.setattr(browser.webbrowser, "open", lambda *_args, **_kwargs: True)
    reply = browser.open_website("YouTube")
    assert "YouTube" in reply
    assert "https://" not in reply


def test_assistant_empty_input_in_voice():
    assert AssistantSession().process_text("   ") in _filled("not_caught")


def test_router_missed_detection_still_works():
    assert _router_missed_command("I am not sure how to handle that yet. Reason: x")
    for text in _filled("ready") | _filled("stand_by") | _filled("not_caught"):
        assert not _router_missed_command(text)
    assert not _router_missed_command(line("ready", address="sir"))
