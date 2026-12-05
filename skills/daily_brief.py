from __future__ import annotations

import os
from datetime import date, datetime

from dotenv import load_dotenv
from openai import OpenAI

from core.config import load_user_config
from core.persona import address, part_of_day, persona_prompt, time_context
from skills.tasks import overdue_tasks, tasks_due_on, upcoming_tasks, open_tasks
from skills.projects import active_projects, recommended_project_focus
from skills.reminders import open_reminders, reminders_due_on, upcoming_reminders
from skills.gmail import gmail_digest_data


def _format_list(items) -> str:
    clean = [str(item).strip() for item in items or [] if str(item).strip()]
    if not clean:
        return "nothing configured yet"
    return "; ".join(clean)


def _format_tasks(tasks, limit: int = 4) -> str:
    if not tasks:
        return "none"
    parts = []
    for task in tasks[:limit]:
        due = f" due {task.get('due')}" if task.get("due") else ""
        parts.append(f"{task.get('title')}{due}")
    extra = len(tasks) - limit
    if extra > 0:
        parts.append(f"{extra} more")
    return "; ".join(parts)


def _format_projects(projects, limit: int = 4) -> str:
    if not projects:
        return "nothing configured yet"
    parts = []
    for project in projects[:limit]:
        due = f" due {project.get('due')}" if project.get("due") else ""
        next_action = f", next: {project.get('next_action')}" if project.get("next_action") else ""
        parts.append(f"{project.get('name')}{due}{next_action}")
    extra = len(projects) - limit
    if extra > 0:
        parts.append(f"{extra} more")
    return "; ".join(parts)


def _format_email(messages, limit: int = 3) -> str:
    if not messages:
        return "none"
    parts = []
    for message in messages[:limit]:
        sender = message.get("from") or "unknown sender"
        subject = message.get("subject") or "no subject"
        parts.append(f"{sender}: {subject}")
    extra = len(messages) - limit
    if extra > 0:
        parts.append(f"{extra} more")
    return "; ".join(parts)


def _recommended_focus(overdue, due_today, reminders_today, project_focus: str) -> str:
    if overdue:
        task = overdue[0]
        return f"clear overdue task: {task.get('title')}"
    if due_today:
        task = due_today[0]
        return f"finish today's task: {task.get('title')}"
    if reminders_today:
        reminder = reminders_today[0]
        return f"handle reminder: {reminder.get('title')}"
    if project_focus:
        return project_focus
    return "pick one school task before opening distractions"


AI_TIMEOUT_SECONDS = 10

LABELS = {
    "overdue": "Overdue",
    "due_today": "Due today",
    "reminders_today": "Reminders today",
    "upcoming": "Coming up this week",
    "upcoming_reminders": "Upcoming reminders",
    "email": "Important email",
    "projects": "Active projects",
    "checklist": "Morning checklist",
    "focus": "Focus",
    "courses": "Courses",
    "school_sources": "School sources",
    "open_counts": "Open",
    "recommendation": "Recommended focus",
}

BRIEF_RULES = (
    "Now give the daily brief, spoken aloud, from the system information in the next message. "
    "Greet him for the time of day. Lead with anything overdue or due soon. "
    "Mention only what the information contains, and skip anything routine that doesn't matter today. "
    "End with one recommendation. About 60 to 90 words, plain sentences, no lists. "
    "Invent nothing: no tasks, dates, emails or plans that aren't given."
)


def _plural(count: int, word: str) -> str:
    return f"{count} open {word}{'' if count == 1 else 's'}"


def _merged_projects(user: dict) -> list[dict]:
    configured = [
        {"name": project.get("name"), "status": "active"}
        for project in user.get("projects", []) or []
        if project.get("name") and project.get("status", "active") == "active"
    ]
    memory_projects = active_projects()
    known = {item.get("name") for item in memory_projects}
    return memory_projects + [project for project in configured if project.get("name") not in known]


def brief_facts(today: date | None = None) -> dict[str, str]:
    """Gather today's facts; only sections with something in them are returned."""
    today = today or date.today()
    user = load_user_config()
    routine = user.get("routine", {}) or {}
    school = user.get("school", {}) or {}

    overdue = overdue_tasks()
    due_today = tasks_due_on(today)
    reminders_today = reminders_due_on(today)
    gmail_messages = (gmail_digest_data() or {}).get("messages", [])
    sections = {
        "overdue": (overdue, _format_tasks),
        "due_today": (due_today, _format_tasks),
        "reminders_today": (reminders_today, _format_tasks),
        "upcoming": (upcoming_tasks(), _format_tasks),
        "upcoming_reminders": (upcoming_reminders(), _format_tasks),
        "email": (gmail_messages, _format_email),
        "projects": (_merged_projects(user), _format_projects),
        "checklist": (routine.get("morning_checklist", []), _format_list),
        "focus": (routine.get("daily_focus", []), _format_list),
        "courses": (school.get("courses", []), _format_list),
        "school_sources": (school.get("sources", []), _format_list),
    }
    facts: dict[str, str] = {}
    for key, (items, formatter) in sections.items():
        if [item for item in items or [] if str(item).strip()]:
            facts[key] = formatter(items)
    facts["open_counts"] = f"{_plural(len(open_tasks()), 'task')}, {_plural(len(open_reminders()), 'reminder')}"
    facts["recommendation"] = _recommended_focus(overdue, due_today, reminders_today, recommended_project_focus())
    return facts


def _greeting(now: datetime) -> str:
    part = part_of_day(now)
    if part in {"early morning", "morning"}:
        return "morning"
    if part == "afternoon":
        return "afternoon"
    return "evening"


def plain_brief(facts: dict[str, str], name: str, now: datetime) -> str:
    """The brief without the AI: used when the AI can't be reached."""
    parts = [f"Good {_greeting(now)}, {name}. Today is {now:%A}, {now:%B} {now.day}."]
    sections = [key for key in facts if key not in {"open_counts", "recommendation"}]
    for key in sections:
        parts.append(f"{LABELS[key]}: {facts[key]}.")
    if not sections:
        parts.append("Nothing pressing today.")
    if facts.get("open_counts"):
        parts.append(f"You have {facts['open_counts']}.")
    if facts.get("recommendation"):
        parts.append(f"I'd suggest: {facts['recommendation']}.")
    return " ".join(parts)


def brief_messages(facts: dict[str, str], name: str, form_of_address: str, now: datetime) -> list[dict]:
    system = (
        persona_prompt(name, form_of_address)
        + "\nCurrent time: " + time_context(now)
        + "\n" + BRIEF_RULES
    )
    lines = [f"{LABELS[key]}: {value}" for key, value in facts.items()]
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "System information for today's brief:\n" + "\n".join(lines)},
    ]


def _llm_brief(messages: list[dict]) -> str:
    load_dotenv(override=True)
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return ""
    client = OpenAI(api_key=api_key, timeout=AI_TIMEOUT_SECONDS, max_retries=0)
    response = client.chat.completions.create(
        model=os.getenv("JARVIS_CHAT_MODEL", os.getenv("JARVIS_MODEL", "gpt-4.1-mini")),
        messages=messages,
        temperature=0.9,
        max_tokens=220,
    )
    return (response.choices[0].message.content or "").strip()


def daily_brief(use_llm: bool = True) -> str:
    """The spoken brief. The Control Center passes use_llm=False so page loads stay fast and free."""
    user = load_user_config()
    name = (user.get("profile", {}) or {}).get("name", "there")
    now = datetime.now()
    facts = brief_facts(now.date())
    spoken = ""
    if use_llm:
        try:
            spoken = _llm_brief(brief_messages(facts, name, address(user), now))
        except Exception:
            spoken = ""
    return spoken.strip() or plain_brief(facts, name, now)
