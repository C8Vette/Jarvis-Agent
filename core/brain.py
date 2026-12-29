"""Jarvis's brain: one AI that talks, offers or acts, through the same actions and rules as the router.

Each turn is one model call with the actions as tools. If the model calls tools, they run
through router._execute_action (permissions and the audit log apply), the results go back
to the model, and it answers from what actually happened. See
docs/superpowers/specs/2026-12-15-jarvis-brain-design.md.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime

from dotenv import load_dotenv
from openai import OpenAI

import core.router as router
from core.actions import ACTION_REGISTRY
from core.chat import IGNORE, IGNORE_RULE, history_messages
from core.config import load_user_config
from core.llm_router import get_available_context
from core.persona import address, persona_prompt, time_context
from skills.daily_brief import BRIEF_RULES, daily_brief

MAX_TOOL_ROUNDS = 3
MAX_TOKENS = 300
TEMPERATURE = 0.6

_now = time.monotonic

ACTING_RULES = """
How you act:
- When he asks or tells you to do something, use your tools straight away.
- When he only mentions something you could help with, offer it in one short question and do not use a tool.
- When he accepts your last offer ("yes", "go ahead", "please"), do it.
- You may use several tools for one request.
- Answer from the tool results. If one failed or was blocked, say so plainly; never claim it worked.
- After acting, reply as briefly as a butler confirming it: one short sentence. Use a tool's own reply when it says everything.
- You cannot do anything that has no tool. Say so briefly rather than offering it.
""".strip()

# When to use each tool and what goes in `target`. Rewritten from the old router's rules.
NO_TARGET = " Leave target empty."
TOOL_HINTS = {
    "open_website": " Use for configured websites (email, Gmail, GitHub, Moodle and so on) or a direct URL. Target: the site's configured name, or the URL.",
    "open_app": " Use for local Windows applications. Target: the app's configured name.",
    "search_files": " Use to find a local file by name. Target: words from the file name.",
    "open_folder": " Target: the folder name, for example downloads, documents or desktop.",
    "open_file": " Opens the best-matching file. Target: words from the file name.",
    "daily_brief": (
        " Use when he asks what to focus on, for his daily or morning brief, or what schoolwork he has."
        + NO_TARGET
        + " It returns plain facts. Speak them as the brief, in about 60 to 90 words: "
        + BRIEF_RULES
    ),
    "add_task": " Use when he asks you to add, remember or track a task. Target: the task text, with any due date in words (for example \"essay due friday\").",
    "list_tasks": " Use when he asks what tasks he has." + NO_TARGET,
    "complete_task": " Target: the task number or words from its title.",
    "add_reminder": " Use when he asks to be reminded. Target: the reminder text, with its date or time in words.",
    "list_reminders": NO_TARGET,
    "complete_reminder": " Target: the reminder number or words from its text.",
    "gmail_connect": " Use only when he asks to connect or authorize Gmail." + NO_TARGET,
    "gmail_digest": " Use to check email or read important emails." + NO_TARGET,
    "gmail_status": " Use when he asks whether Gmail is connected." + NO_TARGET,
    "add_project": " Target: the project name.",
    "list_projects": NO_TARGET,
    "set_project_status": " Target: \"<project> to <status>\".",
    "set_project_next_action": " Target: \"<project> to <next action>\".",
    "set_tts_provider": " Target: elevenlabs, voicestudio (Voice Studio, the voice app on this PC), windows or local.",
    "set_tts_enabled": " Mutes or unmutes your spoken replies. Target: on or off.",
    "tts_status": NO_TARGET,
    "set_elevenlabs_voice": " Target: the configured voice name.",
    "learn_voice": " Use only when he asks you to learn or relearn his voice." + NO_TARGET,
    "forget_voice": " Use only when he clearly asks you to forget his voice." + NO_TARGET,
    "set_voice_id": " Voice ID means answering only him. Target: on or off.",
    "set_guest_mode": " Use when he says he has guests, or that they have left. Target: on or off.",
    "set_assistant_mode": " Target: command, conversation, push_to_talk or assist.",
    "assistant_mode_status": NO_TARGET,
    "search_web": " Opens a browser search. Target: the search query.",
    "search_youtube": " Opens a YouTube search. Target: the search query.",
    "create_operator_job": " Queues a larger supervised job. Target: what the job is.",
    "list_operator_jobs": NO_TARGET,
    "operator_status": " Target: the job id or name.",
    "cancel_operator_job": " Target: the job id or name.",
    "sentinel_go": " The Sentinel is your on-screen body, a floating eye. Target: top_right, top_left, bottom_right, bottom_left, default, or a saved spot's name.",
    "sentinel_stay": " Keeps your on-screen body where it is." + NO_TARGET,
    "sentinel_wander": " Lets your on-screen body roam." + NO_TARGET,
    "sentinel_hide": " Hides your on-screen body." + NO_TARGET,
    "sentinel_show": " Brings your on-screen body back." + NO_TARGET,
}

# The brain gets the plain fact brief and phrases it itself, so there's no second AI call.
HANDLER_OVERRIDES = {"daily_brief": lambda _target: daily_brief(use_llm=False)}


@dataclass
class BrainResult:
    reply: str
    actions: list[tuple[str, str, str]] = field(default_factory=list)  # (name, target, result)


def tool_specs() -> list[dict]:
    specs = []
    for name in router.HANDLERS:
        definition = ACTION_REGISTRY.get(name)
        description = (definition.description if definition else name.replace("_", " ").capitalize() + ".")
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description + TOOL_HINTS.get(name, ""),
                    "parameters": {
                        "type": "object",
                        "properties": {"target": {"type": "string"}},
                        "required": [],
                    },
                },
            }
        )
    return specs


def system_prompt(follow_up: bool, now: datetime, user_config: dict) -> str:
    name = (user_config.get("profile", {}) or {}).get("name") or "the user"
    prompt = (
        persona_prompt(name, address(user_config))
        + "\nCurrent time: " + time_context(now)
        + "\n" + get_available_context().strip()
        + "\n" + ACTING_RULES
    )
    if follow_up:
        prompt += IGNORE_RULE + " Never use a tool for speech that isn't meant for you."
    return prompt


def _make_client() -> OpenAI | None:
    load_dotenv(override=True)
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    return OpenAI(api_key=api_key, max_retries=0)


def _model() -> str:
    return os.getenv("JARVIS_CHAT_MODEL", os.getenv("JARVIS_MODEL", "gpt-4.1-mini"))


def _target(arguments: str) -> str:
    try:
        value = json.loads(arguments or "{}")
    except (TypeError, ValueError):
        return ""
    if not isinstance(value, dict):
        return ""
    target = value.get("target")
    if target is None:
        return ""
    return target if isinstance(target, str) else str(target)


def _run_tool(name: str, target: str, text: str) -> str | None:
    """The tool's result string, or None for a tool Jarvis doesn't have."""
    handler = HANDLER_OVERRIDES.get(name) or router.HANDLERS.get(name)
    if name not in router.HANDLERS or handler is None:
        return None
    return router._execute_action(name, target, text, handler)


def think(text: str, history: list, follow_up: bool, deadline: float, client=None) -> BrainResult | None:
    """One turn. Returns None when Jarvis should fall back to the old path (no AI, or it failed before acting)."""
    if client is None:
        client = _make_client()
        if client is None:
            return None

    messages = [
        {"role": "system", "content": system_prompt(follow_up, datetime.now(), load_user_config())},
        *history_messages(history),
        {"role": "user", "content": text},
    ]
    actions: list[tuple[str, str, str]] = []
    tools = tool_specs()

    def from_results() -> BrainResult | None:
        if not actions:
            return None
        return BrainResult(" ".join(result for _, _, result in actions), actions)

    for round_number in range(MAX_TOOL_ROUNDS + 1):
        remaining = deadline - _now()
        if remaining <= 0:
            return from_results()
        request = {
            "model": _model(),
            "messages": messages,
            "tools": tools,
            "max_tokens": MAX_TOKENS,
            "temperature": TEMPERATURE,
            "timeout": remaining,
        }
        if round_number == MAX_TOOL_ROUNDS:
            request["tool_choice"] = "none"
        try:
            response = client.chat.completions.create(**request)
        except Exception:
            return from_results()

        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        if IGNORE in (message.content or "") and not actions:
            return BrainResult(IGNORE, [])  # not meant for him: never act on it, whatever else it asked for
        if not tool_calls or round_number == MAX_TOOL_ROUNDS:
            reply = (message.content or "").strip()
            if IGNORE in reply and not actions:
                return BrainResult(IGNORE, [])
            reply = reply.replace(IGNORE, "").strip()
            if not reply:
                return from_results()  # nothing to say and nothing done: fall back
            return BrainResult(reply, actions)

        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    {"id": call.id, "type": "function", "function": {"name": call.function.name, "arguments": call.function.arguments}}
                    for call in tool_calls
                ],
            }
        )
        for call in tool_calls:
            name = call.function.name
            target = _target(call.function.arguments)
            result = _run_tool(name, target, text)
            if result is None:
                result = f"Unknown tool '{name}'; nothing was run."
            else:
                actions.append((name, target, result))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    return from_results()
