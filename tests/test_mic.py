"""The microphone is read in the background, so nothing said is lost while Jarvis is busy."""
from types import SimpleNamespace

import numpy as np
import pytest

import core.mic as mic_module
from core.mic import Microphone


@pytest.fixture
def mic():
    class InputStream:
        def __init__(self, callback, **kwargs):
            self.callback, self.options, self.open = callback, kwargs, False

        def __enter__(self):
            self.open = True

        def __exit__(self, *args):
            self.open = False

    microphone = Microphone(SimpleNamespace(InputStream=InputStream), blocksize=4)
    microphone.say = lambda *values: microphone._stream.callback(
        np.array(values, np.int16).reshape(-1, 1), len(values), None, None
    )
    return microphone


def read(mic, count):
    audio, overflowed = mic.read(count)
    assert not overflowed
    return audio.reshape(-1).tolist()


def test_reads_any_size_in_order(mic):
    mic.say(1, 2, 3, 4)
    mic.say(5, 6, 7, 8)
    assert read(mic, 3) == [1, 2, 3]
    assert read(mic, 5) == [4, 5, 6, 7, 8]


def test_clear_forgets_old_audio(mic):
    mic.say(1, 2, 3, 4)
    mic.clear()
    mic.say(5, 6, 7, 8)
    assert read(mic, 4) == [5, 6, 7, 8]


def test_pushed_back_audio_is_read_first(mic):
    mic.say(5, 6, 7, 8)
    mic.push_back(np.array([1, 2], np.int16))
    assert read(mic, 4) == [1, 2, 5, 6]


def test_holds_at_most_a_minute(mic):
    second = np.zeros((16000, 1), np.int16)
    for _ in range(90):
        mic._stream.callback(second, 16000, None, None)
    assert mic.waiting_seconds == 60


def test_the_block_is_copied(mic):
    """sounddevice reuses its buffer after the callback returns."""
    block = np.array([[1], [2]], np.int16)
    mic._stream.callback(block, 2, None, None)
    block[:] = 9
    assert read(mic, 2) == [1, 2]


def test_dead_microphone_raises(mic, monkeypatch):
    """Unplugged: stop with an error, as before, rather than wait for ever."""
    clock = {"now": 0.0}
    monkeypatch.setattr(mic_module.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(mic._arrived, "wait", lambda timeout: clock.__setitem__("now", clock["now"] + timeout))
    with pytest.raises(RuntimeError, match="microphone"):
        mic.read(4)
    assert 5 <= clock["now"] < 6


def test_opens_and_closes_the_stream(mic):
    with mic as opened:
        assert opened is mic and mic._stream.open
    assert not mic._stream.open
