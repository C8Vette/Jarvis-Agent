"""Jarvis's voice: who he is, what time of day it is, and his hand-written lines.

Chat and the daily brief give `persona_prompt` and `time_context` to the AI.
Quick actions use `line()`, which picks one of a few hand-written variations so
he doesn't say the same sentence every time.
"""
from __future__ import annotations

import random
from datetime import datetime

from core.config import load_user_config

DEFAULT_ADDRESS = "sir"

PHRASEBOOK: dict[str, list[str]] = {
    "opened_app": [
        "{name} is open, {address}.",
        "Opening {name} for you, {address}.",
        "{name}, as requested.",
    ],
    "opened_site": [
        "{url} is up, {address}.",
        "Opening {url}, {address}.",
        "Here's {url}.",
    ],
    "searched": [
        "Searching for {query}, {address}.",
        "Here's what I found for {query}.",
        "Looking up {query} for you, {address}.",
    ],
    "opened_folder": [
        "Folder's open, {address}: {path}",
        "Opening {path}, {address}.",
    ],
    "opened_file": [
        "Opening {path}, {address}.",
        "Here it is, {address}: {path}",
    ],
    "task_added": [
        "Noted, {address}: {title}{due_text}.",
        "Added to your list: {title}{due_text}.",
        "I've put down {title}{due_text}, {address}.",
    ],
    "task_completed": [
        "{title}, done. Well handled, {address}.",
        "Marked {title} as done, {address}.",
        "One fewer thing to worry about: {title}.",
    ],
    "reminder_added": [
        "I'll remind you, {address}: {title}{due_text}.",
        "Reminder set: {title}{due_text}.",
        "Consider it remembered, {address}: {title}{due_text}.",
    ],
    "reminder_completed": [
        "Reminder cleared, {address}: {title}.",
        "{title}, taken care of.",
    ],
    "not_caught": [
        "I'm afraid I didn't catch that, {address}.",
        "Sorry, {address}, I missed that.",
        "Once more, {address}? I didn't quite catch it.",
    ],
    "only_ethan": [
        "I'm not certain that was Ethan, so I'll leave that alone. It can be done from the Control Center.",
        "Only Ethan can ask me for that, and I couldn't be sure of the voice. The Control Center will do it.",
    ],
    "voice_lesson": [
        "Very good, {address}. I'll say three short sentences. Repeat each one after the tone.",
        "Certainly, {address}. Three short sentences, then. Repeat each one after the tone.",
    ],
    "voice_forgotten": [
        "I've forgotten your voice, {address}. I'll answer anyone until you teach me again.",
        "Done, {address}. Your voice is forgotten, so I'll answer anyone.",
    ],
    "guests_on": [
        "Of course, {address}. I'll answer everyone until your guests have left.",
        "Very good, {address}. I'm at your guests' service too.",
    ],
    "guests_off": [
        "Understood, {address}. Back to just the two of us.",
        "Very good, {address}. I'll answer only you again.",
    ],
    "ready": [
        "Ready when you are, {address}.",
        "At your service, {address}.",
        "Standing by for instructions, {address}.",
    ],
    "stand_by": [
        "I'll stand by, {address}.",
        "Very good, {address}. I'll be here.",
        "Understood. Standing by.",
    ],
    "greeting": [
        "At your service, {address}.",
        "Hello, {address}. What can I do for you?",
        "{address_title}. How can I help?",
    ],
    "thanks": [
        "Of course, {address}.",
        "My pleasure, {address}.",
        "Always, {address}.",
    ],
}


def part_of_day(now: datetime) -> str:
    hour = now.hour
    if 2 <= hour < 5:
        return "early morning"
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "late night"


def time_context(now: datetime) -> str:
    hour12 = now.hour % 12 or 12
    return f"{now:%A} {now.day} {now:%B %Y}, {hour12}:{now:%M} {now:%p}: {part_of_day(now)}"


def address(user_config: dict | None = None) -> str:
    """How Jarvis addresses Ethan. Never raises: a broken user.yaml must not break quick actions."""
    try:
        if user_config is None:
            user_config = load_user_config()
        profile = user_config.get("profile") if isinstance(user_config, dict) else None
        value = str(profile.get("address") or "").strip() if isinstance(profile, dict) else ""
    except Exception:
        value = ""
    return value or DEFAULT_ADDRESS


def persona_prompt(name: str, form_of_address: str) -> str:
    return (
        f"You are Jarvis, {name}'s personal assistant on his Windows desktop. "
        "You speak like a very capable butler-secretary: formal, calm and dry-witted. "
        f'Address {name} as "{form_of_address}". '
        "Be helpful first and witty second; a light, understated remark is welcome, a joke every line is not. "
        "Your replies are spoken aloud, so keep them short: about 20 words unless he asks for more, "
        "no lists, no markdown, no emoji. "
        "You know the current date and time (given below). Use it naturally for greetings and remarks, "
        "for example noticing he is up late, but never read the clock time out unless he asks. "
        "Never invent tasks, due dates, emails or facts, and never claim you did something on the computer "
        "unless an action result says so. "
        "No film quotes, and never call him Tony."
    )


def line(key: str, rng: random.Random | None = None, **fields) -> str:
    variations = PHRASEBOOK[key]
    chosen = (rng or random).choice(variations)
    form = str(fields.pop("address", None) or address())
    fields.setdefault("due_text", "")
    return chosen.format(address=form, address_title=form[:1].upper() + form[1:], **fields)
