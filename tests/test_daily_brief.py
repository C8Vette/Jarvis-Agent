from datetime import datetime

import pytest

import skills.daily_brief as brief


@pytest.fixture
def sources(monkeypatch):
    """Point every data source at an empty day; tests fill in what they need."""
    data = {
        "overdue": [],
        "due_today": [],
        "upcoming": [],
        "open": [],
        "reminders_today": [],
        "reminders_upcoming": [],
        "reminders_open": [],
        "projects": [],
        "project_focus": "",
        "email": [],
        "user": {"profile": {"name": "Ethan"}},
    }
    monkeypatch.setattr(brief, "overdue_tasks", lambda: data["overdue"])
    monkeypatch.setattr(brief, "tasks_due_on", lambda _d: data["due_today"])
    monkeypatch.setattr(brief, "upcoming_tasks", lambda: data["upcoming"])
    monkeypatch.setattr(brief, "open_tasks", lambda: data["open"])
    monkeypatch.setattr(brief, "reminders_due_on", lambda _d: data["reminders_today"])
    monkeypatch.setattr(brief, "upcoming_reminders", lambda: data["reminders_upcoming"])
    monkeypatch.setattr(brief, "open_reminders", lambda: data["reminders_open"])
    monkeypatch.setattr(brief, "active_projects", lambda: data["projects"])
    monkeypatch.setattr(brief, "recommended_project_focus", lambda: data["project_focus"])
    monkeypatch.setattr(brief, "gmail_digest_data", lambda: {"messages": data["email"]})
    monkeypatch.setattr(brief, "load_user_config", lambda: data["user"])
    monkeypatch.setattr("core.persona.load_user_config", lambda: data["user"])
    return data


ESSAY = {"id": 1, "title": "Essay", "due": "2026-12-01", "status": "open"}


def test_brief_facts_skips_empty_sections(sources):
    sources["overdue"] = [ESSAY]
    sources["open"] = [ESSAY]
    assert list(brief.brief_facts()) == ["overdue", "open_counts", "recommendation"]


def test_brief_prompt_contains_every_fact_and_no_empty_section(sources):
    sources["overdue"] = [ESSAY]
    sources["email"] = [{"from": "Coach", "subject": "Practice moved"}]
    sources["projects"] = [{"name": "Jarvis", "status": "active"}]
    facts = brief.brief_facts()
    messages = brief.brief_messages(facts, "Ethan", "sir", datetime(2026, 12, 4, 19, 0))
    user = messages[-1]["content"]
    for fact in ("Essay", "Coach", "Practice moved", "Jarvis"):
        assert fact in user
    for empty in ("nothing configured", "none", "Courses"):
        assert empty not in user
    assert "evening" in messages[0]["content"]


def test_brief_falls_back_when_llm_fails(sources, monkeypatch):
    sources["overdue"] = [ESSAY]

    def boom(_messages):
        raise RuntimeError("no network")

    monkeypatch.setattr(brief, "_llm_brief", boom)
    text = brief.daily_brief()
    assert text.startswith("Good ")
    assert "Essay" in text


def test_brief_falls_back_when_llm_blank(sources, monkeypatch):
    sources["overdue"] = [ESSAY]
    monkeypatch.setattr(brief, "_llm_brief", lambda _messages: "  ")
    text = brief.daily_brief()
    assert text.startswith("Good ")
    assert "Essay" in text


def test_brief_uses_llm_text(sources, monkeypatch):
    sources["overdue"] = [ESSAY]
    monkeypatch.setattr(brief, "_llm_brief", lambda _messages: "Good evening, sir. Essay is overdue.")
    assert brief.daily_brief() == "Good evening, sir. Essay is overdue."


def test_plain_brief_nothing_pressing():
    facts = {"open_counts": "0 open tasks, 0 open reminders", "recommendation": "pick one school task"}
    text = brief.plain_brief(facts, "Ethan", datetime(2026, 12, 4, 8, 0))
    assert text.startswith("Good morning, Ethan.")
    assert "Nothing pressing today." in text
    assert "none" not in text
