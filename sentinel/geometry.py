"""Screen geometry for the Sentinel. Logical pixels on the virtual desktop; points are orb centres."""
from __future__ import annotations

import math
from dataclasses import dataclass

from sentinel.settings import Spot


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def distance(self, other: "Point") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> Point:
        return Point(self.x + self.w / 2, self.y + self.h / 2)

    def contains(self, p: Point) -> bool:
        return self.x <= p.x <= self.right and self.y <= p.y <= self.bottom

    def inflated(self, d: float) -> "Rect":
        return Rect(self.x - d, self.y - d, self.w + 2 * d, self.h + 2 * d)


@dataclass(frozen=True)
class Monitor:
    index: int
    name: str
    bounds: Rect
    work_area: Rect
    primary: bool


def corner_position(work_area: Rect, corner: str, size: int, margin: int = 24) -> Point:
    half = size / 2
    left = work_area.x + margin + half
    right = work_area.right - margin - half
    top = work_area.y + margin + half
    bottom = work_area.bottom - margin - half
    x = left if corner.endswith("left") else right
    y = top if corner.startswith("top") else bottom
    return Point(x, y)


def clamp_center(p: Point, area: Rect, size: int) -> Point:
    half = size / 2
    lo_x, hi_x = area.x + half, area.right - half
    lo_y, hi_y = area.y + half, area.bottom - half
    x = area.center.x if lo_x > hi_x else min(max(p.x, lo_x), hi_x)
    y = area.center.y if lo_y > hi_y else min(max(p.y, lo_y), hi_y)
    return Point(x, y)


def primary_monitor(monitors: list[Monitor]) -> Monitor:
    for monitor in monitors:
        if monitor.primary:
            return monitor
    return monitors[0]


def _distance_to_rect(p: Point, r: Rect) -> float:
    dx = max(r.x - p.x, 0.0, p.x - r.right)
    dy = max(r.y - p.y, 0.0, p.y - r.bottom)
    return math.hypot(dx, dy)


def nearest_monitor(p: Point, monitors: list[Monitor]) -> Monitor:
    return min(monitors, key=lambda m: _distance_to_rect(p, m.work_area))


def monitor_by_index(index: int | None, monitors: list[Monitor]) -> Monitor:
    if index is not None:
        for monitor in monitors:
            if monitor.index == index:
                return monitor
    return primary_monitor(monitors)


def place_bubble_x(width: float, center_x: float, area: Rect, margin: float = 8) -> float:
    """Global left edge for a bubble centred under the orb but kept inside `area`."""
    left = center_x - width / 2
    return max(area.x + margin, min(left, area.right - margin - width))


def resolve_spot(spot: Spot, monitors: list[Monitor], size: int) -> Point:
    monitor = monitor_by_index(spot.monitor, monitors)
    if spot.corner:
        return corner_position(monitor.work_area, spot.corner, size)
    return clamp_center(Point(spot.x or 0, spot.y or 0), monitor.work_area, size)
