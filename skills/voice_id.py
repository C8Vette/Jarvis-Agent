"""Voice ID by voice: learn, forget, on/off and guest mode. Some of it only Ethan may do."""
from __future__ import annotations

import core.voice_id as voice_id
from core.config import load_device_config, save_device_config
from core.persona import line

_ON = {"on", "true", "yes", "enable", "enabled", "start"}
_OFF = {"off", "false", "no", "disable", "disabled", "stop", "end"}


def _on_or_off(target: str) -> bool | None:
    word = target.strip().lower().strip(" .!?")
    return True if word in _ON else False if word in _OFF else None


def learn_voice(_: str = "") -> str:
    """Only asks for the lesson: the voice loop gives it after this reply, because it has the microphone."""
    if not voice_id.model_present():
        return "I need the voice model first. Run: python main.py --get-voice-models"
    if not voice_id.heard_by_voice():
        return "I need to hear you for that. Say \"Hey Jarvis, learn my voice\"."
    if not voice_id.current_is_owner():
        return line("only_ethan")
    voice_id.request_learning()
    return line("voice_lesson")


def forget_voice(_: str = "") -> str:
    if not voice_id.current_is_owner():
        return line("only_ethan")
    return line("voice_forgotten") if voice_id.forget() else "I haven't learned your voice yet."


def set_voice_id(target: str) -> str:
    on = _on_or_off(target)
    if on is None:
        return "Should voice ID be on or off?"
    if not on and not voice_id.current_is_owner():
        return line("only_ethan")
    config = load_device_config()
    config.setdefault("voice_id", {})["enabled"] = on
    save_device_config(config)
    if not on:
        return "Voice ID is off. I'll answer anyone."
    if not voice_id.has_voiceprint():
        return "Voice ID is on, but I haven't learned your voice yet. Say \"Hey Jarvis, learn my voice\"."
    return "Voice ID is on. I'll answer only you."


def set_guest_mode(target: str) -> str:
    on = _on_or_off(target)
    if on is None:
        return "Should guest mode be on or off?"
    if not on:
        voice_id.end_guest_mode()
        return line("guests_off")
    if not voice_id.current_is_owner():
        return line("only_ethan")
    voice_id.start_guest_mode()
    return line("guests_on")
