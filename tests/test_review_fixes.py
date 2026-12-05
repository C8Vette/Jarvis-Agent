"""Fixes from the final review of the personality branch."""
import pytest

import core.persona as persona
import core.voice as voice
import skills.browser as browser
import skills.daily_brief as brief
import skills.dashboard as dashboard
from core.persona import PHRASEBOOK

USER = {"profile": {"name": "Ethan"}}


def _filled(key):
    return {text.format(address="sir", address_title="Sir") for text in PHRASEBOOK[key]}


# Important 1: the Control Center must not call the AI, and the AI call must not hang.

def test_dashboard_brief_never_calls_llm(monkeypatch):
    calls = []
    monkeypatch.setattr(brief, "_llm_brief", lambda messages: calls.append(messages) or "AI text")
    for module in (brief, dashboard):
        monkeypatch.setattr(module, "gmail_digest_data", lambda *a, **k: {"messages": []})
    monkeypatch.setattr(dashboard, "gmail_status", lambda *a, **k: {}, raising=False)
    state = dashboard.dashboard_state()
    assert calls == []
    assert state["brief"].startswith("Good ")


def test_brief_skips_ai_without_key(monkeypatch):
    monkeypatch.setattr(brief, "load_dotenv", lambda **_kwargs: None)
    monkeypatch.setenv("OPENAI_API_KEY", "")

    def no_client(**_kwargs):
        raise AssertionError("must not build a client without a key")

    monkeypatch.setattr(brief, "OpenAI", no_client)
    assert brief._llm_brief([{"role": "user", "content": "x"}]) == ""


def test_brief_client_has_short_timeout(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            self.chat = self

        @property
        def completions(self):
            return self

        def create(self, **_kwargs):
            raise RuntimeError("offline")

    monkeypatch.setattr(brief, "load_dotenv", lambda **_kwargs: None)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(brief, "OpenAI", FakeClient)
    with pytest.raises(RuntimeError):
        brief._llm_brief([{"role": "user", "content": "x"}])
    assert seen["timeout"] <= 15
    assert seen["max_retries"] == 0


# Important 2: voice mode's empty transcription speaks in his voice.

def test_voice_empty_command_in_voice(monkeypatch):
    monkeypatch.setattr(persona, "load_user_config", lambda: USER)
    spoken = []
    monkeypatch.setattr(voice, "send_voice_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(voice, "Speaker", lambda: object())
    monkeypatch.setattr(voice, "speak", lambda _speaker, text: spoken.append(text), raising=False)

    class Session:
        should_speak = True

    voice._handle_command(Session(), object(), "")
    assert spoken and spoken[0] in _filled("not_caught")


# Re-graded Minor 1: a broken user.yaml must not break quick actions.

def test_address_survives_bad_config(monkeypatch):
    assert persona.address({"profile": "Ethan"}) == "sir"

    def broken():
        raise ValueError("bad yaml")

    monkeypatch.setattr(persona, "load_user_config", broken)
    assert persona.address() == "sir"


# Re-graded Minor 2: searches say what was searched, not the URL.

def test_search_speaks_query_not_url(monkeypatch):
    monkeypatch.setattr(persona, "load_user_config", lambda: USER)
    opened = []
    monkeypatch.setattr(browser.webbrowser, "open", lambda url, **_kwargs: opened.append(url) or True)
    reply = browser.search_web("python tutorials")
    assert "python tutorials" in reply
    assert "https" not in reply
    assert opened and opened[0].startswith("https://www.google.com/search?q=python+tutorials")
    reply = browser.search_youtube("lofi")
    assert "lofi" in reply and "https" not in reply


def test_chat_client_has_short_timeout(monkeypatch):
    import core.chat as chat

    seen = {}

    class FakeClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            raise RuntimeError("offline")

    monkeypatch.setattr(chat, "load_dotenv", lambda **_kwargs: None)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(chat, "OpenAI", FakeClient)
    with pytest.raises(RuntimeError):
        chat._llm_chat_response("hello", [])
    assert seen["timeout"] <= 15
    assert seen["max_retries"] == 0
