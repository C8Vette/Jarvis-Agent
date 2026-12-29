"""The microphone, read in the background so nothing said is lost while Jarvis is busy."""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

SAMPLE_RATE = 16000


class Microphone:
    """Reads like a sounddevice stream (`read(frames)` gives audio and an overflow flag), but queued."""

    HOLD_SECONDS = 60
    DEAD_AFTER_SECONDS = 5.0  # an unplugged microphone just goes silent, so give up rather than wait for ever

    def __init__(self, sd, blocksize: int) -> None:
        self._blocks: deque[np.ndarray] = deque()
        self._waiting = 0
        self._arrived = threading.Condition()
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=blocksize, callback=self._on_audio
        )

    def __enter__(self) -> "Microphone":
        self._stream.__enter__()
        return self

    def __exit__(self, *details) -> None:
        self._stream.__exit__(*details)

    def _on_audio(self, block, _frames, _when, _status) -> None:
        with self._arrived:
            self._blocks.append(np.array(block, dtype=np.int16).reshape(-1))
            self._waiting += len(self._blocks[-1])
            while self._waiting > self.HOLD_SECONDS * SAMPLE_RATE:
                self._waiting -= len(self._blocks.popleft())
            self._arrived.notify_all()

    @property
    def waiting_seconds(self) -> float:
        return self._waiting / SAMPLE_RATE

    def read(self, frames: int) -> tuple[np.ndarray, bool]:
        with self._arrived:
            had, since = self._waiting, time.monotonic()
            while self._waiting < frames:
                self._arrived.wait(0.5)  # short waits keep Ctrl+C working on Windows
                if self._waiting != had:
                    had, since = self._waiting, time.monotonic()
                elif time.monotonic() - since >= self.DEAD_AFTER_SECONDS:
                    raise RuntimeError("The microphone stopped sending sound. Is it still plugged in?")
            taken, count = [], 0
            while count < frames:
                block = self._blocks.popleft()
                need = frames - count
                if len(block) > need:
                    self._blocks.appendleft(block[need:])
                    block = block[:need]
                taken.append(block)
                count += len(block)
            self._waiting -= frames
        return np.concatenate(taken).reshape(-1, 1), False

    def clear(self) -> None:
        with self._arrived:
            self._blocks.clear()
            self._waiting = 0

    def push_back(self, audio: np.ndarray) -> None:
        """Put audio back at the front, to be read again."""
        with self._arrived:
            self._blocks.appendleft(np.asarray(audio, dtype=np.int16).reshape(-1))
            self._waiting += len(self._blocks[0])
