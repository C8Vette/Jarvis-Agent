"""Teaching him Ethan's voice, guest mode, and the few things only Ethan may do."""
from types import SimpleNamespace

import numpy as np
import pytest

import core.brain as brain
import core.conversation as conversation
import core.router as router
import core.voice as voice
import core.voice_id as voice_id
import skills.voice_id as skill
from core.actions import ACTION_REGISTRY
from core.speech import SpokenAudio
from tests.test_talk_over import Mic
from tests.test_voice_gate import ETHAN, QUIET, VIDEO, fake_embed, sound

ACTIONS = {"learn_voice", "forget_voice", "set_voice_id", "set_guest_mode"}


@pytest.fixture(autouse=True)
def home(monkeypatch):
    config = {"voice_id": {"enabled": True}}
    monkeypatch.setattr(voice_id, "embed", fake_embed)
    monkeypatch.setattr(voice_id, "model_present", lambda: True)
    monkeypatch.setattr(voice_id, "load_device_config", lambda: config)
    monkeypatch.setattr(skill, "load_device_config", lambda: config)
    monkeypatch.setattr(skill, "save_device_config", lambda new: config.update(new))
    monkeypatch.setattr(router, "log_action", lambda *args: None)
    voice_id.take_learning_request()
    conversation.clear_pending()
    yield config
    conversation.clear_pending()


@pytest.fixture
def known():
    voice_id.enroll([sound(2000, 2)] * 3)


def by(level, seconds=2.0):
    voice_id.set_current_clip(sound(level, seconds))


# ---- phrases

@pytest.mark.parametrize("phrase, expected", [
    ("Learn my voice.", ("learn_voice", "")),
    ("forget my voice", ("forget_voice", "")),
    ("I have guests", ("set_guest_mode", "on")),
    ("Guest mode on, Jarvis.", ("set_guest_mode", "on")),
    ("my guests have left", ("set_guest_mode", "off")),
    ("guest mode off", ("set_guest_mode", "off")),
    ("turn voice ID off", ("set_voice_id", "off")),
    ("Turn on voice I.D.", ("set_voice_id", "on")),
])
def test_phrases_work_without_ai(monkeypatch, phrase, expected):
    ran = []
    monkeypatch.setattr(router, "_dispatch_action", lambda action, target, command: ran.append((action, target)) or "Done.")
    assert router.fast_route(phrase) == "Done."
    assert router._local_route(router._normalize(phrase), phrase) == "Done."
    assert ran == [expected] * 2


@pytest.mark.parametrize("phrase", ["do I have guests", "don't forget my voice lesson", "I have guests coming on Friday"])
def test_similar_sentences_go_to_the_brain(phrase):
    assert router.fast_route(phrase) is None


def test_the_actions_are_registered_and_offered_to_the_brain():
    assert ACTIONS <= set(ACTION_REGISTRY) & set(router.HANDLERS) & set(brain.TOOL_HINTS)
    assert router.check_action("learn_voice") == (True, "")


# ---- only Ethan

@pytest.mark.parametrize("action, target", [
    ("learn_voice", ""), ("forget_voice", ""), ("set_voice_id", "off"), ("set_guest_mode", "on"),
])
@pytest.mark.parametrize("clip", [(VIDEO, 2.0), (ETHAN, 0.3)])
def test_refused_unless_it_is_certainly_him(home, known, action, target, clip):
    by(*clip)
    reply = router.HANDLERS[action](target)
    assert "Control Center" in reply
    assert voice_id.has_voiceprint() and not voice_id.guest_mode() and home["voice_id"]["enabled"]
    assert not voice_id.take_learning_request()


def test_he_may(home, known):
    by(ETHAN)
    router.HANDLERS["set_guest_mode"]("on")
    assert voice_id.guest_mode()
    router.HANDLERS["learn_voice"]("")
    assert voice_id.take_learning_request()
    router.HANDLERS["set_voice_id"]("off")
    assert home["voice_id"]["enabled"] is False
    router.HANDLERS["forget_voice"]("")
    assert not voice_id.has_voiceprint()


def test_typed_commands_count_as_him(known):
    router.HANDLERS["set_guest_mode"]("on")
    assert voice_id.guest_mode()


def test_anyone_can_end_guest_mode_or_switch_voice_id_on(home, known):
    voice_id.start_guest_mode()
    home["voice_id"]["enabled"] = False
    by(VIDEO)
    router.HANDLERS["set_guest_mode"]("off")
    router.HANDLERS["set_voice_id"]("on")
    assert not voice_id.guest_mode() and home["voice_id"]["enabled"]


@pytest.mark.parametrize("action", ["set_voice_id", "set_guest_mode"])
def test_a_muddled_target_changes_nothing(home, known, action):
    assert router.HANDLERS[action]("perhaps").endswith("?")
    assert home["voice_id"]["enabled"] and not voice_id.guest_mode()


def test_anyone_can_teach_him_the_first_time():
    by(VIDEO)
    router.HANDLERS["learn_voice"]("")
    assert voice_id.take_learning_request()
    assert not voice_id.take_learning_request()  # only once


def test_typed_learning_says_to_ask_out_loud():
    assert "Hey Jarvis, learn my voice" in router.HANDLERS["learn_voice"]("")
    assert not voice_id.take_learning_request()


def test_learning_without_the_model_says_how_to_get_it(monkeypatch):
    monkeypatch.setattr(voice_id, "model_present", lambda: False)
    by(ETHAN)
    assert "--get-voice-models" in router.HANDLERS["learn_voice"]("")
    assert not voice_id.take_learning_request()


# ---- the lesson

@pytest.fixture
def lesson(monkeypatch):
    spoken = []
    speaker = SimpleNamespace(last_error="", prepare=lambda text: spoken.append(text) or SpokenAudio.nothing())
    monkeypatch.setattr(voice, "play_cue", lambda *args: None)
    monkeypatch.setattr(voice, "send_voice_state", lambda *args: None)

    def teach(*runs):
        settings = voice.VoiceSettings()
        ears = voice.Ears(Mic(*runs), settings, 100, lambda frame: False, gate=voice_id.VoiceGate())
        return voice.learn_voice(ears, speaker), spoken

    return teach


SAID = [(QUIET, 0.5), (ETHAN, 2.5), (QUIET, 1.4)]
MUMBLED = [(QUIET, 0.5), (ETHAN, 0.3), (QUIET, 1.8)]


def test_three_sentences_teach_him(lesson):
    learned, spoken = lesson(*SAID * 3)
    assert learned and voice_id.has_voiceprint()
    assert len(spoken) == 4
    assert sum("Hey Jarvis" in line for line in spoken[:3]) == 1


def test_a_short_one_is_asked_again(lesson):
    learned, spoken = lesson(*MUMBLED, *MUMBLED, *SAID * 3)
    assert learned and len(spoken) == 6


@pytest.mark.parametrize("runs", [MUMBLED * 3 + SAID * 3, [(QUIET, 60)]])
def test_he_gives_up_after_two_more_tries(known, lesson, runs):
    before = voice_id.PRINT().read_bytes()
    learned, spoken = lesson(*runs)
    assert not learned and len(spoken) == 4
    assert voice_id.PRINT().read_bytes() == before


@pytest.mark.parametrize("problem", ["not alike", "broken"])
def test_a_failed_lesson_keeps_the_old_voice(known, lesson, monkeypatch, problem):
    before = voice_id.PRINT().read_bytes()
    monkeypatch.setattr(voice_id, "enroll", lambda clips: False if problem == "not alike" else 1 / 0)
    learned, _ = lesson(*SAID * 3)
    assert not learned
    assert voice_id.PRINT().read_bytes() == before


def test_asking_by_voice_starts_the_lesson(monkeypatch):
    lessons, heard = [], iter(["learn my voice", "another request"])

    def listen(*args):
        by(ETHAN)
        return next(heard)

    monkeypatch.setattr(voice, "_listen_once", listen)
    monkeypatch.setattr(voice, "learn_voice", lambda ears, speaker: lessons.append(ears) or True)
    monkeypatch.setattr(voice, "speak", lambda *args: None)
    monkeypatch.setattr(voice, "Speaker", lambda: None)
    monkeypatch.setattr(voice, "send_voice_state", lambda *args: None)
    settings = voice.VoiceSettings()
    ears = voice.Ears(Mic((QUIET, 60)), settings, 100, lambda frame: False, gate=voice_id.VoiceGate())
    voice._run_conversation_session(ears.stream, settings, 100, None, mode_name="conversation", ears=ears)
    assert lessons == [ears]
    assert next(heard) == "another request"  # and the conversation ended there


# ---- confirm-first

def ask():
    conversation.set_pending("confirm_action", "Shall I?", {"action": "delete_file", "target": "x"})


def answer(text):
    ran = []
    reply = conversation.handle_pending(text, lambda action, target, command, confirmed=False: ran.append(confirmed) or "Done.")
    return reply, ran


def test_a_short_yes_is_not_proof(known):
    ask()
    by(ETHAN, 0.3)
    assert answer("yes") == ("Say 'yes, go ahead, Jarvis' so I know it's you, sir.", [])
    by(ETHAN)
    assert answer("Yes, go ahead, Jarvis.") == ("Done.", [True])


def test_someone_elses_yes_does_nothing(known):
    ask()
    by(VIDEO)
    assert answer("yes go ahead")[1] == []


def test_yes_still_works_without_a_voiceprint():
    ask()
    by(ETHAN, 0.3)
    assert answer("yes") == ("Done.", [True])


# ---- changing his mind about the lesson

def session_after_learning(monkeypatch, interruption, then=""):
    lessons, spoken, heard = [], [], iter(["learn my voice", then])

    def listen(*args):
        by(ETHAN)
        return next(heard, "")

    def speak(speaker, text, ears=None):
        spoken.append(text)
        ears.interruption = interruption if len(spoken) == 1 else None

    monkeypatch.setattr(voice, "_listen_once", listen)
    monkeypatch.setattr(voice, "learn_voice", lambda ears, speaker: lessons.append(1))
    monkeypatch.setattr(voice, "speak", speak)
    monkeypatch.setattr(voice, "Speaker", lambda: None)
    monkeypatch.setattr(voice, "send_voice_state", lambda *args: None)
    settings = voice.VoiceSettings()
    ears = voice.Ears(Mic((QUIET, 60)), settings, 100, lambda frame: False, gate=voice_id.VoiceGate())
    voice._run_conversation_session(ears.stream, settings, 100, None, mode_name="conversation", ears=ears)
    return lessons, spoken


def test_stop_before_the_lesson_cancels_it(monkeypatch):
    lessons, spoken = session_after_learning(monkeypatch, voice.Interruption("quiet", sound(ETHAN, 0.4), "stop"))
    assert lessons == [] and len(spoken) == 1
    assert not voice_id.take_learning_request()


def test_another_request_replaces_the_lesson(monkeypatch):
    interruption = voice.Interruption("speech", sound(ETHAN, 2), "turn voice id on")
    lessons, spoken = session_after_learning(monkeypatch, interruption, then="turn voice ID on")
    assert lessons == [] and len(spoken) == 2


@pytest.mark.parametrize("words", ["Stop.", "Never mind, forget it."])
@pytest.mark.parametrize("seconds", [0.5, 2.0])
def test_stop_during_the_lesson_ends_it(known, lesson, monkeypatch, words, seconds):
    before = voice_id.PRINT().read_bytes()
    monkeypatch.setattr(voice.local_speech, "hear", lambda audio: words)
    learned, spoken = lesson((QUIET, 0.5), (ETHAN, seconds), (QUIET, 1.8), *SAID * 3)
    assert not learned and len(spoken) == 2
    assert voice_id.PRINT().read_bytes() == before


def test_the_lesson_sentences_are_not_taken_as_stop(lesson, monkeypatch):
    said = iter(voice.LESSON)
    monkeypatch.setattr(voice.local_speech, "hear", lambda audio: next(said))
    assert lesson(*SAID * 3)[0]
