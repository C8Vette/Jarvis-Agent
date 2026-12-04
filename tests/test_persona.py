import random
from datetime import datetime

import pytest

from core.persona import PHRASEBOOK, address, line, part_of_day, persona_prompt, time_context


@pytest.mark.parametrize(
    "hour, minute, expected",
    [
        (4, 59, "early morning"),
        (5, 0, "morning"),
        (11, 59, "morning"),
        (12, 0, "afternoon"),
        (17, 0, "evening"),
        (22, 0, "late night"),
        (0, 30, "late night"),
    ],
)
def test_part_of_day_buckets(hour, minute, expected):
    assert part_of_day(datetime(2026, 12, 4, hour, minute)) == expected


def test_time_context_format():
    assert time_context(datetime(2026, 12, 4, 23, 42)) == "Friday 4 December 2026, 11:42 PM: late night"


def test_address_default_and_override():
    assert address({}) == "sir"
    assert address({"profile": {"name": "Ethan"}}) == "sir"
    assert address({"profile": {"address": "boss"}}) == "boss"


def test_line_varies():
    lines = {line("ready", rng=random.Random(i), address="sir") for i in range(50)}
    assert len(lines) >= 2


def test_line_fills_fields_literally():
    text = line(
        "task_added",
        rng=random.Random(0),
        address="sir",
        title="fix {config}",
        due_text=" due 2026-12-05",
    )
    assert "fix {config}" in text
    assert "due 2026-12-05" in text


def test_every_key_has_two_to_four_lines():
    for key, variations in PHRASEBOOK.items():
        assert 2 <= len(variations) <= 4, key


def test_persona_prompt_mentions_address_and_rules():
    prompt = persona_prompt("Ethan", "sir")
    assert "Ethan" in prompt
    assert '"sir"' in prompt
    assert "Tony" in prompt
