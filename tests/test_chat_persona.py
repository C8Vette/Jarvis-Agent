from dataclasses import dataclass
from datetime import datetime

import core.chat as chat
from core.persona import PHRASEBOOK


@dataclass
class FakeTurn:
    user_text: str
    response: str


USER = {"profile": {"name": "Ethan"}}


def test_chat_system_prompt_has_persona_and_time():
    messages = chat.build_chat_messages("hi", [], datetime(2026, 12, 4, 23, 42), USER)
    system = messages[0]["content"]
    assert messages[0]["role"] == "system"
    assert "Ethan" in system
    assert "sir" in system
    assert "late night" in system


def test_chat_keeps_last_six_turns():
    turns = [FakeTurn(f"q{i}", f"a{i}") for i in range(8)]
    messages = chat.build_chat_messages("now", turns, datetime(2026, 12, 4, 9, 0), USER)
    assert len(messages) == 14
    assert messages[1]["content"] == "q2"
    assert messages[-1] == {"role": "user", "content": "now"}


def test_local_greeting_is_in_voice(monkeypatch):
    monkeypatch.setattr("core.persona.load_user_config", lambda: USER)
    reply = chat._local_chat_response("hey")
    assert reply
    assert reply != "Hey Ethan. I'm listening."


def test_local_thanks(monkeypatch):
    monkeypatch.setattr("core.persona.load_user_config", lambda: USER)
    allowed = {text.format(address="sir", address_title="Sir") for text in PHRASEBOOK["thanks"]}
    assert chat._local_chat_response("thank you") in allowed
