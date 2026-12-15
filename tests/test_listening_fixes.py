"""Fixes after Jarvis kept listening to a nearby conversation, beeped, and crashed (2026-12-14)."""
import io
import sys

import pytest

import core.assistant as assistant
import core.chat as chat
import core.speech as speech
import core.voice as voice
from core.assistant import AssistantSession, AssistantTurn
from core.intent import decide_intent
from core.modes import load_mode_settings

CONVERSATION = load_mode_settings("conversation")


# 1. Odd characters must not crash him.

def test_console_survives_characters_outside_the_codepage(monkeypatch):
    raw = io.BytesIO()
    fake_stdout = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", fake_stdout)
    voice.make_console_safe()
    print("You: 你好 \U0001F600")
    sys.stdout.flush()
    assert b"You:" in raw.getvalue()


def test_transcription_is_told_the_language(monkeypatch):
    seen = {}

    class FakeTranscriptions:
        def create(self, **kwargs):
            seen.update(kwargs)
            return type("R", (), {"text": "hello"})()

    class FakeClient:
        def __init__(self, **_kwargs):
            self.audio = type("A", (), {"transcriptions": FakeTranscriptions()})()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.delenv("JARVIS_TRANSCRIBE_LANGUAGE", raising=False)
    monkeypatch.setattr(speech, "OpenAI", FakeClient)
    import numpy as np

    assert speech.transcribe_audio(np.zeros(1600, dtype=np.int16)) == "hello"
    assert seen["language"] == "en"


# 2. "Jarvis, turn off" ends the conversation; "turn off the music" doesn't.

@pytest.mark.parametrize(
    "text",
    ["Can you turn off?", "Jarvis, turn off", "Turn yourself off please", "Shut down, Jarvis", "Be quiet", "Stop talking"],
)
def test_turn_off_phrases_stop(text):
    assert decide_intent(text, CONVERSATION, has_history=True).kind == "stop"


@pytest.mark.parametrize("text", ["turn off the music", "shut down my computer tonight", "he's not turning off and it's making me mad"])
def test_turn_off_something_else_is_not_a_stop(text):
    assert decide_intent(text, CONVERSATION, has_history=True).kind != "stop"


# 3. "Yeah" after he offers something goes to the AI, never the "when LLM chat is available" line.

def test_yeah_after_an_offer_goes_to_chat_with_ai(monkeypatch):
    calls = []
    monkeypatch.setattr(assistant, "chat_response", lambda text, turns, allow_llm=True, **kwargs: calls.append(allow_llm) or "Very good, sir.")
    session = AssistantSession(mode_name="conversation")
    session.turns.append(AssistantTurn("is that beeping you", "Shall I look into it, sir?", "conversation", "voice"))
    assert session.process_text("Yeah.") == "Very good, sir."
    assert calls == [True]


def test_yeah_with_no_history_is_short(monkeypatch):
    monkeypatch.setattr("core.persona.load_user_config", lambda: {"profile": {"name": "Ethan"}})
    reply = AssistantSession(mode_name="conversation").process_text("Yeah.")
    assert "LLM" not in reply


# 4. Speech that isn't meant for him ends the session quietly.

def test_follow_up_chat_prompt_allows_ignoring():
    turn = AssistantTurn("hey", "At your service, sir.", "conversation", "voice")
    from datetime import datetime

    system = chat.build_chat_messages("blah", [turn], datetime(2026, 12, 14, 21, 0), {"profile": {"name": "Ethan"}})[0]["content"]
    assert chat.IGNORE in system
    first = chat.build_chat_messages("blah", [], datetime(2026, 12, 14, 21, 0), {"profile": {"name": "Ethan"}})[0]["content"]
    assert chat.IGNORE not in first


def test_ignored_speech_ends_session_without_speaking(monkeypatch):
    spoken = []
    heard = iter(["what time is it", "so then Loki goes back in time with Sylvie", "again"])
    replies = iter(["Just past nine, sir.", chat.IGNORE, "should not get here"])

    monkeypatch.setattr(voice, "_listen_once", lambda *args: next(heard))
    monkeypatch.setattr(voice, "send_voice_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(voice, "Speaker", lambda: object())
    monkeypatch.setattr(voice, "speak", lambda _speaker, text: spoken.append(text))
    monkeypatch.setattr(AssistantSession, "process_text", lambda self, text: self._record(text, next(replies)))
    monkeypatch.setattr(
        AssistantSession,
        "_record",
        lambda self, text, reply: self.turns.append(AssistantTurn(text, reply, "conversation", "voice")) or reply,
        raising=False,
    )

    voice._run_conversation_session(None, None, 0, object())
    assert spoken == ["Just past nine, sir."]


def test_typed_follow_ups_are_never_ignored():
    from datetime import datetime

    typed = AssistantTurn("hey", "At your service, sir.", "conversation", "control_center")
    system = chat.build_chat_messages("blah", [typed], datetime(2026, 12, 14, 21, 0), {"profile": {"name": "Ethan"}})[0]["content"]
    assert chat.IGNORE not in system
