from __future__ import annotations

import os
from datetime import datetime
from typing import Iterable

from dotenv import load_dotenv
from openai import OpenAI

from core.config import load_user_config
from core.persona import address, line, persona_prompt, time_context


# Returned by the AI when a follow-up wasn't meant for Jarvis (people talking nearby, TV).
IGNORE = "[not for me]"
IGNORE_RULE = (
    "\nYou are listening for follow-ups after he spoke to you, and your microphone also hears the room. "
    "If this speech is not meant for you, reply with exactly " + IGNORE + " and nothing else. "
    "Signs it is not for you: he is talking to someone else (a partner, a friend, a call), explaining a film, "
    "show or game to another person, refers to things you could not have seen or done (\"the girl you saw\"), "
    "or it sounds like a TV or video. "
    "When he tells you his own news or asks you something, it is meant for you: answer normally."
)

LOCAL_CHAT_RESPONSES = {
    "how are you": "Running smoothly, {address}, and entirely at your disposal.",
    "how are you doing": "All systems in good order, {address}. And yourself?",
    "what's up": "Nothing that can't wait, {address}. Shall we talk, or is there something to be done?",
    "who are you": "Jarvis, {address}. I look after your tasks, reminders, projects, apps and sites, and I'm happy to talk.",
    "what can you do": "Tasks, reminders, projects, opening apps and sites, web searches, your daily brief, and conversation, {address}.",
    "can we talk": "Of course, {address}. What's on your mind?",
}


def chat_response(prompt: str, history: Iterable[object], allow_llm: bool = True, timeout: float = 10.0) -> str:
    local = _local_chat_response(prompt)
    if local:
        return local

    if not allow_llm:
        return (
            "I can talk more naturally in conversation mode when LLM chat is available. "
            "Right now I can still help with local tasks, projects, reminders, apps, sites, and searches."
        )

    try:
        return _llm_chat_response(prompt, history, timeout)
    except Exception:
        return (
            "I could not reach the conversation model right now, "
            "but I can still handle local commands and keep the session going."
        )


def _local_chat_response(prompt: str) -> str:
    normalized = prompt.strip().lower().strip(" .!?")
    for key, response in LOCAL_CHAT_RESPONSES.items():
        if key in normalized:
            return response.format(address=address())
    if normalized.startswith(("hi", "hey", "hello")):
        return line("greeting")
    if normalized in {"thanks", "thank you"}:
        return line("thanks")
    return ""


INTERRUPTED_NOTE = "He interrupted you before you finished saying that."


def history_messages(history: Iterable[object], limit: int = 6) -> list[dict]:
    """The last few exchanges as chat messages, leaving out speech that wasn't meant for Jarvis."""
    turns = [turn for turn in history if getattr(turn, "response", "") != IGNORE]
    messages = []
    for turn in turns[-limit:]:
        user_text = getattr(turn, "user_text", "")
        response = getattr(turn, "response", "")
        if user_text:
            messages.append({"role": "user", "content": user_text})
        if response:
            messages.append({"role": "assistant", "content": response})
        if getattr(turn, "interrupted", False):
            messages.append({"role": "system", "content": INTERRUPTED_NOTE})
    return messages


def build_chat_messages(prompt: str, history: Iterable[object], now: datetime, user_config: dict) -> list[dict]:
    name = user_config.get("profile", {}).get("name", "the user")
    history = list(history)
    spoken_follow_up = bool(history) and getattr(history[-1], "source", "") == "voice"
    recent_messages = history_messages(history)

    system = persona_prompt(name, address(user_config)) + "\nCurrent time: " + time_context(now)
    if spoken_follow_up:
        system += IGNORE_RULE
    return [
        {"role": "system", "content": system},
        *recent_messages,
        {"role": "user", "content": prompt},
    ]


def _llm_chat_response(prompt: str, history: Iterable[object], timeout: float = 10.0) -> str:
    load_dotenv(override=True)
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=timeout, max_retries=0)
    messages = build_chat_messages(prompt, history, datetime.now(), load_user_config())
    response = client.chat.completions.create(
        model=os.getenv("JARVIS_CHAT_MODEL", os.getenv("JARVIS_MODEL", "gpt-4.1-mini")),
        messages=messages,
        temperature=0.7,
        max_tokens=140,
    )
    return (response.choices[0].message.content or "").strip() or line("ready")
