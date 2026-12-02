"""Attention messages: what turns the Sentinel amber and what his bubbles say."""
from __future__ import annotations

from dataclasses import dataclass

IMPORTANT_SECONDS = 8.0
ORDINARY_SECONDS = 4.0


@dataclass(frozen=True)
class Bubble:
    text: str
    seconds: float
    amber: bool
    more_waiting: int = 0


class AttentionQueue:
    def __init__(self) -> None:
        self._waiting: list[str] = []  # important, oldest first
        self._held: list[str] = []  # ordinary messages held while quiet

    def add(self, message: str, important: bool, quiet: bool) -> Bubble | None:
        if important:
            self._waiting.append(message)
            if quiet:
                return None
            return Bubble(message, IMPORTANT_SECONDS, True, len(self._waiting) - 1)
        if quiet:
            self._held.append(message)
            return None
        return Bubble(message, ORDINARY_SECONDS, False)

    def click(self) -> Bubble | None:
        if not self._waiting:
            return None
        message = self._waiting.pop()
        return Bubble(message, IMPORTANT_SECONDS, True, len(self._waiting))

    def peek(self) -> Bubble | None:
        if not self._waiting:
            return None
        return Bubble(self._waiting[-1], IMPORTANT_SECONDS, True, len(self._waiting) - 1)

    def dismiss(self) -> None:
        if self._waiting:
            self._waiting.pop()

    def end_quiet(self) -> list[Bubble]:
        bubbles = [Bubble(message, ORDINARY_SECONDS, False) for message in self._held]
        self._held.clear()
        if self._waiting:
            bubbles.append(Bubble(self._waiting[-1], IMPORTANT_SECONDS, True, len(self._waiting) - 1))
        return bubbles

    @property
    def amber(self) -> bool:
        return bool(self._waiting)

    @property
    def waiting_count(self) -> int:
        return len(self._waiting)

    @property
    def badge_count(self) -> int:
        return len(self._waiting) + len(self._held)

    def waiting_messages(self) -> list[str]:
        return list(reversed(self._waiting))
