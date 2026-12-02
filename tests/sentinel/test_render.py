import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from sentinel.render import LOOKS, SentinelPainter, canvas_side, render_to_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def avg_colour(img):
    r = g = b = n = 0
    for y in range(0, img.height(), 3):
        for x in range(0, img.width(), 3):
            c = img.pixelColor(x, y)
            if c.alpha() > 40: r += c.red(); g += c.green(); b += c.blue(); n += 1
    return (r / n, g / n, b / n, n) if n else (0, 0, 0, 0)


def test_idle_draws_cyan_orb():
    img = render_to_image(SentinelPainter(), 120, LOOKS["idle"])
    assert img.width() == canvas_side(120) == 300
    r, g, b, n = avg_colour(img); assert n > 50 and b > r


def test_alert_turns_amber():
    r, g, b, _ = avg_colour(render_to_image(SentinelPainter(), 120, LOOKS["alert"])); assert r > b


def test_mid_warp_is_almost_invisible():
    full = avg_colour(render_to_image(SentinelPainter(), 120, LOOKS["idle"]))[3]
    mid = avg_colour(render_to_image(SentinelPainter(), 120, LOOKS["idle"], warp=0.5))[3]
    assert mid < full * 0.1


def test_eye_follows_gaze():
    def brightest_x(gaze):
        img = render_to_image(SentinelPainter(), 120, LOOKS["idle"], gaze=gaze)
        return max(((img.pixelColor(x, y).lightness(), x) for y in range(img.height()) for x in range(img.width())))[1]
    assert brightest_x((1.0, 0.0)) > brightest_x((-1.0, 0.0))
