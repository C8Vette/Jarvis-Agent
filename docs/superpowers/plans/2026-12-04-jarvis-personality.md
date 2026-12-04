# Jarvis personality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jarvis speaks as a formal, dry-witted butler-secretary who knows the time of day: the AI phrases chat and the daily brief, and quick actions use varied hand-written lines.

**Architecture:** A new `core/persona.py` holds the voice (persona prompt, time of day, phrasebook). `core/chat.py` and `skills/daily_brief.py` build their AI prompts from it; the skills and `core/assistant.py` take their confirmations from `persona.line()`. The daily brief splits gathering facts (`brief_facts`) from saying them (AI, or the plain fallback).

**Tech Stack:** Python 3.12, openai client (`gpt-4.1-mini`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-jarvis-personality-design.md`

## Global Constraints

- Form of address comes from `profile.address` in `config/user.yaml`, default `sir`.
- Model: `os.getenv("JARVIS_CHAT_MODEL", os.getenv("JARVIS_MODEL", "gpt-4.1-mini"))` for chat and brief.
- Chat replies about 20 words unless asked for more; brief about 60–90 words.
- Never read the clock time aloud unless asked; no film quotes; never call him "Tony".
- Facts (names, titles, due dates) never change wording; error messages stay as they are.
- `_router_missed_command` in `core/assistant.py` must keep matching the router's "I am not sure how to handle that yet" replies (router text is not changed).
- Tests run offline: no test may call OpenAI.
- Run tests with `.venv\Scripts\python.exe -m pytest -q`.

## Review Focus

1. **AI returns an empty or whitespace reply for the brief:** Jarvis says the plain brief, not silence. Test in Task 3.
2. **Nothing to report (no tasks, reminders, email, projects):** the plain brief is still a sensible sentence (greeting plus "nothing pressing"), and the AI prompt carries no empty sections. Test in Task 3.
3. **Midnight and bucket edges (4:59, 5:00, 11:59, 12:00, 17:00, 22:00, 0:30):** each lands in the right part of the day. Test in Task 1.
4. **A task title containing braces, like `fix {config}`:** the phrasebook fills it in literally and doesn't crash. Test in Task 1.
5. **`user.yaml` without `profile.address`:** "sir" is used. Test in Task 1.

---

### Task 1: `core/persona.py`

**Files:**
- Create: `core/persona.py`
- Test: `tests/test_persona.py`

**Interfaces:**
- Produces:
  - `part_of_day(now: datetime) -> str`, one of `"early morning"` (02:00–04:59), `"morning"` (05:00–11:59), `"afternoon"` (12:00–16:59), `"evening"` (17:00–21:59), `"late night"` (22:00–01:59).
  - `time_context(now: datetime) -> str`, e.g. `"Thursday 4 December 2026, 11:42 PM: late night"`.
  - `address(user_config: dict | None = None) -> str`: `profile.address` or `"sir"`; loads `load_user_config()` when `None`.
  - `persona_prompt(name: str, form_of_address: str) -> str`: the system instructions for the voice in the spec, including the anti-goals.
  - `line(key: str, rng: random.Random | None = None, **fields) -> str`: picks a variation from `PHRASEBOOK[key]` and fills it with `str.format(address=..., **fields)` (address taken from `address()` unless passed in `fields`).
  - `PHRASEBOOK: dict[str, list[str]]` with keys, 2–4 lines each: `opened_app` {name}, `opened_site` {url}, `opened_folder` {path}, `opened_file` {path}, `task_added` {title}{due_text}, `task_completed` {title}, `reminder_added` {title}{due_text}, `reminder_completed` {title}, `not_caught`, `ready`, `stand_by`, `greeting`, `thanks`.

- [ ] **Step 1: Write the failing tests** in `tests/test_persona.py`:
  - `test_part_of_day_buckets`: parametrised over `(4,59)->"early morning"`, `(5,0)->"morning"`, `(11,59)->"morning"`, `(12,0)->"afternoon"`, `(17,0)->"evening"`, `(22,0)->"late night"`, `(0,30)->"late night"`.
  - `test_time_context_format`: `time_context(datetime(2026,12,4,23,42)) == "Thursday 4 December 2026, 11:42 PM: late night"`.
  - `test_address_default_and_override`: `address({}) == "sir"`, `address({"profile": {"address": "boss"}}) == "boss"`.
  - `test_line_varies`: over 50 calls with `random.Random(i)`, `line("ready", address="sir")` yields at least 2 distinct strings.
  - `test_line_fills_fields_literally`: `line("task_added", rng=random.Random(0), address="sir", title="fix {config}", due_text=" due 2026-12-05")` contains `"fix {config}"` and `"due 2026-12-05"`.
  - `test_every_key_has_two_to_four_lines`.
  - `test_persona_prompt_mentions_address_and_rules`: contains the address and `"Tony"` (as a prohibition).
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_persona.py -q`. Expected: fails with `ModuleNotFoundError: core.persona`.
- [ ] **Step 3: Implement `core/persona.py`** per the Interfaces block. Format `time_context` by hand (`f"{now:%A} {now.day} {now:%B %Y}, {hour12}:{now:%M} {now:%p}: {part}"`) so there are no leading zeros on Windows.
- [ ] **Step 4: Run the tests again.** Expected: all pass.
- [ ] **Step 5: Commit** `feat(persona): Jarvis's voice, time of day and phrasebook`.

### Task 2: Chat in his voice

**Files:**
- Modify: `core/chat.py`
- Test: `tests/test_chat_persona.py`

**Interfaces:**
- Consumes: `persona_prompt`, `time_context`, `address`, `line` from Task 1.
- Produces: `build_chat_messages(prompt: str, history: Iterable[object], now: datetime, user_config: dict) -> list[dict]`. The system message is `persona_prompt(name, address(user_config))` plus `"\nCurrent time: " + time_context(now)`, then the last 6 turns, then the prompt. `_llm_chat_response` uses it, with temperature 0.7 and max_tokens 140.

- [ ] **Step 1: Write the failing tests:**
  - `test_chat_system_prompt_has_persona_and_time`: `build_chat_messages("hi", [], datetime(2026,12,4,23,42), {"profile": {"name": "Ethan"}})[0]["content"]` contains `"Ethan"`, `"sir"` and `"late night"`.
  - `test_chat_keeps_last_six_turns`: 8 fake turns (objects with `user_text` and `response`) give 12 history messages plus system plus user (14).
  - `test_local_greeting_is_in_voice`: `_local_chat_response("hey")` is non-empty, never `"Hey Ethan. I'm listening."`.
  - `test_local_thanks`: `_local_chat_response("thank you")` is one of `PHRASEBOOK["thanks"]` filled with the address.
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_chat_persona.py -q`. Expected: fails on the missing `build_chat_messages`.
- [ ] **Step 3: Implement.** Rewrite `LOCAL_CHAT_RESPONSES` in his voice (same keys, one line each is fine, they're rare). Greetings use `line("greeting")`; thanks use `line("thanks")`. The fallback strings when the LLM can't be reached stay plain but drop "I'm here with you".
- [ ] **Step 4: Run the tests.** Expected: pass.
- [ ] **Step 5: Commit** `feat(chat): speak with Jarvis's persona and the time of day`.

### Task 3: Daily brief

**Files:**
- Modify: `skills/daily_brief.py`
- Test: `tests/test_daily_brief.py`

**Interfaces:**
- Consumes: `persona_prompt`, `time_context`, `part_of_day`, `address` from Task 1.
- Produces:
  - `brief_facts(today: date | None = None) -> dict[str, str]`: ordered sections, **only the non-empty ones**. Keys, in this order: `overdue`, `due_today`, `reminders_today`, `upcoming`, `upcoming_reminders`, `email`, `projects`, `checklist`, `focus`, `courses`, `school_sources`, then always `open_counts` ("N open tasks, M open reminders") and `recommendation` (from `_recommended_focus`). Values use the existing `_format_*` helpers.
  - `plain_brief(facts: dict[str, str], name: str, now: datetime) -> str`: `"Good {greeting}, {name}. "` plus one sentence per section with a fixed label (e.g. `"Overdue: ..."`), ending `"I'd suggest: {recommendation}."`. When only `open_counts` and `recommendation` exist, it says `"Nothing pressing today."` before the suggestion. `greeting` is morning, afternoon or evening (late night and early morning use "evening" and "morning").
  - `brief_messages(facts: dict[str, str], name: str, form_of_address: str, now: datetime) -> list[dict]`: system = persona plus time plus the brief rules from the spec (greet by time of day, lead with overdue or due soon, mention only what's given, end with one recommendation, 60–90 words, invent nothing); user = the facts as `"label: value"` lines under `"System information for today's brief:"`.
  - `_llm_brief(messages: list[dict]) -> str`: the OpenAI call, temperature 0.9, max_tokens 220. Tests monkeypatch it.
  - `daily_brief() -> str`: gathers facts, tries `_llm_brief`, returns `plain_brief` if it raises or returns blank.

- [ ] **Step 1: Write the failing tests** (monkeypatch the data sources in `skills.daily_brief`: `overdue_tasks`, `tasks_due_on`, `upcoming_tasks`, `open_tasks`, `reminders_due_on`, `upcoming_reminders`, `open_reminders`, `active_projects`, `recommended_project_focus`, `gmail_digest_data`, `load_user_config`):
  - `test_brief_facts_skips_empty_sections`: one overdue task "Essay" due 2026-12-01, everything else empty, so the keys are exactly `["overdue", "open_counts", "recommendation"]`.
  - `test_brief_prompt_contains_every_fact_and_no_empty_section`: with an overdue task, an email from "Coach" subject "Practice moved", and a project "Jarvis", the user message contains "Essay", "Coach", "Practice moved" and "Jarvis", and not "nothing configured" / "none" / "Courses".
  - `test_brief_falls_back_when_llm_fails`: `_llm_brief` raises `RuntimeError`, so `daily_brief()` starts with "Good " and contains "Essay".
  - `test_brief_falls_back_when_llm_blank`: `_llm_brief` returns `"  "`, with the same result as above.
  - `test_brief_uses_llm_text`: `_llm_brief` returns "Good evening, sir. Essay is overdue.", and `daily_brief()` returns exactly that.
  - `test_plain_brief_nothing_pressing`: facts with only `open_counts` and `recommendation` contain "Nothing pressing today." and not "none".
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_daily_brief.py -q`. Expected: fails on the missing `brief_facts`.
- [ ] **Step 3: Implement** per the Interfaces block. `_format_list` and `_format_projects` keep returning their old empty text but `brief_facts` checks emptiness on the raw lists, not the strings.
- [ ] **Step 4: Run the tests.** Expected: pass.
- [ ] **Step 5: Commit** `feat(brief): AI-phrased daily brief from facts, plain fallback without empty sections`.

### Task 4: Quick confirmations and canned lines

**Files:**
- Modify: `skills/system.py:24,33`, `skills/browser.py:19`, `skills/file_actions.py:41,57`, `skills/tasks.py:97,136`, `skills/reminders.py:29,72`, `core/assistant.py` (the "did not catch", "stand by" and "ready" lines)
- Test: `tests/test_confirmations.py`

**Interfaces:**
- Consumes: `line` from Task 1. Each success return becomes `line("<key>", ...)` with the fields listed in Task 1. Task and reminder IDs are dropped from these confirmations (lists elsewhere keep them). Error returns are untouched.

- [ ] **Step 1: Write the failing tests:**
  - `test_add_task_confirmation_in_voice`: monkeypatch `skills.tasks.load_tasks` (returns `[]`), `save_tasks` (no-op) and `next_task_id` (returns 7); `add_task("Essay due 2026-12-05")` contains "Essay" and "2026-12-05", and doesn't contain "task 7".
  - `test_complete_reminder_confirmation_in_voice`: monkeypatch `skills.reminders.load_reminders` (one open reminder id 3, title "Call coach") and `save_reminders`; `complete_reminder("coach")` contains "Call coach" and doesn't start with "Completed reminder".
  - `test_assistant_empty_input_in_voice`: `AssistantSession().process_text("   ")` is in `PHRASEBOOK["not_caught"]` (filled).
  - `test_router_missed_detection_still_works`: `_router_missed_command("I am not sure how to handle that yet. Reason: x")` is True, and `_router_missed_command(line("ready", address="sir"))` is False for every variation.
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_confirmations.py -q`. Expected: the voice tests fail; the detection test passes.
- [ ] **Step 3: Replace the success returns and the assistant lines** with `line(...)`.
- [ ] **Step 4: Run the whole suite** with `.venv\Scripts\python.exe -m pytest -q`. Expected: all pass, including the existing Sentinel tests.
- [ ] **Step 5: Commit** `feat(voice): varied in-character confirmations for quick actions`.

### Task 5: Setting and live check

**Files:**
- Modify: `config/user.yaml` (add `address: "sir"` under `profile`), `README.md` (one line on `profile.address`)

- [ ] **Step 1: Add the setting and the README line.**
- [ ] **Step 2: Live check:** run `.venv\Scripts\python.exe -c "from skills.daily_brief import daily_brief; print(daily_brief())"` and one chat reply through `core.chat.chat_response("how's my evening looking?", [])`. Expected: in character, about 60–90 words for the brief, no invented items.
- [ ] **Step 3: Restart Jarvis** (`scripts\start_jarvis_background.ps1` after stopping the voice process) so the voice loop uses the new code.
- [ ] **Step 4: Commit** `docs: profile.address setting`.
