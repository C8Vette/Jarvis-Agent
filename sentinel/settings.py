"""Sentinel settings: the `sentinel:` section of config/device.yaml.

Stdlib + PyYAML only: the voice loop, router and Control Center import this.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field

CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")

SENTINEL_LOOKS = ("classic", "red", "orb", "cloud")
_ENUMS = {
    "start_mode": ("wander", "stay"),
    "wander_speed": ("slow", "normal", "fast"),
    "restlessness": ("low", "medium", "high"),
    "fullscreen_corner": CORNERS,
    "fullscreen_behavior": ("warp_quiet", "hide", "ignore"),
    "look": SENTINEL_LOOKS,
}
_BOOLS = ("enabled", "eye_follows_cursor", "hologram", "quiet_hours_enabled")
_SIZE_RANGE = (60, 300)


@dataclass
class Spot:
    name: str
    corner: str | None = None
    monitor: int | None = None  # None means the primary monitor
    x: int | None = None
    y: int | None = None


@dataclass
class SentinelSettings:
    enabled: bool = True
    look: str = "classic"
    start_mode: str = "wander"
    size: int = 120
    wander_speed: str = "normal"
    restlessness: str = "medium"
    monitors: str | list[int] = "all"
    eye_follows_cursor: bool = True
    hologram: bool = False
    saved_spots: list[Spot] = field(default_factory=list)
    default_stay_spot: str = "bottom_right"
    fullscreen_monitor: str | int = "auto"
    fullscreen_corner: str = "bottom_right"
    fullscreen_behavior: str = "warp_quiet"
    avoid_areas: list[tuple[int, int, int, int]] = field(default_factory=list)
    quiet_hours_enabled: bool = False
    quiet_start: str = "22:00"
    quiet_end: str = "07:00"
    link_port: int = 8766

    def spot(self, name: str) -> Spot | None:
        key = str(name).strip().lower()
        if key == "default":
            key = self.default_stay_spot
        if key in CORNERS:
            return Spot(name=key, corner=key)
        for spot in self.saved_spots:
            if spot.name == key:
                return spot
        return None

    def spot_names(self) -> list[str]:
        return list(CORNERS) + [spot.name for spot in self.saved_spots]

    def in_quiet_hours(self, t: datetime.time) -> bool:
        if not self.quiet_hours_enabled:
            return False
        start, end = _parse_time(self.quiet_start), _parse_time(self.quiet_end)
        if start is None or end is None or start == end:
            return False
        if start < end:
            return start <= t < end
        return t >= start or t < end


def _parse_time(value: str) -> datetime.time | None:
    try:
        hours, minutes = str(value).strip().split(":")
        return datetime.time(int(hours), int(minutes))
    except (ValueError, TypeError):
        return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _clean_spot(raw: object) -> Spot | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name", "")).strip().lower()
    if not name or name in CORNERS or name == "default":
        return None
    monitor = _as_int(raw.get("monitor")) if raw.get("monitor") is not None else None
    if monitor is not None and monitor < 0:
        monitor = None
    corner = raw.get("corner")
    if corner is not None:
        corner = str(corner).strip().lower()
        if corner not in CORNERS:
            return None
        return Spot(name=name, corner=corner, monitor=monitor)
    x, y = _as_int(raw.get("x")), _as_int(raw.get("y"))
    if x is None or y is None:
        return None
    return Spot(name=name, monitor=monitor, x=x, y=y)


def _clean_area(raw: object) -> tuple[int, int, int, int] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    values = [_as_int(v) for v in raw]
    if any(v is None for v in values):
        return None
    x, y, w, h = values
    if w <= 0 or h <= 0:
        return None
    return (x, y, w, h)


def _clean_monitors(raw: object) -> str | list[int]:
    if isinstance(raw, list):
        cleaned = [m for m in (_as_int(v) for v in raw) if m is not None and m >= 0]
        return cleaned or "all"
    return "all"


def _clean_time(raw: object, default: str) -> str:
    parsed = _parse_time(raw) if raw is not None else None
    return parsed.strftime("%H:%M") if parsed else default


def load_sentinel_settings(device: dict | None = None) -> SentinelSettings:
    if device is None:
        from core.config import load_device_config

        device = load_device_config()
    raw = device.get("sentinel") if isinstance(device, dict) else None
    if not isinstance(raw, dict):
        raw = {}

    s = SentinelSettings()
    for key in _BOOLS:
        if isinstance(raw.get(key), bool):
            setattr(s, key, raw[key])
    for key, allowed in _ENUMS.items():
        value = raw.get(key)
        if isinstance(value, str) and value.strip().lower() in allowed:
            setattr(s, key, value.strip().lower())

    size = _as_int(raw.get("size"))
    if size is not None:
        s.size = max(_SIZE_RANGE[0], min(_SIZE_RANGE[1], size))

    s.monitors = _clean_monitors(raw.get("monitors"))

    if isinstance(raw.get("saved_spots"), list):
        seen: set[str] = set()
        for item in raw["saved_spots"]:
            spot = _clean_spot(item)
            if spot and spot.name not in seen:
                seen.add(spot.name)
                s.saved_spots.append(spot)

    default_spot = raw.get("default_stay_spot")
    if isinstance(default_spot, str) and default_spot.strip().lower() in s.spot_names():
        s.default_stay_spot = default_spot.strip().lower()

    fs_monitor = raw.get("fullscreen_monitor")
    fs_index = _as_int(fs_monitor)
    if fs_index is not None and fs_index >= 0:
        s.fullscreen_monitor = fs_index

    if isinstance(raw.get("avoid_areas"), list):
        s.avoid_areas = [a for a in (_clean_area(item) for item in raw["avoid_areas"]) if a]

    s.quiet_start = _clean_time(raw.get("quiet_start"), s.quiet_start)
    s.quiet_end = _clean_time(raw.get("quiet_end"), s.quiet_end)

    port = _as_int(raw.get("link_port"))
    if port is not None and 1024 <= port <= 65535:
        s.link_port = port
    return s


def settings_to_dict(s: SentinelSettings) -> dict:
    spots = []
    for spot in s.saved_spots:
        item = {"name": spot.name}
        for key in ("corner", "monitor", "x", "y"):
            value = getattr(spot, key)
            if value is not None:
                item[key] = value
        spots.append(item)
    return {
        "enabled": s.enabled,
        "look": s.look,
        "start_mode": s.start_mode,
        "size": s.size,
        "wander_speed": s.wander_speed,
        "restlessness": s.restlessness,
        "monitors": list(s.monitors) if isinstance(s.monitors, list) else s.monitors,
        "eye_follows_cursor": s.eye_follows_cursor,
        "hologram": s.hologram,
        "saved_spots": spots,
        "default_stay_spot": s.default_stay_spot,
        "fullscreen_monitor": s.fullscreen_monitor,
        "fullscreen_corner": s.fullscreen_corner,
        "fullscreen_behavior": s.fullscreen_behavior,
        "avoid_areas": [list(a) for a in s.avoid_areas],
        "quiet_hours_enabled": s.quiet_hours_enabled,
        "quiet_start": s.quiet_start,
        "quiet_end": s.quiet_end,
        "link_port": s.link_port,
    }


def merge_sentinel_config(current: dict, incoming: object) -> dict:
    merged = dict(current) if isinstance(current, dict) else {}
    if isinstance(incoming, dict):
        known = set(settings_to_dict(SentinelSettings()))
        for key, value in incoming.items():
            if key in known:
                merged[key] = value
    return settings_to_dict(load_sentinel_settings({"sentinel": merged}))
