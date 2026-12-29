from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

import core.brain as brain
import core.router as router
from core.chat import _local_chat_response, chat_response
from core.conversation import clear_pending, handle_pending
from core.intent import IntentDecision, decide_intent
from core.modes import ModeSettings, load_mode_settings
from core.router import route_command
from core.persona import line

TURN_SECONDS = 15.0  # the whole turn, brain and fallback together
HISTORY_TTL_SECONDS = 300  # history carries across wake words for 5 minutes
HISTORY_TURNS = 6
MIN_AI_SECONDS = 2.0  # with less than this left, the fallback stays local

_now = time.monotonic
_RECENT_TURNS: list["AssistantTurn"] = []


@dataclass
class AssistantTurn:
    user_text: str
    response: str
    mode: str
    source: str
    intent: str = "command"
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    at: float = field(default_factory=lambda: _now())
    interrupted: bool = False  # he was talked over before he finished saying the response


def recent_turns(now: float | None = None) -> list[AssistantTurn]:
    """The last few turns in this process from the past 5 minutes, across sessions and wake words."""
    now = _now() if now is None else now
    return [turn for turn in _RECENT_TURNS if now - turn.at <= HISTORY_TTL_SECONDS][-HISTORY_TURNS:]


def _remember(turn: AssistantTurn) -> None:
    _RECENT_TURNS.append(turn)
    del _RECENT_TURNS[:-HISTORY_TURNS]


class AssistantSession:
    """Shared Jarvis runtime used by typed, voice, and future realtime modes."""

    def __init__(self, mode_name: str | None = None, source: str = "local") -> None:
        self.requested_mode = mode_name
        self.mode = load_mode_settings(mode_name)
        self.source = source
        self.turns: list[AssistantTurn] = []

    @property
    def mode_name(self) -> str:
        return self.mode.name

    @property
    def should_speak(self) -> bool:
        return self.mode.speak_responses

    def process_text(self, text: str) -> str:
        command = text.strip()
        if not command:
            return line("not_caught")

        deadline = _now() + TURN_SECONDS
        decision = decide_intent(command, self.mode, has_history=bool(self.turns))
        if decision.kind == "stop":
            clear_pending()
            response, intent = line("stand_by"), "stop"
        elif self.mode.use_llm_router:
            response, intent = self._brain_turn(command, decision, deadline)
        else:
            response, intent = self._classic_turn(command, decision, deadline)

        turn = AssistantTurn(
            user_text=command,
            response=response,
            mode=self.mode.name,
            source=self.source,
            intent=intent,
        )
        self.turns.append(turn)
        _remember(turn)
        return response

    def _brain_turn(self, command: str, decision: IntentDecision, deadline: float) -> tuple[str, str]:
        pending = handle_pending(command, router._dispatch_action)
        if pending is not None:
            return pending, "pending"
        fast = router.fast_route(command)
        if fast is not None:
            return fast, "fast"
        follow_up = bool(self.turns) and self.turns[-1].source == "voice"
        result = brain.think(command, recent_turns(), follow_up, deadline)
        if result is not None:
            return result.reply, "brain"
        return self._classic_turn(command, decision, deadline)

    def _classic_turn(self, command: str, decision: IntentDecision, deadline: float) -> tuple[str, str]:
        """Today's keyword path: the fallback when the brain can't answer, and all of assist mode."""
        remaining = deadline - _now()
        use_ai = self.mode.use_llm_router and remaining >= MIN_AI_SECONDS
        timeout = max(remaining, 0.1)
        if decision.kind == "small_talk":
            response = self._small_talk_response(command, use_ai, timeout)
        elif decision.kind == "chat":
            response = chat_response(command, self.turns, allow_llm=use_ai, timeout=timeout)
        else:
            response = route_command(command, allow_llm=use_ai, timeout=timeout)

        if self.mode.name == "conversation" and _router_missed_command(response) and use_ai:
            remaining = deadline - _now()
            if remaining >= MIN_AI_SECONDS:
                response = chat_response(command, self.turns, allow_llm=True, timeout=remaining)
                decision = IntentDecision("chat", command, "router missed; conversation fallback")
        return response, decision.kind

    def is_stop_phrase(self, text: str) -> bool:
        return decide_intent(text, self.mode).kind == "stop"

    def refresh_mode(self) -> ModeSettings:
        self.mode = load_mode_settings(self.requested_mode)
        return self.mode

    def _small_talk_response(self, text: str, use_ai: bool = True, timeout: float = 10.0) -> str:
        if self.mode.name != "conversation":
            return line("ready")
        if self.turns and use_ai:
            # "Yeah" or "okay" mid-conversation answers what he just said, so the AI needs to see it.
            return chat_response(text, self.turns, allow_llm=True, timeout=timeout)
        return _local_chat_response(text) or line("ready")


def _router_missed_command(response: str) -> bool:
    normalized = response.lower()
    return (
        normalized.startswith("i am not sure how to handle that yet")
        or normalized.startswith("i could not reach the llm router")
        or normalized.startswith("i do not have a local skill for that yet")
    )
