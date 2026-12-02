"""Voice actions for the Sentinel desktop body."""
from __future__ import annotations

import re
import subprocess
import sys

from core.config import ROOT
from sentinel.link import is_running, send_command
from sentinel.settings import CORNERS, SentinelSettings, load_sentinel_settings

OFF = "The Sentinel is turned off in settings, sir."
NOT_RUNNING = "The Sentinel isn't running. Say 'come back' to bring him up."
UNKNOWN_SPOT = "I don't know that spot, sir."

_FILLER = {"the", "your", "corner", "spot", "to", "over", "of", "screen", "my", "a"}
_VERTICAL = {"top": "top", "upper": "top", "bottom": "bottom", "lower": "bottom"}
_HORIZONTAL = {"left", "right"}


def normalize_spot(phrase: str, settings: SentinelSettings) -> str | None:
    exact = str(phrase).strip().lower()
    if exact == "default" or exact in CORNERS:
        return exact
    text = re.sub(r"[^\w\s]", " ", str(phrase).lower()).replace("_", " ")
    words = text.split()
    if not words:
        return None
    if words in (["home"], ["corner"], ["your", "corner"], ["my", "corner"]):
        return "default"

    joined = " ".join(words)
    for spot in settings.saved_spots:
        if joined == spot.name or joined == spot.name.replace("_", " "):
            return spot.name

    kept = [w for w in words if w not in _FILLER]
    vertical = [_VERTICAL[w] for w in kept if w in _VERTICAL]
    horizontal = [w for w in kept if w in _HORIZONTAL]
    if len(kept) == 2 and len(vertical) == 1 and len(horizontal) == 1:
        name = f"{vertical[0]}_{horizontal[0]}"
        return name if name in CORNERS else None

    remainder = " ".join(kept)
    for spot in settings.saved_spots:
        if remainder and remainder == spot.name:
            return spot.name
    return None


def spot_from_phrase(phrase: str) -> str | None:
    return normalize_spot(phrase, load_sentinel_settings())


def _guard() -> str | None:
    if not load_sentinel_settings().enabled:
        return OFF
    if not is_running():
        return NOT_RUNNING
    return None


def sentinel_go(target: str) -> str:
    problem = _guard()
    if problem:
        return problem
    spot = spot_from_phrase(target)
    if spot is None:
        return UNKNOWN_SPOT
    send_command("go", spot)
    label = "my corner" if spot == "default" else f"the {spot.replace('_', ' ')}"
    return f"On my way to {label}, sir."


def sentinel_stay(_: str = "") -> str:
    problem = _guard()
    if problem:
        return problem
    send_command("stay")
    return "Staying put, sir."


def sentinel_wander(_: str = "") -> str:
    problem = _guard()
    if problem:
        return problem
    send_command("wander")
    return "Off I go, sir."


def sentinel_hide(_: str = "") -> str:
    problem = _guard()
    if problem:
        return problem
    send_command("hide")
    return "Going out of sight, sir. Say 'come back' when you want me."


def sentinel_show(_: str = "") -> str:
    if not load_sentinel_settings().enabled:
        return OFF
    if is_running():
        send_command("show")
        return "Here I am, sir."
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [sys.executable, str(ROOT / "main.py"), "--sentinel"],
        cwd=str(ROOT),
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return "Here I am, sir."
