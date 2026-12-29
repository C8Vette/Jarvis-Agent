"""Draw the small moving previews in the Control Center's look picker, using the real painters.

    python scripts/make_look_previews.py

Run it again after changing how a look is drawn. Each preview is one wide picture holding FRAMES frames
side by side, which the page plays by sliding it (see .look-preview in styles.css).
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

from sentinel.looks import CloudPainter, make_painter  # noqa: E402
from sentinel.render import LOOKS, canvas_side  # noqa: E402
from sentinel.settings import SENTINEL_LOOKS  # noqa: E402

OUT = ROOT / "ui" / "control_center" / "looks"
FRAMES, SECONDS = 48, 0.14  # one trip through the clouds' idle animation
SIZE, CELL = 110, 180  # his body, and the square it is shown in


def preview(look: str) -> QImage:
    painter = make_painter(look)
    if look in ("orb", "cloud") and not isinstance(painter, CloudPainter):
        raise SystemExit(f"The {look} look didn't load, so its preview would be wrong.")
    strip = QImage(CELL * FRAMES, CELL, QImage.Format_ARGB32_Premultiplied)
    strip.fill(Qt.transparent)
    side = canvas_side(SIZE)
    qp = QPainter(strip)
    for i in range(FRAMES):
        turn = i / FRAMES * math.pi
        gaze = (0.5 * math.cos(turn), 0.3 * math.sin(turn * 2))
        qp.save()
        qp.setClipRect(i * CELL, 0, CELL, CELL)
        qp.translate(i * CELL + (CELL - side) / 2, CELL / 2 - side * 0.42)
        painter.paint(qp, SIZE, LOOKS["idle"], gaze, i * SECONDS, SECONDS)
        qp.restore()
    qp.end()
    return strip


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841  Qt needs one to draw
    OUT.mkdir(exist_ok=True)
    for look in SENTINEL_LOOKS:
        path = OUT / f"{look}.webp"
        if not preview(look).save(str(path), "WEBP", 80):
            raise SystemExit(f"Couldn't write {path}.")
        print(f"{path.name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
