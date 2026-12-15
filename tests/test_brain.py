"""The brain: one AI call that talks, offers or acts through Jarvis's actions. All offline."""
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

import core.brain as brain
import core.router as router
import core.safety as safety
from core.assistant import AssistantTurn
from core.chat import IGNORE


def text_reply(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=None))])


def tool_reply(*calls, content=None):
    tool_calls = [
        SimpleNamespace(
            id=f"call_{index}",
            type="function",
            function=SimpleNamespace(name=name, arguments=args if isinstance(args, str) else json.dumps(args)),
        )
        for index, (name, args) in enumerate(calls)
    ]
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))])


class FakeClient:
    """Returns scripted replies in order; an Exception in the script is raised. Records every call."""

    def __init__(self, *script, repeat_last=False):
        self.script = list(script)
        self.repeat_last = repeat_last
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script[0] if (self.repeat_last and len(self.script) == 1) else self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def handlers(monkeypatch):
    ran = []

    def fake(name, reply):
        def handler(target):
            ran.append((name, target))
            return reply

        return handler

    monkeypatch.setattr(router, "log_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(safety, "load_permissions", lambda: {"auto_allow": list(router.HANDLERS), "require_confirmation": [], "blocked": []})
    monkeypatch.setitem(router.HANDLERS, "open_website", fake("open_website", "Moodle is open, sir."))
    monkeypatch.setitem(router.HANDLERS, "add_task", fake("add_task", "Task added, sir."))
    monkeypatch.setitem(router.HANDLERS, "add_reminder", fake("add_reminder", "Reminder set for Friday, sir."))
    return ran


def think(client, text="hello", history=(), follow_up=False, deadline=None):
    return brain.think(text, list(history), follow_up, deadline if deadline is not None else brain._now() + 15, client=client)


def tool_messages(call):
    return [message for message in call["messages"] if message.get("role") == "tool"]


def test_chat_only_reply(handlers):
    client = FakeClient(text_reply("Congratulations, sir. Shall I open Moodle?"))
    result = think(client, "I'm waiting on my grades on Moodle")
    assert result.reply == "Congratulations, sir. Shall I open Moodle?"
    assert result.actions == []
    assert handlers == []


def test_one_action_result_reaches_the_model(handlers):
    client = FakeClient(tool_reply(("open_website", {"target": "moodle"})), text_reply("Done, sir."))
    result = think(client, "open moodle for me would you")
    assert handlers == [("open_website", "moodle")]
    assert tool_messages(client.calls[1])[0]["content"] == "Moodle is open, sir."
    assert result.reply == "Done, sir."
    assert result.actions == [("open_website", "moodle", "Moodle is open, sir.")]


def test_two_actions_in_one_turn(handlers):
    client = FakeClient(
        tool_reply(("add_task", {"target": "email my professor"}), ("add_reminder", {"target": "email my professor friday"})),
        text_reply("Both in hand, sir."),
    )
    think(client, "add a task to email my professor and remind me Friday")
    assert handlers == [("add_task", "email my professor"), ("add_reminder", "email my professor friday")]


def test_failed_action_is_reported(handlers, monkeypatch):
    def broken(target):
        raise OSError("no such app")

    monkeypatch.setitem(router.HANDLERS, "open_app", broken)
    client = FakeClient(tool_reply(("open_app", {"target": "spotify"})), RuntimeError("offline"))
    result = think(client, "open spotify then")
    assert tool_messages(client.calls[1])[0]["content"].startswith("Failed to run")
    assert result.reply.startswith("Failed to run")


def test_blocked_tool_does_not_run(handlers, monkeypatch):
    monkeypatch.setattr(safety, "load_permissions", lambda: {"auto_allow": [], "require_confirmation": [], "blocked": ["add_task"]})
    client = FakeClient(tool_reply(("add_task", {"target": "x"})), text_reply("I'm afraid that's blocked, sir."))
    think(client, "add a task x")
    assert handlers == []
    assert tool_messages(client.calls[1])[0]["content"].startswith("Blocked")


def test_tool_round_limit(handlers):
    client = FakeClient(tool_reply(("add_task", {"target": "again"})), repeat_last=True)
    think(client, "keep adding")
    assert len(handlers) == brain.MAX_TOOL_ROUNDS == 3
    assert len(client.calls) == 4
    assert client.calls[-1]["tool_choice"] == "none"


def test_unknown_tool_is_refused(handlers):
    client = FakeClient(tool_reply(("rm_rf", {"target": "/"})), text_reply("I can't do that, sir."))
    think(client, "wipe it all")
    assert handlers == []
    assert "Unknown tool" in tool_messages(client.calls[1])[0]["content"]


def test_ai_failure_before_any_tool_returns_none(handlers):
    assert think(FakeClient(RuntimeError("offline")), "open moodle for me") is None


def test_ai_failure_after_a_tool_does_not_rerun(handlers):
    client = FakeClient(tool_reply(("add_task", {"target": "buy milk"})), RuntimeError("offline"))
    result = think(client, "add buy milk to my list")
    assert result is not None
    assert result.reply == "Task added, sir."
    assert handlers == [("add_task", "buy milk")]


def test_no_key_means_no_network(monkeypatch):
    def no_network(**kwargs):
        raise AssertionError("must not build a client without a key")

    monkeypatch.setattr(brain, "load_dotenv", lambda **kwargs: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(brain, "OpenAI", no_network)
    assert brain._make_client() is None
    assert brain.think("hello", [], False, brain._now() + 15) is None


def test_deadline(handlers, monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(brain, "_now", lambda: clock["now"])

    class SlowClient(FakeClient):
        def create(self, **kwargs):
            clock["now"] += 6
            return super().create(**kwargs)

    client = SlowClient(tool_reply(("add_task", {"target": "slow"})), repeat_last=True)
    result = brain.think("add it", [], False, 115.0, client=client)
    starts = [100.0 + 6 * index for index in range(len(client.calls))]
    assert all(start < 115.0 for start in starts)
    assert all(call["timeout"] <= 115.0 - start for call, start in zip(client.calls, starts))
    assert len(client.calls) == 3  # a 4th would start at 118, past the deadline
    assert result.reply == " ".join(["Task added, sir."] * 3)


def test_ignore_reply_runs_no_tools(handlers):
    result = think(FakeClient(text_reply(IGNORE)), "so then Loki says", follow_up=True)
    assert result.reply == IGNORE
    assert handlers == []


def test_ignore_rule_only_on_follow_up():
    now = datetime(2026, 12, 15, 20, 0)
    user = {"profile": {"name": "Ethan"}}
    assert IGNORE in brain.system_prompt(True, now, user)
    assert IGNORE not in brain.system_prompt(False, now, user)


def test_malformed_arguments_use_empty_target(handlers):
    client = FakeClient(tool_reply(("add_task", "{oops")), text_reply("Done."))
    think(client, "add one")
    assert handlers == [("add_task", "")]


def test_empty_final_text_speaks_tool_results(handlers):
    client = FakeClient(tool_reply(("add_task", {"target": "x"})), text_reply("   "))
    assert think(client, "add x please").reply == "Task added, sir."


def test_daily_brief_tool_uses_plain_brief(handlers, monkeypatch):
    seen = []
    monkeypatch.setattr(brain, "daily_brief", lambda use_llm=True: seen.append(use_llm) or "Tasks due today: essay")
    client = FakeClient(tool_reply(("daily_brief", {})), text_reply("Good evening, sir. The essay is due today."))
    think(client, "what's on today")
    assert seen == [False]
    assert tool_messages(client.calls[1])[0]["content"] == "Tasks due today: essay"


def test_history_skips_ignored_turns(handlers):
    history = [
        AssistantTurn(user_text="hello", response="Good evening, sir.", mode="conversation", source="voice"),
        AssistantTurn(user_text="so then Loki", response=IGNORE, mode="conversation", source="voice"),
    ]
    client = FakeClient(text_reply("Yes, sir?"))
    think(client, "jarvis", history=history)
    contents = [message["content"] for message in client.calls[0]["messages"]]
    assert "so then Loki" not in contents
    assert "hello" in contents


def test_tools_cover_every_action():
    names = {spec["function"]["name"] for spec in brain.tool_specs()}
    assert names == set(router.HANDLERS)


def test_empty_reply_with_nothing_done_falls_back(handlers):
    assert think(FakeClient(text_reply("")), "hmm") is None


def test_ignored_speech_runs_no_tools_even_if_the_model_asks(handlers):
    client = FakeClient(tool_reply(("add_task", {"target": "x"}), content=IGNORE), text_reply("Done."))
    result = think(client, "so then he added it", follow_up=True)
    assert handlers == []
    assert result.reply == IGNORE


def test_null_target_becomes_empty(handlers):
    client = FakeClient(tool_reply(("add_task", {"target": None})), text_reply("Done."))
    think(client, "add one")
    assert handlers == [("add_task", "")]
