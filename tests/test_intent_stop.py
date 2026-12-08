import pytest

from core.intent import decide_intent
from core.modes import load_mode_settings

CONVERSATION = load_mode_settings("conversation")


@pytest.mark.parametrize(
    "text",
    [
        "stop listening",
        "Stop listening.",
        "You can stop listening now Jarvis.",
        "I mean, you can stop listening now.",
        "Jarvis, stop listening",
        "Okay Jarvis, that's all.",
        "Thanks Jarvis, that'll be all.",
        "That will be all, thank you.",
        "Go back to sleep, Jarvis.",
        "Goodbye Jarvis",
        "We're done for now.",
        "never mind",
    ],
)
def test_natural_stop_phrases_end_the_session(text):
    assert decide_intent(text, CONVERSATION, has_history=True).kind == "stop"


@pytest.mark.parametrize(
    "text",
    [
        "stop the music",
        "open google",
        "add a task to stop by the store tomorrow",
        "I'm done with my master's now, I'm just waiting to hear back on my grades",
        "remind me to tell Sam that's all I need from him by Friday at the latest please",
    ],
)
def test_other_sentences_do_not_stop(text):
    assert decide_intent(text, CONVERSATION, has_history=True).kind != "stop"
