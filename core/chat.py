from __future__ import annotations

import os
from datetime import datetime
from typing import Iterable

from dotenv import load_dotenv
from openai import OpenAI

from core.config import load_user_config
from core.persona import address, line, persona_prompt, time_context


LOCAL_CHAT_RESPONSES = {
    "how are you": "Running smoothly, {address}, and entirely at your disposal.",
    "how are you doing": "All systems in good order, {address}. And yourself?",
    "what's up": "Nothing that can't wait, {address}. Shall we talk, or is there something to be done?",
    "who are you": "Jarvis, {address}. I look after your tasks, reminders, projects, apps and sites, and I'm happy to talk.",
    "what can you do": "Tasks, reminders, projects, opening apps and sites, web searches, your daily brief, and conversation, {address}.",
    "can we talk": "Of course, {address}. What's on your mind?",
}


def chat_response(prompt: str, history: Iterable[object], allow_llm: bool = True) -> str:
    local = _local_chat_response(prompt)
    if local:
        return local

    if not allow_llm:
        return (
            "I can talk more naturally in conversation mode when LLM chat is available. "
            "Right now I can still help with local tasks, projects, reminders, apps, sites, and searches."
        )

    try:
        return _llm_chat_response(prompt, history)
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


def build_chat_messages(prompt: str, history: Iterable[object], now: datetime, user_config: dict) -> list[dict]:
    name = user_config.get("profile", {}).get("name", "the user")
    recent_messages = []
    for turn in list(history)[-6:]:
        user_text = getattr(turn, "user_text", "")
        response = getattr(turn, "response", "")
        if user_text:
            recent_messages.append({"role": "user", "content": user_text})
        if response:
            recent_messages.append({"role": "assistant", "content": response})

    system = persona_prompt(name, address(user_config)) + "\nCurrent time: " + time_context(now)
    return [
        {"role": "system", "content": system},
        *recent_messages,
        {"role": "user", "content": prompt},
    ]


def _llm_chat_response(prompt: str, history: Iterable[object]) -> str:
    load_dotenv(override=True)
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=10, max_retries=0)
    messages = build_chat_messages(prompt, history, datetime.now(), load_user_config())
    response = client.chat.completions.create(
        model=os.getenv("JARVIS_CHAT_MODEL", os.getenv("JARVIS_MODEL", "gpt-4.1-mini")),
        messages=messages,
        temperature=0.7,
        max_tokens=140,
    )
    return (response.choices[0].message.content or "").strip() or line("ready")
