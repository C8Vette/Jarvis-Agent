"""The Sentinel's looks. Each look is a painter; `make_painter` picks one by its name in the settings.

The red orb and red cloud play animations from OpenUltron (https://github.com/codeWithNitish01/OpenUltron,
Apache License 2.0; see THIRD_PARTY_NOTICES.md). The files in `loops/` are OpenUltron's, unedited. When they
load, this module removes the grey smudge around them and tints some of them.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QRadialGradient

from sentinel.render import AMBER, CYAN, RED, Look, SentinelPainter

LOOPS = Path(__file__).parent / "loops"
# mood: (file, seconds per frame)
MOOD_LOOPS = {
    "idle": ("idle", 0.14),
    "listening": ("hearing", 0.07),
    "thinking": ("thinking", 0.07),
    "speaking": ("speaking", 0.07),
    "alert": ("idle", 0.14),
}
LOOP_SCALE = 190 / 120  # the cloud fills about two thirds of its picture
SOCKET = {"alert": (40, 22, 0)}  # behind the eye, so it stands out from the bright cloud
RED_SOCKET = (36, 2, 6)


def make_painter(look: str) -> SentinelPainter:
    if look in ("orb", "cloud"):
        try:
            return CloudPainter(eye=look == "cloud")
        except Exception as exc:  # he must never disappear over a picture
            print(f"Couldn't load the {look} look, so the Sentinel is wearing the red one: {exc}", flush=True)
            return SentinelPainter(colour=RED)
    return SentinelPainter(colour=RED if look == "red" else CYAN)


class CloudPainter(SentinelPainter):
    """OpenUltron's living cloud, with Jarvis's eye looking out of it or on its own."""

    icon_mood = "speaking"  # idle is too dark to see that small

    def __init__(self, eye: bool, seed: int = 7) -> None:
        super().__init__(seed, colour=(255, 90, 70))
        self.eye = eye
        self.mix: dict[str, float] = {}  # how much of each mood is showing; they add up to 1
        files = {name: _read(LOOPS / f"{name}.webp") for name, _ in MOOD_LOOPS.values()}
        self.loops = {mood: [_prepare(img, mood, eye) for img in files[name]] for mood, (name, _) in MOOD_LOOPS.items()}

    def _paint_body(self, p: QPainter, cx: float, cy: float, R: float, look: Look, gaze: tuple[float, float],
                    t: float, dt: float, voice: float, mood: str) -> None:
        if dt:
            self._fade_to(mood, dt)
        # A still picture, like the tray icon, shows one mood and leaves his own alone.
        showing = self.mix if dt else {mood: 1.0}
        half = R * LOOP_SCALE
        area = QRectF(cx - half, cy - half, half * 2, half * 2)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for name, share in showing.items():
            frames = self.loops[name]
            position = t / MOOD_LOOPS[name][1]
            blend = position % 1.0
            for index, part in ((int(position), 1 - blend), (int(position) + 1, blend)):
                p.setOpacity(share * part)
                p.drawImage(area, frames[index % len(frames)])
        p.restore()
        if self.eye:
            self._paint_socket(p, *self._eye_at(cx, cy, R, gaze), R * 0.42, SOCKET.get(mood, RED_SOCKET))
            self._paint_glow(p, cx, cy, R, look, t, voice)
            self._paint_eye(p, cx, cy, R, look, gaze, voice)

    def _fade_to(self, mood: str, dt: float) -> None:
        if not self.mix:
            self.mix = {mood: 1.0}
            return
        k = min(1.0, dt * 3)
        shares = {name: share * (1 - k) for name, share in self.mix.items()}
        shares[mood] = shares.get(mood, 0.0) + k
        shares = {name: share for name, share in shares.items() if name == mood or share > 0.01}
        total = sum(shares.values())
        self.mix = {name: share / total for name, share in shares.items()}

    @staticmethod
    def _paint_socket(p: QPainter, x: float, y: float, radius: float, colour: tuple[int, int, int]) -> None:
        shade = QRadialGradient(QPointF(x, y), radius)
        for at, alpha in ((0, 235), (0.62, 225), (1, 0)):
            shade.setColorAt(at, QColor(*colour, alpha))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawEllipse(QPointF(x, y), radius, radius)


def _read(path: Path) -> list[QImage]:
    reader = QImageReader(str(path))
    frames = []
    for _ in range(reader.imageCount()):
        image = reader.read()
        if image.isNull():
            raise OSError(f"{path.name} is damaged")
        frames.append(image.convertToFormat(QImage.Format_RGBA8888))
    if not frames:
        raise OSError(f"{path.name} is missing or damaged")
    return frames


def _prepare(image: QImage, mood: str, eye: bool) -> QImage:
    """One frame without its smudge, tinted for the mood, ready to draw."""
    import numpy as np

    width, height = image.width(), image.height()
    source = np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine())[:, : width * 4]
    source = source.reshape(height, width, 4).astype(np.float32)
    colour, alpha = source[..., :3], source[..., 3]
    if mood == "alert":
        light = np.clip(colour.max(-1) * 1.35, 0, 255)
        colour = light[..., None] * np.array(AMBER, np.float32) / 255
    elif eye and mood == "thinking":  # amber is for "needs you", so gold becomes red
        r, g, b = colour[..., 0], colour[..., 1], colour[..., 2]
        colour = np.stack([np.clip(r * 1.1, 0, 255), g * 0.42 + b * 0.4, b * 0.8], -1)

    brightest = colour.max(-1)
    if eye or mood == "alert":  # light on nothing: as solid as it is bright
        alpha = np.clip((brightest * np.clip((alpha - 24) / 60, 0, 1) - 14) * 255 / 241, 0, 255)
        colour = colour * (255 / np.maximum(brightest, 1))[..., None]
    else:  # as OpenUltron made it, minus the dark haze
        alpha = alpha * np.clip((brightest - 50) / 60, 0, 1)
    out = np.dstack([colour * (alpha / 255)[..., None], alpha]).astype(np.uint8)
    out = np.ascontiguousarray(out)
    # copy() so the picture owns its pixels once the array is gone
    return QImage(out.data, width, height, width * 4, QImage.Format_RGBA8888_Premultiplied).copy().convertToFormat(
        QImage.Format_ARGB32_Premultiplied)
