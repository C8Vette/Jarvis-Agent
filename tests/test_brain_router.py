"""Router plumbing for the brain: fast path, confirmed bypass, confirmer messages, history."""
import pytest

import core.router as router
import core.safety as safety
from core.assistant import AssistantTurn
from core.chat import IGNORE, history_messages

CONFIG = {"apps": {"spotify": "spotify.exe"}, "websites": {"moodle": "https://moodle.example"}}


@pytest.fixture
def dispatched(monkeypatch):
    calls = []
    monkeypatch.setattr(router, "load_device_config", lambda: CONFIG)
    monkeypatch.setattr(
        router, "_dispatch_action", lambda action, target, command, confirmed=False: calls.append((action, target)) or "ok"
    )
    return calls


@pytest.mark.parametrize(
    "text,action,target",
    [
        ("open spotify", "open_app", "spotify"),
        ("Launch Spotify please", "open_app", "spotify"),
        ("start spotify, Jarvis", "open_app", "spotify"),
        ("Open Moodle.", "open_website", "moodle"),
        ("open my downloads", "open_folder", "downloads"),
        ("daily brief", "daily_brief", ""),
        ("hide", "sentinel_hide", ""),
    ],
)
def test_fast_route_matches_whole_commands(dispatched, text, action, target):
    assert router.fast_route(text) == "ok"
    assert dispatched == [(action, target)]


@pytest.mark.parametrize(
    "text",
    [
        "don't open spotify",
        "should I open spotify later?",
        "I was going to open spotify and listen to something while I study",
        "open spotify and add a task to call mum",
        "open notepad",
    ],
)
def test_fast_route_skips_everything_else(dispatched, text):
    assert router.fast_route(text) is None
    assert dispatched == []


def _confirm_first(monkeypatch, action="add_task"):
    monkeypatch.setattr(
        safety, "load_permissions", lambda: {"auto_allow": [], "require_confirmation": [action], "blocked": []}
    )
    monkeypatch.setattr(router, "log_action", lambda *args, **kwargs: None)


def test_confirmed_runs_a_confirm_first_action_without_asking(monkeypatch):
    _confirm_first(monkeypatch)

    def never_ask(action, detail):
        raise AssertionError("must not ask when already confirmed")

    ran = []
    monkeypatch.setattr(safety, "confirmer", never_ask)
    monkeypatch.setitem(router.HANDLERS, "add_task", lambda target: ran.append(target) or "Added.")
    assert router._dispatch_action("add_task", "buy milk", "yes", confirmed=True) == "Added."
    assert ran == ["buy milk"]


def test_confirmer_string_is_returned_and_action_not_run(monkeypatch):
    _confirm_first(monkeypatch)
    ran = []
    monkeypatch.setattr(safety, "confirmer", lambda action, detail: "Shall I?")
    monkeypatch.setitem(router.HANDLERS, "add_task", lambda target: ran.append(target) or "Added.")
    assert router._dispatch_action("add_task", "buy milk", "add a task") == "Shall I?"
    assert ran == []


def test_history_messages_skip_ignored_turns():
    turns = [
        AssistantTurn(user_text="hello", response="Good evening, sir.", mode="conversation", source="voice"),
        AssistantTurn(user_text="so then Loki", response=IGNORE, mode="conversation", source="voice"),
    ]
    assert history_messages(turns) == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "Good evening, sir."},
    ]


def test_llm_route_has_a_timeout_and_no_retries(monkeypatch):
    import core.llm_router as llm_router

    seen = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            self.chat = self
            self.completions = self

        def create(self, **kwargs):
            raise RuntimeError("offline")

    monkeypatch.setattr(llm_router, "load_dotenv", lambda **kwargs: None)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(llm_router, "OpenAI", FakeOpenAI)
    with pytest.raises(RuntimeError):
        llm_router.llm_route("open something", timeout=4.0)
    assert seen["timeout"] == 4.0 and seen["max_retries"] == 0


@pytest.mark.parametrize("text", ["be brief", "Daily."])
def test_everyday_words_skip_the_fast_path(dispatched, text):
    assert router.fast_route(text) is None
    assert dispatched == []
