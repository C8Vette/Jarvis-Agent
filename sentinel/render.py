"""Draws the Sentinel: a Qt port of mockup D (docs/superpowers/specs/assets/2026-12-01-orb-mockups.html)."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient

CYAN = (79, 216, 255)
RED = (255, 44, 32)
AMBER = (255, 176, 59)
NODE_COUNT = 84
EDGE_LIMIT = 0.42


@dataclass
class Look:
    energy: float
    speed: float
    spread: float
    tight: float
    alert: float


LOOKS: dict[str, Look] = {
    "idle": Look(0.25, 0.45, 0.0, 0.0, 0.0),
    "listening": Look(0.45, 0.6, 0.0, 1.0, 0.0),
    "thinking": Look(0.55, 2.2, 1.0, 0.0, 0.0),
    "speaking": Look(0.8, 0.8, 0.0, 0.0, 0.0),
    "alert": Look(0.6, 0.7, 0.0, 0.0, 1.0),
}


def blend(cur: Look, target: Look, dt: float) -> Look:
    k = min(1.0, dt * 3)
    return Look(*(getattr(cur, f) + (getattr(target, f) - getattr(cur, f)) * k
                  for f in ("energy", "speed", "spread", "tight", "alert")))


def fake_voice_level(t: float) -> float:
    syllable = abs(math.sin(t * 9.0) * math.sin(t * 3.1 + 1.0)) * 0.85 + abs(math.sin(t * 17.0)) * 0.15
    phrase = 1.0 if math.sin(t * 1.3) > -0.55 else 0.1
    return syllable * phrase


def canvas_side(size: int) -> int:
    return int(size * 2.5)


def _fibonacci_sphere(n: int, rng: random.Random) -> list[tuple[float, float, float, float]]:
    golden = math.pi * (3 - math.sqrt(5))
    points = []
    for i in range(n):
        y = 1 - (i / (n - 1)) * 2
        r = math.sqrt(max(0.0, 1 - y * y))
        theta = golden * i
        points.append((math.cos(theta) * r, y, math.sin(theta) * r, rng.random()))
    return points


def _rotate(p, ay: float, ax: float) -> tuple[float, float, float]:
    cy, sy, cx, sx = math.cos(ay), math.sin(ay), math.cos(ax), math.sin(ax)
    x = p[0] * cy + p[2] * sy
    z = -p[0] * sy + p[2] * cy
    y = p[1]
    return x, y * cx - z * sx, y * sx + z * cx


class SentinelPainter:
    """The wireframe body. Other looks (sentinel/looks.py) replace `_paint_body` and keep the rest."""

    icon_mood = "idle"  # the mood that is easiest to see at tray size

    def __init__(self, seed: int = 7, colour: tuple[int, int, int] = CYAN) -> None:
        self.colour = colour
        rng = random.Random(seed)
        self.rng = rng
        self.nodes = _fibonacci_sphere(NODE_COUNT, rng)
        self.edges = [
            (i, j)
            for i in range(NODE_COUNT)
            for j in range(i + 1, NODE_COUNT)
            if math.dist(self.nodes[i][:3], self.nodes[j][:3]) < EDGE_LIMIT
        ]
        self.spin = 0.0
        self._blink = 0.0
        self._next_blink = 2.5 + rng.random() * 4.5

    def _colour(self, look: Look, alpha: float, whiten: float = 0.0) -> QColor:
        k = max(0.0, min(1.0, look.alert))
        rgb = [c + (a - c) * k for c, a in zip(self.colour, AMBER)]
        rgb = [c + (255 - c) * whiten for c in rgb]
        return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(max(0.0, min(1.0, alpha)) * 255))

    def paint(self, p: QPainter, size: int, look: Look, gaze: tuple[float, float], t: float, dt: float,
              voice: float = 0.0, warp: float | None = None, mood: str = "idle") -> None:
        side = canvas_side(size)
        cx, cy = side / 2, side * 0.42
        self.spin += dt * look.speed
        self._next_blink -= dt
        if self._next_blink <= 0:
            self._blink = 1.0
            self._next_blink = 2.5 + self.rng.random() * 4.5
        self._blink = max(0.0, self._blink - dt * 6)

        if warp is None:
            scale = 1.0
        elif warp < 0.5:
            scale = 1.0 - warp * 2
        else:
            scale = (warp - 0.5) * 2
        base_r = size / 2
        R = base_r * (1 + 0.035 * math.sin(t * 1.3) + voice * 0.06 - look.tight * 0.1) * scale

        p.setRenderHint(QPainter.Antialiasing, True)
        if R > 0.5:
            self._paint_body(p, cx, cy, R, look, gaze, t, dt, voice, mood)

        if warp is not None:
            flash = max(0.0, 1.0 - abs(warp - 0.5) * 2)
            if flash > 0.01:
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
                g = QRadialGradient(QPointF(cx, cy), base_r * 0.2)
                g.setColorAt(0, QColor(255, 255, 255, int(255 * flash)))
                g.setColorAt(1, QColor(255, 255, 255, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(cx, cy), base_r * 0.2, base_r * 0.2)

    def _paint_body(self, p: QPainter, cx: float, cy: float, R: float, look: Look, gaze: tuple[float, float],
                    t: float, dt: float, voice: float, mood: str) -> None:
        self._paint_glow(p, cx, cy, R, look, t, voice)
        self._paint_net(p, cx, cy, R, look, t)
        self._paint_eye(p, cx, cy, R, look, gaze, voice)

    def _paint_glow(self, p: QPainter, cx: float, cy: float, R: float, look: Look, t: float, voice: float) -> None:
        col = lambda a, w=0.0: self._colour(look, a, w)  # noqa: E731
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)

        glow = QRadialGradient(QPointF(cx, cy), R * 2.4)
        glow.setColorAt(0, col(0.22 + look.energy * 0.15 + voice * 0.15))
        glow.setColorAt(1, col(0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), R * 2.4, R * 2.4)

        if look.tight > 0.05:
            p.setBrush(Qt.NoBrush)
            for k in range(2):
                phase = (t * 0.8 + k * 0.5) % 1.0
                p.setPen(QPen(col(0.35 * look.tight * phase), 1.5))
                radius = R * (1.9 - 0.9 * phase)
                p.drawEllipse(QPointF(cx, cy), radius, radius)

    def _paint_net(self, p: QPainter, cx: float, cy: float, R: float, look: Look, t: float) -> None:
        col = lambda a, w=0.0: self._colour(look, a, w)  # noqa: E731
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        ay, ax = self.spin * 0.5, 0.3
        rotated = [_rotate(n, ay, ax) for n in self.nodes]
        for i, j in self.edges:
            a, b = rotated[i], rotated[j]
            depth = ((a[2] + b[2]) / 2 + 1) / 2
            p.setPen(QPen(col(0.06 + depth * 0.35), 1.0))
            p.drawLine(QPointF(cx + a[0] * R, cy + a[1] * R), QPointF(cx + b[0] * R, cy + b[1] * R))
        p.setPen(Qt.NoPen)
        for (x, y, z), node in zip(rotated, self.nodes):
            depth = (z + 1) / 2
            fire = look.spread * max(0.0, math.sin(node[3] * 50 + t * 6)) ** 8
            radius = 1.2 + depth * 1.4 + fire * 3
            p.setBrush(col(0.2 + depth * 0.6 + fire * 0.4, fire * 0.6))
            p.drawEllipse(QPointF(cx + x * R, cy + y * R), radius, radius)

    @staticmethod
    def _eye_at(cx: float, cy: float, R: float, gaze: tuple[float, float]) -> tuple[float, float]:
        gx = max(-1.0, min(1.0, gaze[0]))
        gy = max(-1.0, min(1.0, gaze[1]))
        return cx + gx * R * 0.5, cy + gy * R * 0.5

    def _paint_eye(self, p: QPainter, cx: float, cy: float, R: float, look: Look, gaze: tuple[float, float],
                   voice: float) -> None:
        col = lambda a, w=0.0: self._colour(look, a, w)  # noqa: E731
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        ex, ey = self._eye_at(cx, cy, R, gaze)
        er = R * 0.26
        openness = max(0.06, 1 - math.sin(self._blink * math.pi))
        p.save()
        p.translate(ex, ey)
        p.scale(1.0, openness)
        eye_glow = QRadialGradient(QPointF(0, 0), er * 1.6)
        eye_glow.setColorAt(0, col(0.55, 0.2))
        eye_glow.setColorAt(1, col(0))
        p.setBrush(eye_glow)
        p.drawEllipse(QPointF(0, 0), er * 1.6, er * 1.6)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col(0.85, 0.3), 2.0))
        p.drawEllipse(QPointF(0, 0), er, er)
        p.setPen(QPen(col(0.4), 1.0))
        arc = QRectF(-er * 0.7, -er * 0.7, er * 1.4, er * 1.4)
        p.drawArc(arc, int(-math.degrees(self.spin * 2) * 16), int(-234 * 16))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setPen(Qt.NoPen)
        pr = er * (0.32 + voice * 0.25 - look.tight * 0.08)
        pupil = QRadialGradient(QPointF(0, 0), max(pr, 0.5))
        pupil.setColorAt(0, QColor(255, 255, 255, 242))
        pupil.setColorAt(1, col(0.6, 0.3))
        p.setBrush(pupil)
        p.drawEllipse(QPointF(0, 0), pr, pr)
        p.restore()


def render_to_image(painter: SentinelPainter, size: int, look: Look, gaze=(0.0, 0.0), t: float = 1.0,
                    voice: float = 0.0, warp: float | None = None, mood: str = "idle") -> QImage:
    side = canvas_side(size)
    image = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    qp = QPainter(image)
    try:
        painter.paint(qp, size, replace(look), gaze, t, 0.0, voice, warp, mood)
    finally:
        qp.end()
    return image
