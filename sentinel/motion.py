"""Where the Sentinel drifts (Wanderer) and where his eye looks (Gaze)."""
from __future__ import annotations

import math
import random

from sentinel.geometry import Monitor, Point, Rect, clamp_center, nearest_monitor
from sentinel.settings import SentinelSettings

SPEEDS = {"slow": 60.0, "normal": 110.0, "fast": 180.0}
PAUSES = {"low": (6.0, 12.0), "medium": (3.0, 7.0), "high": (1.5, 4.0)}
CURSOR_AVOID_PX = 120
CURSOR_CLEAR_PX = 140
MIN_LEG_PX = 200
TARGET_TRIES = 20


def _smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


class Wanderer:
    def __init__(self, settings: SentinelSettings, rng: random.Random) -> None:
        self.settings = settings
        self.rng = rng
        self.reset()
        self._pause_until: float | None = None
        self._dodging = False

    def reset(self) -> None:
        self._target: Point | None = None
        self._leg_start: Point | None = None
        self._leg_duration = 0.0
        self._leg_elapsed = 0.0

    def allowed_monitors(self, monitors: list[Monitor]) -> list[Monitor]:
        if isinstance(self.settings.monitors, list):
            chosen = [m for m in monitors if m.index in self.settings.monitors]
            if chosen:
                return chosen
        return list(monitors)

    def _avoid_rects(self) -> list[Rect]:
        half = self.settings.size / 2
        return [Rect(*area).inflated(half) for area in self.settings.avoid_areas]

    def pick_target(self, current: Point, monitors: list[Monitor]) -> Point:
        allowed = self.allowed_monitors(monitors)
        avoid = self._avoid_rects()
        half = self.settings.size / 2
        for _ in range(TARGET_TRIES):
            area = self.rng.choice(allowed).work_area
            lo_x, hi_x = area.x + half, area.right - half
            lo_y, hi_y = area.y + half, area.bottom - half
            if lo_x > hi_x or lo_y > hi_y:
                continue
            candidate = Point(self.rng.uniform(lo_x, hi_x), self.rng.uniform(lo_y, hi_y))
            if candidate.distance(current) < MIN_LEG_PX:
                continue
            if any(r.contains(candidate) for r in avoid):
                continue
            return candidate
        return current

    def step(self, pos: Point, dt: float, now: float, cursor: Point, monitors: list[Monitor]) -> Point:
        speed = SPEEDS.get(self.settings.wander_speed, SPEEDS["normal"])
        gap = pos.distance(cursor)
        if gap < CURSOR_AVOID_PX or (self._dodging and gap < CURSOR_CLEAR_PX):
            self._dodging = True
            self.reset()
            if gap < 1e-6:
                dx, dy = 1.0, 0.0
            else:
                dx, dy = (pos.x - cursor.x) / gap, (pos.y - cursor.y) / gap
            moved = Point(pos.x + dx * speed * 1.5 * dt, pos.y + dy * speed * 1.5 * dt)
            area = nearest_monitor(moved, self.allowed_monitors(monitors)).work_area
            return clamp_center(moved, area, self.settings.size)
        self._dodging = False

        if self._pause_until is not None:
            if now < self._pause_until:
                return pos
            self._pause_until = None

        if self._target is None:
            target = self.pick_target(pos, monitors)
            if target == pos:
                self._pause_until = now + self.rng.uniform(*PAUSES.get(self.settings.restlessness, PAUSES["medium"]))
                return pos
            self._target = target
            self._leg_start = pos
            self._leg_duration = max(pos.distance(target) / speed, 0.3)
            self._leg_elapsed = 0.0

        self._leg_elapsed += dt
        u = min(1.0, self._leg_elapsed / self._leg_duration)
        s = _smoothstep(u)
        start, target = self._leg_start, self._target
        new = Point(start.x + (target.x - start.x) * s, start.y + (target.y - start.y) * s)
        if u >= 1.0:
            self.reset()
            self._pause_until = now + self.rng.uniform(*PAUSES.get(self.settings.restlessness, PAUSES["medium"]))
        return new


class Gaze:
    CURSOR_SECONDS = 2.0
    WINDOW_SECONDS = 3.0
    GLANCE_RADIUS = 400.0

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self._last_cursor: Point | None = None
        self._cursor_moved_at: float | None = None
        self._window_center: Point | None = None
        self._window_at: float | None = None
        self._glance_offset: tuple[float, float] | None = None
        self._glance_until = 0.0

    def note_window(self, rect: Rect, now: float) -> None:
        self._window_center = rect.center
        self._window_at = now

    def update(self, now: float, center: Point, cursor: Point, follow_cursor: bool) -> Point:
        if self._last_cursor is not None and cursor != self._last_cursor:
            self._cursor_moved_at = now
        self._last_cursor = cursor

        if follow_cursor and self._cursor_moved_at is not None and now - self._cursor_moved_at <= self.CURSOR_SECONDS:
            return cursor
        if self._window_at is not None and now - self._window_at <= self.WINDOW_SECONDS:
            return self._window_center
        if self._glance_offset is None or now >= self._glance_until:
            angle = self.rng.uniform(0, 2 * math.pi)
            radius = self.rng.uniform(80.0, self.GLANCE_RADIUS)
            self._glance_offset = (math.cos(angle) * radius, math.sin(angle) * radius)
            self._glance_until = now + self.rng.uniform(2.0, 5.0)
        return Point(center.x + self._glance_offset[0], center.y + self._glance_offset[1])
