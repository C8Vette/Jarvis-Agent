"""What counts as interrupting Jarvis while he speaks. Made-up audio and words only."""
import numpy as np
import pytest

from core.interrupt import InterruptWatcher, judge_words

REPLY = "You have three tasks today, sir, and the essay is due on Friday."
FRAME = 1280  # 80 ms


@pytest.mark.parametrize("heard", ["stop", "Stop.", "Jarvis, stop!", "that's enough", "Be quiet.", "never mind", "shut up", "stop talking please"])
def test_cut_off_words(heard):
    assert judge_words(heard, REPLY, long=False) == "quiet"
    assert judge_words(heard, REPLY, long=True) == "quiet"


@pytest.mark.parametrize("heard", ["Jarvis", "wait", "Wait, wait.", "hold on", "Actually", "Jarvis, wait"])
def test_listen_words(heard):
    assert judge_words(heard, REPLY, long=False) == "listen"


@pytest.mark.parametrize("heard", ["yeah", "Okay, okay.", "Mm-hmm.", "haha", "Ha ha ha!", "", "...", "banana", "yes", "right, thanks", None])
def test_small_noises_do_not_stop_him(heard):
    assert judge_words(heard, REPLY, long=False) is None


@pytest.mark.parametrize("heard", ["yeah right okay", "You have three tasks today", "the essay is due Friday", "hmm", "banana", ""])
def test_longer_sounds_that_do_not_count(heard):
    assert judge_words(heard, REPLY, long=True) is None


@pytest.mark.parametrize("heard", ["what about tomorrow", "yeah but move the essay to Monday", "no the other one", "stop the music and open Spotify"])
def test_real_sentences_count(heard):
    assert judge_words(heard, REPLY, long=True) == "speech"


def test_his_own_stop_does_not_stop_him():
    reply = "Say stop whenever you like, sir."
    assert judge_words("stop", reply, long=False) is None
    assert judge_words("Jarvis", reply, long=False) == "listen"


class Ears:
    """Scripted hearing: says `words` for any clip, and counts how often it was asked."""

    def __init__(self, words="what about tomorrow", allowed=True, wake_at=None):
        self.words, self.is_allowed, self.wake_at = words, allowed, wake_at
        self.heard, self.voices, self.frames = [], [], 0

    def watcher(self, reply=REPLY):
        return InterruptWatcher(reply, 100, self.hear, self.allowed, self.wake)

    def hear(self, audio):
        self.heard.append(len(audio) / 16000)
        return self.words

    def allowed(self, audio):
        self.voices.append(len(audio) / 16000)
        return self.is_allowed

    def wake(self, frame):
        self.frames += 1
        return self.frames == self.wake_at


def feed(watcher, *runs):
    """Feed (loudness, seconds) runs. Returns the first interruption and when it came."""
    count = 0
    for level, seconds in runs:
        for _ in range(round(seconds / 0.08)):
            count += 1
            hit = watcher.feed(np.full(FRAME, level, np.int16))
            if hit:
                return hit, count * 0.08
    return None, count * 0.08


def test_a_sentence_stops_him_after_about_a_second():
    hit, when = feed(Ears().watcher(), (10, 1.0), (1000, 4.0))
    assert hit.kind == "speech" and hit.heard == "what about tomorrow"
    assert 2.0 <= when <= 2.5
    assert hit.audio[0] == 10  # the soft start before the first loud moment is kept
    assert np.count_nonzero(hit.audio == 1000) >= 16000


def test_a_quick_stop_works():
    hit, when = feed(Ears("stop").watcher(), (10, 1.04), (1000, 0.4), (10, 2.0))
    assert hit.kind == "quiet"
    assert when <= 1.04 + 0.4 + 0.5


def test_a_quick_yeah_does_not():
    assert feed(Ears("yeah").watcher(), (10, 1.0), (1000, 0.4), (10, 2.0))[0] is None


def test_someone_else_is_refused_and_checked_again():
    ears = Ears(allowed=False)
    assert feed(ears.watcher(), (1000, 2.0))[0] is None
    assert len(ears.voices) in (2, 3)


def test_someone_else_is_refused_when_they_pause_too():
    assert feed(Ears(allowed=False).watcher(), (1000, 1.6), (10, 1.0))[0] is None


def test_a_short_stop_needs_no_voice_check():
    ears = Ears("stop", allowed=False)
    assert feed(ears.watcher(), (1000, 0.4), (10, 1.0))[0].kind == "quiet"


def test_hey_jarvis_wins():
    hit, when = feed(Ears(wake_at=5).watcher(), (1000, 4.0))
    assert hit.kind == "wake" and when == pytest.approx(0.4)
    assert len(hit.audio)


def test_hey_jarvis_from_someone_else_is_ignored():
    assert feed(Ears("banana", allowed=False, wake_at=5).watcher(), (1000, 0.8), (10, 1.0))[0] is None


def test_silence_costs_nothing():
    ears = Ears()
    assert feed(ears.watcher(), (10, 20.0))[0] is None
    assert ears.heard == [] and ears.voices == []


def test_without_the_speech_model_his_voice_is_enough():
    hit, _ = feed(Ears(words=None).watcher(), (1000, 3.0))
    assert hit.kind == "speech"


def test_without_the_speech_model_a_short_sound_is_ignored():
    assert feed(Ears(words=None).watcher(), (1000, 0.4), (10, 1.0))[0] is None


def test_keeps_only_the_last_three_seconds():
    ears = Ears("banana")
    feed(ears.watcher(), (1000, 20.0), (10, 1.0))
    assert max(ears.heard) <= 3.01


def test_words_in_progress_when_he_finishes_are_handed_over():
    watcher = Ears().watcher()
    feed(watcher, (10, 1.0), (1000, 0.4))
    assert np.count_nonzero(watcher.unfinished() == 1000) == 5 * FRAME
    watcher = Ears("yeah").watcher()
    feed(watcher, (1000, 0.4), (10, 1.0))
    assert len(watcher.unfinished()) == 0


def test_a_short_sentence_counts_once_he_pauses():
    hit, _ = feed(Ears().watcher(), (1000, 0.64), (10, 1.0))
    assert hit.kind == "speech"


@pytest.mark.parametrize("words", ["Okay, I have to go now, bye, see you tomorrow", "stop", "wait"])
def test_a_long_sentence_from_someone_else_never_stops_him(words):
    hit, _ = feed(Ears(words, allowed=False).watcher(), (1000, 3.7), (10, 1.0))
    assert hit is None


@pytest.mark.parametrize("words, kind", [("hold on", "listen"), ("stop", "quiet")])
def test_a_short_cut_off_word_works_from_anyone(words, kind):
    hit, _ = feed(Ears(words, allowed=False).watcher(), (1000, 0.72), (10, 1.0))
    assert hit.kind == kind
