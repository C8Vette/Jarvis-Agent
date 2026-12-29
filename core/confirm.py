"""Spoken confirmation for confirm-first actions in the voice process.

The console prompt can't work in the background voice process, so a confirm-first
action becomes a spoken question instead. The answer is checked here, by code: the AI
never decides that Ethan said yes.
"""
from __future__ import annotations

import re

import core.safety as safety
from core.conversation import set_pending
from core.persona import address

YES_PHRASES = {"yes", "yeah", "yep", "yes please", "yes go ahead", "go ahead", "do it", "please", "confirm", "sure"}

# Actions that can't sensibly run by voice, with what to say instead.
NOT_BY_VOICE = {
    "gmail_connect": "Connecting Gmail opens a browser sign-in, {address}, so it's best done from the Control Center.",
}


def is_yes(text: str) -> bool:
    words = re.sub(r"[^\w' ]", " ", (text or "").lower()).split()
    words = [word for word in words if word not in {"jarvis", "sir"}]
    return " ".join(words) in YES_PHRASES


def spoken_confirmer(action: str, detail: str) -> str:
    """Ask instead of running. A yes on the next utterance runs it (see conversation.handle_pending)."""
    form = address()
    if action in NOT_BY_VOICE:
        return NOT_BY_VOICE[action].format(address=form)
    what = f"{action.replace('_', ' ')} {detail}".strip()
    prompt = f"I need your go-ahead for that, {form}: {what}. Shall I?"
    return set_pending("confirm_action", prompt, {"action": action, "target": detail})


def use_spoken_confirmation() -> None:
    safety.confirmer = spoken_confirmer
