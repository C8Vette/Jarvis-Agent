"""Deciding whether a sound heard while Jarvis speaks is someone interrupting him.

Nothing here touches a microphone, a speaker or a model: it's given audio frames, and asks
the caller what was said and whose voice it is.

Adapted from OpenUltron (https://github.com/codeWithNitish01/OpenUltron, Apache License 2.0),
`src/ultron/ultron_desktop.py`: the idea of comparing what was heard with his own words. Changed:
rewritten around a rolling window, with cut-off words and a list of small noises to ignore.
See THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from core.intent import _is_stop_request

SAMPLE_RATE = 16000

OWN_WORDS_SHARE = 0.7
# "Yeah" and "mm-hm" mean carry on.
SMALL_NOISES = {
    "yeah", "yep", "yes", "yup", "okay", "ok", "right", "sure", "cool", "nice", "wow", "oh", "ah", "aha",
    "uh", "um", "huh", "hm", "hmm", "mm", "mmm", "mhm", "mmhmm", "mmhm", "thanks", "thank", "you", "great", "good",
}  # fmt: skip
LAUGH = re.compile(r"(?:b?a?(?:ha|he)+h?|heh|lol)")
QUIET_PHRASES = {"stop", "enough", "that's enough", "thats enough", "quiet", "be quiet", "shut up", "stop it", "shush"}
LISTEN_PHRASES = {"wait", "hold on", "hang on", "actually", "wait actually", "actually wait"}
LEAD_INS = {"hey", "jarvis", "okay", "ok", "no", "please", "now", "just", "sir"}


@dataclass(frozen=True)
class Interruption:
    kind: str  # "wake" (hey Jarvis), "quiet" (stop), "listen" (wait) or "speech" (a new request)
    audio: np.ndarray
    heard: str = ""


def _words(text: str | None) -> list[str]:
    text = (text or "").lower().replace("’", "'").replace("-", "")
    return re.findall(r"[a-z0-9']+", text)


def _without_repeats(words: list[str]) -> list[str]:
    return [word for i, word in enumerate(words) if i == 0 or word != words[i - 1]]


def judge_words(heard: str | None, reply: str, long: bool) -> str | None:
    """What the words mean while he's saying `reply`: "quiet", "listen", "speech", or None to carry on."""
    words = _words(heard)
    if not words:
        return None
    his = set(_words(reply))
    core = _without_repeats([word for word in words if word not in LEAD_INS])
    phrase = " ".join(core)
    his_own = bool(core) and all(word in his for word in core)

    if core and not his_own:
        if phrase in QUIET_PHRASES or _is_stop_request(phrase):
            return "quiet"
        if phrase in LISTEN_PHRASES:
            return "listen"
    if "jarvis" in words and "jarvis" not in his and (not core or phrase in LISTEN_PHRASES | QUIET_PHRASES):
        return "listen"
    if not long:
        return None

    if len(words) < 2 or all(word in SMALL_NOISES or LAUGH.fullmatch(word) for word in words):
        return None
    if sum(word in his for word in words) >= OWN_WORDS_SHARE * len(words):
        return None
    return "speech"


class InterruptWatcher:
    """Fed microphone frames while he speaks. Returns an Interruption as soon as there is one."""

    PRE_ROLL = 0.5  # kept from before the first loud moment, for a soft first syllable
    LONG = 1.0
    FINISHED = 0.6  # once they pause, this much is enough: voice ID can judge it, and short sentences fit
    AGAIN = 0.4
    PAUSE = 0.4  # quiet this long ends a burst
    LOUD_SHARE = 0.6
    VOICE_WINDOW = 1.5
    KEEP = 3.0
    WAKE_WINDOW = 2.0

    def __init__(
        self,
        reply: str,
        threshold: float,
        hear: Callable[[np.ndarray], str | None],
        allowed: Callable[[np.ndarray], bool],
        wake: Callable[[np.ndarray], bool],
        wake_allowed: Callable[[np.ndarray], bool] | None = None,
    ) -> None:
        self._reply = reply
        self._threshold = threshold
        self._hear = hear
        self._allowed = allowed
        self._wake = wake
        self._wake_allowed = wake_allowed or allowed
        self._recent: deque[np.ndarray] = deque()
        self._reset()

    def _reset(self) -> None:
        self._burst: list[np.ndarray] = []
        self._loud: list[tuple[float, bool]] = []  # (seconds, was it loud) for each frame of the burst
        self._elapsed = 0.0
        self._quiet = 0.0
        self._next_check = self.LONG

    def feed(self, frame: np.ndarray) -> Interruption | None:
        frame = np.asarray(frame, dtype=np.int16).reshape(-1)
        seconds = len(frame) / SAMPLE_RATE
        loud = _rms(frame) >= self._threshold
        before = _last(self._recent, self.PRE_ROLL)
        self._recent.append(frame)
        _trim(self._recent, self.WAKE_WINDOW)

        if self._burst or loud:
            if not self._burst:
                self._burst = list(before)
            self._burst.append(frame)
            _trim(self._burst, self.KEEP)
            self._loud.append((seconds, loud))
            self._elapsed += seconds
            self._quiet = 0.0 if loud else self._quiet + seconds

        if self._wake(frame):
            audio = np.concatenate(list(self._recent))
            if self._wake_allowed(audio):
                return Interruption("wake", audio)

        if not self._burst:
            return None
        if self._quiet >= self.PAUSE - 1e-6:
            hit = self._judge_finished()
            self._reset()
            return hit
        if self._elapsed >= self._next_check - 1e-6:
            self._next_check = self._elapsed + self.AGAIN
            if self._loud_share() >= self.LOUD_SHARE:
                return self._judge_long()
        return None

    def unfinished(self) -> np.ndarray:
        """Someone was mid-word when he finished: what they've said so far."""
        return np.concatenate(self._burst) if self._burst else np.array([], dtype=np.int16)

    def _loud_share(self) -> float:
        total = loud_time = 0.0
        for seconds, loud in reversed(self._loud):
            if total >= self.LONG - 1e-6:
                break
            total += seconds
            loud_time += seconds * loud
        return loud_time / total if total else 0.0

    def _judge_long(self) -> Interruption | None:
        if not self._allowed(np.concatenate(_last(self._burst, self.VOICE_WINDOW))):
            return None
        return self._judge(long=True)

    def _judge_finished(self) -> Interruption | None:
        spoken = sum(seconds for seconds, loud in self._loud if loud)
        if spoken < self.FINISHED - 1e-6:
            return self._judge(long=False)
        if self._allowed(np.concatenate(_last(self._burst, self.VOICE_WINDOW + self.PAUSE))):
            return self._judge(long=True)
        # Not Ethan, or can't tell: a quick "stop" or "hold on" still counts, a longer sentence doesn't.
        return self._judge(long=False) if spoken < self.LONG - 1e-6 else None

    def _judge(self, long: bool) -> Interruption | None:
        audio = np.concatenate(self._burst)
        heard = self._hear(audio)
        if heard is None:  # no speech model: a second of an allowed voice has to be enough
            return Interruption("speech", audio) if long else None
        kind = judge_words(heard, self._reply, long)
        return Interruption(kind, audio, heard) if kind else None


def _rms(frame: np.ndarray) -> float:
    if not frame.size:
        return 0.0
    samples = frame.astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples)))


def _last(frames, seconds: float) -> list[np.ndarray]:
    kept, total = [], 0
    for frame in reversed(frames):
        if total >= seconds * SAMPLE_RATE:
            break
        kept.append(frame)
        total += len(frame)
    return kept[::-1]


def _trim(frames, seconds: float) -> None:
    total = sum(len(frame) for frame in frames)
    while len(frames) > 1 and total > seconds * SAMPLE_RATE:
        total -= len(frames[0])
        del frames[0]
