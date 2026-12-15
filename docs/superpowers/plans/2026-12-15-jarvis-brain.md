# Jarvis Brain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One AI brain per turn that chats, offers or acts (several actions per turn) through the existing actions and permission rules.

**Architecture:** A new `core/brain.py` runs an OpenAI tool-calling loop whose tools are the router's action handlers, run through the existing `_execute_action`. `AssistantSession.process_text` calls it after stop phrases, pending questions and a narrow fast path, and falls back to today's path only when no tool ran. In the voice process, confirm-first actions become a spoken question that code (not the AI) confirms.

**Tech Stack:** Python 3.12, openai client (chat completions with tools), pytest with fake clients.

**Spec:** `docs/superpowers/specs/2026-12-15-jarvis-brain-design.md`

## Global Constraints

- No new dependencies. Tests run offline: no test may call OpenAI.
- Model: `JARVIS_CHAT_MODEL`, else `JARVIS_MODEL`, else `gpt-4.1-mini`. No retries (`max_retries=0`).
- Whole turn deadline 15 seconds (`TURN_SECONDS = 15.0`); each AI call's `timeout` is what is left.
- At most 3 tool rounds (`MAX_TOOL_ROUNDS = 3`); final reply `max_tokens=300`.
- Last 6 turns of history; history survives a new wake for 5 minutes (`HISTORY_TTL_SECONDS = 300`).
- Pending questions keep the existing 5-minute expiry; a stop phrase clears them.
- Spoken yes-list (checked by code): "yes", "yeah", "yep", "yes please", "go ahead", "do it", "please", "confirm", "sure".
- `assist` mode never calls the brain. Every action goes through `_execute_action` (permissions + audit log).
- The repo is public: no keys in code, tests or docs.

## Review Focus

- A tool call with malformed JSON arguments → runs with an empty target, never crashes the turn. (Task 3)
- The model returns tool calls, then empty text → Jarvis speaks the tool results. (Task 3)
- Earlier `[not for me]` turns are left out of the history sent to the brain, so room noise doesn't steer it. (Task 3)
- A waiting "What task should I add?" is answered by the pending handler, not the brain. (Task 4)
- "yes" after a confirmation has expired (over 5 minutes) does not run the action. (Task 2)

---

### Task 1: Router plumbing (handler table, confirmed bypass, fast path, timeouts)

**Files:**
- Modify: `core/router.py`, `core/safety.py`, `core/llm_router.py`, `core/chat.py`
- Test: `tests/test_brain_router.py`

**Interfaces:**
- Produces:
  - `router.HANDLERS: dict[str, Callable[[str], str]]`: today's inline handler dict, moved to module level.
  - `router._execute_action(action, target, command, handler, confirmed: bool = False) -> str`
  - `router._dispatch_action(action, target, command, confirmed: bool = False) -> str`
  - `safety.check_action(action, detail="", confirmed: bool = False) -> tuple[bool, str]`: a `REQUIRE_CONFIRMATION` action with `confirmed=True` is allowed without asking. A confirmer may now return a `str`: treated as not allowed, with that string as the message.
  - `router.fast_route(command: str) -> str | None`
  - `router.route_command(command, allow_llm=True, timeout: float = 10.0)`, passing `timeout` to `llm_route(command, timeout=...)`; `llm_route` builds its client with `timeout` and `max_retries=0`.
  - `chat.chat_response(prompt, history, allow_llm=True, timeout: float = 10.0)`.
  - `chat.history_messages(history, limit=6) -> list[dict]`: the user/assistant pairs `build_chat_messages` builds today, skipping turns whose response is `IGNORE`.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("text,action,target", [
    ("open spotify", "open_app", "spotify"),          # use a key from the real device config
    ("Launch Spotify please", "open_app", "spotify"),
    ("start spotify, Jarvis", "open_app", "spotify"),
    ("open my downloads", "open_folder", "downloads"),
    ("daily brief", "daily_brief", ""),
    ("hide", "sentinel_hide", ""),
])
def test_fast_route_matches_whole_commands(monkeypatch, text, action, target): ...
    # monkeypatch router._dispatch_action to record calls; assert recorded == [(action, target)]

@pytest.mark.parametrize("text", [
    "don't open spotify",
    "should I open spotify later?",
    "I was going to open spotify and listen to something while I study",
    "open spotify and add a task to call mum",
])
def test_fast_route_skips_everything_else(monkeypatch, text):
    assert router.fast_route(text) is None   # and nothing dispatched

def test_confirmed_runs_a_confirm_first_action_without_asking(monkeypatch):
    # permissions: add_task under require_confirmation; safety.confirmer raises if called
    # router._dispatch_action("add_task", "x", "x", confirmed=True) runs the handler

def test_confirmer_string_is_returned_and_action_not_run(monkeypatch):
    # safety.confirmer = lambda a, d: "Shall I?"; dispatch returns "Shall I?"; handler not called

def test_history_messages_skip_ignored_turns(): ...
```

Tests pick the app key from `load_device_config()["apps"]` (skip if none configured) rather than hard-coding Spotify.

- [ ] **Step 2: Run, expect failures** — `.venv/Scripts/python.exe -m pytest tests/test_brain_router.py -q`: FAIL (no `fast_route`, no `confirmed`).

- [ ] **Step 3: Implement.**
  - `fast_route`: lower-case, collapse spaces, strip trailing `.!?,` and a trailing "please" / "jarvis" (repeatable). Then match:
    - a whole `_FOLDER_PHRASES` key;
    - `_route_sentinel`;
    - a whole phrase in `_BRIEF_PHRASES`, the brief phrase set lifted out of `_local_route` into a constant `_local_route` also uses;
    - `^(?:open|launch|start)\s+(?:up\s+)?(?P<name>.+)$` where `name` equals a configured website key (checked first) or app key.
  - Otherwise return `None`.

- [ ] **Step 4: Run** `.venv/Scripts/python.exe -m pytest -q` — all pass, old tests included.

- [ ] **Step 5: Commit** `feat(brain): handler table, confirmed bypass, fast path, router timeouts`

### Task 2: Spoken confirmation

**Files:**
- Create: `core/confirm.py`
- Modify: `core/conversation.py`
- Test: `tests/test_spoken_confirm.py`

**Interfaces:**
- Consumes: `safety.confirmer`, `router._dispatch_action(..., confirmed=True)`.
- Produces:
  - `confirm.is_yes(text: str) -> bool`: strips punctuation, "jarvis" and "sir", then checks a whole-phrase match against the yes-list.
  - `confirm.spoken_confirmer(action: str, detail: str) -> str`:
    - For `gmail_connect`, returns a line that it's best done from the Control Center, with nothing pending.
    - Otherwise calls `set_pending("confirm_action", prompt, {"action": action, "target": detail})` and returns the prompt: "I need your go-ahead for that, {address}: {action with spaces} {detail}. Shall I?"
  - `confirm.use_spoken_confirmation() -> None`: sets `safety.confirmer = spoken_confirmer`.
  - `conversation.handle_pending` gains a `confirm_action` branch:
    - on `is_yes(text)`, returns `dispatch(action, target, command, confirmed=True)`;
    - otherwise clears it and returns `None`, so the utterance is handled normally.

- [ ] **Step 1: Failing tests**
  - `test_confirm_first_runs_only_after_spoken_yes`: add_task needs confirmation and spoken confirmation is on. Dispatch returns the question and the handler doesn't run. Then `route_command("yeah")` runs it once.
  - `test_anything_else_cancels_the_confirmation`: after the question, `handle_pending("what time is it", dispatch)` is `None`, the handler is never run, and `pending_summary() == ""`.
  - `test_expired_confirmation_does_not_run`: move `created_at` back 301 s. Then "yes" doesn't run it.
  - `test_gmail_connect_by_voice_points_to_control_center`: the reply mentions "Control Center", `gmail_connect` isn't called, and nothing is pending.
  - `test_blocked_action_never_runs`: add_task is in `blocked`, so the handler isn't run and the reply starts "Blocked".
  - `test_is_yes`: "Yes, Jarvis." True, "go ahead sir" True, "yes but later" False, "no" False.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Full suite passes.**
- [ ] **Step 5: Commit** `feat(brain): spoken yes confirms confirm-first actions by voice`

### Task 3: The brain

**Files:**
- Create: `core/brain.py`
- Test: `tests/test_brain.py`, which holds a `FakeClient` that returns scripted responses and records each `create(**kwargs)`. Responses are built from `types.SimpleNamespace` with `choices[0].message.content` and `.tool_calls` (each with `id` and `function.name` / `function.arguments`).

**Interfaces:**
- Consumes: `router.HANDLERS`, `router._execute_action`, `chat.history_messages`, `chat.IGNORE`, `chat.IGNORE_RULE`, `persona.persona_prompt/address/time_context`, `llm_router.get_available_context`, `actions.ACTION_REGISTRY`, `daily_brief.BRIEF_RULES`.
- Produces:
  - `@dataclass BrainResult(reply: str, actions: list[tuple[str, str, str]])`, where each action is (name, target, result).
  - `brain.think(text: str, history: list, follow_up: bool, deadline: float, client=None) -> BrainResult | None`
    - Returns `None` (meaning "fall back") when there is no client or the AI fails before any tool has run.
  - `brain._make_client() -> OpenAI | None`: loads `.env`; `None` with no `OPENAI_API_KEY`; else `OpenAI(api_key=..., max_retries=0)`.
  - `brain._now = time.monotonic` (a module attribute, so tests can move the clock).
  - `brain.tool_specs() -> list[dict]`: one function tool per `HANDLERS` key.
    - The description is the registry description plus a hint from `TOOL_HINTS[name]`: when to use it and what goes in `target`. The hints are the `llm_router.SYSTEM_PROMPT` rules, rewritten.
    - Parameters: `{"target": string}`, not required.
    - `daily_brief`'s hint includes `BRIEF_RULES` and says to speak about 60–90 words.
  - `brain.system_prompt(follow_up: bool, now, user_config) -> str`: persona + time + available context + offer-first rules + action style, plus `IGNORE_RULE` only when `follow_up`.

Offer-first and style rules (exact copy):
```
How you act:
- When he asks or tells you to do something, use your tools straight away.
- When he only mentions something you could help with, offer it in one short question and do not use a tool.
- When he accepts your last offer ("yes", "go ahead", "please"), do it.
- You may use several tools for one request.
- Answer from the tool results. If one failed or was blocked, say so plainly; never claim it worked.
- After acting, reply as briefly as a butler confirming it: one short sentence. Use a tool's own reply when it says everything.
- You cannot do anything that has no tool. Say so briefly rather than offering it.
```

- [ ] **Step 1: Failing tests** (all with `FakeClient`; `HANDLERS` patched with recording fakes):
  - `test_chat_only_reply`: no tool calls, so the reply is the text and `actions == []`.
  - `test_one_action_result_reaches_the_model`: a tool call `open_app {"target":"moodle"}`, then text. The handler is called once with "moodle", and the second `create` call's messages contain a `tool` message with the handler's return string.
  - `test_two_actions_in_one_turn`: two tool calls in one round, so both handlers run in order.
  - `test_failed_action_is_reported`: the handler raises, so the tool message starts "Failed to run". If the next call also fails, `reply` is that failure string.
  - `test_blocked_tool_does_not_run`: blocked by permissions, so the handler isn't called and the tool message starts "Blocked".
  - `test_tool_round_limit`: the fake always asks for a tool. The handler runs exactly 3 times, and the 4th `create` has `tool_choice == "none"`.
  - `test_unknown_tool_is_refused`: `rm_rf`, so no handler runs and the tool message says it is unknown.
  - `test_ai_failure_before_any_tool_returns_none`: the first `create` raises, so the result is `None`.
  - `test_ai_failure_after_a_tool_does_not_rerun`: round 1 is a tool, round 2 raises. The result isn't `None`, the reply is the tool result, and the handler is called once.
  - `test_no_key_means_no_network`: delete `OPENAI_API_KEY`, patch `brain.load_dotenv` to a no-op and `brain.OpenAI` to raise. `think(...)` is `None`.
  - `test_deadline`: the fake advances `brain._now` by 6 s per call. No call starts after the deadline, each call's `timeout` is at most the remaining time, and the reply falls back to tool results.
  - `test_ignore_reply_runs_no_tools`: content `[not for me]` with `follow_up=True` gives `reply == IGNORE`.
  - `test_ignore_rule_only_on_follow_up`: `IGNORE` is in `system_prompt(True, …)` and not in `system_prompt(False, …)`.
  - `test_malformed_arguments_use_empty_target`: arguments `"{oops"` mean the handler is called with "".
  - `test_empty_final_text_speaks_tool_results`.
  - `test_daily_brief_tool_uses_plain_brief`: patch `skills.daily_brief.daily_brief` and assert it is called with `use_llm=False`.
  - `test_history_skips_ignored_turns`: a history turn with response `IGNORE` doesn't appear in the messages.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement `think`.**
  - Each round, `timeout = deadline - _now()`. If that is ≤ 0, stop.
  - Rounds 1–3 pass `tools=tool_specs()`. A 4th call passes `tool_choice="none"`.
  - Run each tool call through `_execute_action(name, target, text, handler)`; unknown names get "Unknown tool '<name>'; nothing was run." Append the assistant message (with `tool_calls`), then one `tool` message per call.
  - The final reply is the stripped text.
    - If it is empty, or the loop stopped early, use `" ".join(results)`.
    - If it is `IGNORE` and no tool ran, return `IGNORE`.
  - Each call uses `max_tokens=300` and `temperature=0.6`.
- [ ] **Step 4: Full suite passes.**
- [ ] **Step 5: Commit** `feat(brain): one AI brain that talks and acts through Jarvis's actions`

### Task 4: Wire the brain into the session

**Files:**
- Modify: `core/assistant.py`, `tests/conftest.py`
- Test: `tests/test_brain_session.py`

**Interfaces:**
- Consumes: `brain.think`, `router.fast_route`, `conversation.handle_pending/clear_pending`, `router._dispatch_action`.
- Produces:
  - `AssistantTurn.at: float` (monotonic).
  - `assistant.recent_turns(now: float | None = None) -> list[AssistantTurn]`: the last 6 turns from this process that are under 300 s old.
  - `assistant.TURN_SECONDS = 15.0`.
  - `process_text` order: empty → stop (also `clear_pending()`) → if `mode.use_llm_router`: pending → `fast_route` → `brain.think` → classic fallback; else classic.
  - Classic is today's body, with `timeout = deadline - now` passed to `route_command`/`chat_response`, and `allow_llm=False` when under 2 s remain.
  - `follow_up = bool(self.turns) and self.turns[-1].source == "voice"`.
  - Turn intent is `"brain"`, `"fast"`, `"pending"` or the classic decision kind.
- conftest: an autouse fixture patches `core.brain._make_client` to return `None`, so existing tests take the classic path and never touch the network. It also empties the shared turn store and clears pending.

- [ ] **Step 1: Failing tests**
  - `test_fast_path_does_not_call_the_ai`: "open <app>" means `brain.think` (patched to raise) isn't called.
  - `test_assist_mode_never_calls_the_brain`.
  - `test_long_sentence_goes_to_the_brain`: the patched `think` returns `BrainResult("Shall I open Moodle, sir?", [])`, and that is the reply.
  - `test_brain_none_falls_back_to_classic`.
  - `test_pending_task_question_bypasses_the_brain`: `set_pending("add_task", …)`, then "buy milk" is added and `think` isn't called.
  - `test_stop_phrase_clears_pending`.
  - `test_history_survives_a_new_wake_within_5_minutes`: session A has one turn. A new session B's `think` receives it in `history`, with `follow_up=False`. After 301 s, `history` is empty.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Full suite passes.**
- [ ] **Step 5: Commit** `feat(brain): sessions use the brain, with fast path, pending and fallback`

### Task 5: Voice loop (question keeps the mic open, spoken confirmation)

**Files:**
- Modify: `core/voice.py`
- Test: `tests/test_voice_brain.py`

**Interfaces:**
- Consumes: `confirm.use_spoken_confirmation`.
- Produces:
  - `_run_conversation_session(stream, settings, speech_threshold, speaker, mode_name: str | None = None)` is used for every wake in `run_voice_loop`, command mode included, with a new session per wake.
    - When the last reply ends with "?" and the turn limit is reached, the limit grows by one, once.
    - The "say stop listening" hint prints only for continuous modes.
  - `run_voice_loop` and `run_push_to_talk_loop` call `use_spoken_confirmation()` at start.
  - Push-to-talk keeps one session per Enter press, and it sees the cross-wake history through the brain.

- [ ] **Step 1: Failing tests** (fake `AssistantSession` via `monkeypatch.setattr(voice, "AssistantSession", Fake)`, as in `test_voice_session_timeout.py`):
  - `test_question_keeps_mic_open_in_command_mode`: the replies are "Shall I open Moodle, sir?" then "Done, sir.". Both utterances are handled, and a third isn't heard.
  - `test_no_question_means_one_turn_in_command_mode`.
  - `test_extra_turn_given_once`: two questions in a row in command mode still mean only 2 turns.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Full suite passes.**
- [ ] **Step 5: Commit** `feat(voice): listen for an answer after a question; spoken confirmations`

### Task 6: README and live check

**Files:** Modify `README.md` (a "## How Jarvis thinks" section: brain, offer-first, fast path, spoken yes, fallback, cost note).

- [ ] **Step 1:** Write the section.
- [ ] **Step 2:** Live check against the real API from a script in the scratchpad, never committed, with these four cases:
  1. "I'm waiting to hear back on my grades for Moodle" → an offer, no tool run.
  2. "yeah" → Moodle opens.
  3. "add a task to email my professor and remind me Friday" → two actions.
  4. "open Spotify" → fast path.
- [ ] **Step 3: Commit** `docs: how Jarvis's brain works`
