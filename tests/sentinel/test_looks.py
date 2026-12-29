import shutil

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

import sentinel.app as app
import sentinel.looks as looks
from sentinel.behavior import VoiceState
from sentinel.render import LOOKS, RED, SentinelPainter, canvas_side, render_to_image
from sentinel.settings import SENTINEL_LOOKS, SentinelSettings

MOODS = list(LOOKS)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def painters(qapp):
    return {name: looks.make_painter(name) for name in SENTINEL_LOOKS}


def draw(painter, mood, size=120, **options):
    voice = 0.5 if mood == "speaking" else 0.0
    return render_to_image(painter, size, LOOKS[mood], t=2.0, voice=voice, mood=mood, **options)


def pixels(img, step=2):
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            if c.alpha():
                yield x, y, c


def average(img):
    seen = [c for _, _, c in pixels(img) if c.alpha() > 60]
    assert len(seen) > 200
    return [sum(getattr(c, part)() for c in seen) / len(seen) for part in ("red", "green", "blue")]


def test_each_name_has_its_own_painter(painters):
    assert type(painters["classic"]) is SentinelPainter and type(painters["red"]) is SentinelPainter
    assert painters["red"].colour == RED
    assert isinstance(painters["orb"], looks.CloudPainter) and not painters["orb"].eye
    assert isinstance(painters["cloud"], looks.CloudPainter) and painters["cloud"].eye


@pytest.mark.parametrize("name", ["red", "orb", "cloud"])
@pytest.mark.parametrize("mood", ["idle", "listening", "speaking"])
def test_red_looks_are_red(painters, name, mood):
    r, g, b = average(draw(painters[name], mood))
    assert r > 1.3 * g and r > 1.5 * b


@pytest.mark.parametrize("name", SENTINEL_LOOKS)
def test_needing_you_is_amber_in_every_look(painters, name):
    r, g, b = average(draw(painters[name], "alert"))
    assert r > g > 1.4 * b and g > 0.55 * r


def test_only_the_orb_thinks_in_gold(painters):
    r, g, b = average(draw(painters["orb"], "thinking"))
    assert g > 0.55 * r
    r, g, b = average(draw(painters["cloud"], "thinking"))
    assert g < 0.5 * r


def test_the_cloud_has_an_eye_that_looks_around_and_the_orb_does_not(painters):
    left, right = (-1.0, 0.0), (1.0, 0.0)
    assert draw(painters["orb"], "idle", gaze=left) == draw(painters["orb"], "idle", gaze=right)

    def whitest_x(gaze):
        return max((min(c.red(), c.green(), c.blue()), x) for x, _, c in pixels(draw(painters["cloud"], "idle", gaze=gaze), 1))[1]

    assert whitest_x(right) - whitest_x(left) > 40


@pytest.mark.parametrize("name", ["orb", "cloud"])
@pytest.mark.parametrize("size", [60, 300])
@pytest.mark.parametrize("mood", MOODS)
def test_the_loop_stays_inside_the_canvas(painters, name, size, mood):
    img = draw(painters[name], mood, size)
    side = canvas_side(size)
    sides = (img.pixelColor(x, y).alpha() for i in range(0, side, 3) for x, y in ((0, i), (side - 1, i)))
    assert max(sides) <= 12


@pytest.mark.parametrize("mood", MOODS)
def test_the_orb_leaves_no_grey_smudge(painters, mood):
    img = draw(painters["orb"], mood)
    smudge = [1 for _, _, c in pixels(img) if c.alpha() > 25 and max(c.red(), c.green(), c.blue()) < 64]
    assert len(smudge) < 20


def test_the_loop_is_mid_warp_invisible(painters):
    seen = [1 for _, _, c in pixels(draw(painters["orb"], "idle", warp=0.5)) if c.alpha() > 40]
    assert len(seen) < 150


def test_moods_fade_into_each_other(painters):
    painter = painters["orb"]
    painter.mix = {"idle": 1.0}
    img = QImage(300, 300, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    qp = QPainter(img)
    try:
        painter.paint(qp, 120, LOOKS["speaking"], (0, 0), 2.0, 0.1, mood="speaking")
        assert 0.1 < painter.mix["speaking"] < 0.6
        assert sum(painter.mix.values()) == pytest.approx(1.0)
        for _ in range(60):
            painter.paint(qp, 120, LOOKS["speaking"], (0, 0), 2.0, 0.1, mood="speaking")
        assert painter.mix == {"speaking": pytest.approx(1.0)}
    finally:
        qp.end()


@pytest.mark.parametrize("damage", ["missing", "empty", "nonsense", "cut short"])
@pytest.mark.parametrize("name", ["orb", "cloud"])
def test_a_broken_loop_means_a_red_sentinel(monkeypatch, tmp_path, capsys, name, damage):
    folder = tmp_path / "loops"
    shutil.copytree(looks.LOOPS, folder)
    broken = folder / "speaking.webp"
    if damage == "missing":
        broken.unlink()
    else:
        broken.write_bytes({"empty": b"", "nonsense": b"not a picture", "cut short": broken.read_bytes()[:300_000]}[damage])
    monkeypatch.setattr(looks, "LOOPS", folder)
    painter = looks.make_painter(name)
    assert type(painter) is SentinelPainter and painter.colour == RED
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


# ---- the window

@pytest.fixture
def window(monkeypatch):
    settings = SentinelSettings(look="classic")
    changed = {"at": 1.0}
    monkeypatch.setattr(app.SentinelWindow, "_mtime", lambda self: changed["at"])
    monkeypatch.setattr(app, "load_sentinel_settings", lambda: settings)
    made = []
    real = app.make_painter
    monkeypatch.setattr(app, "make_painter", lambda look: made.append(look) or real(look))
    window = app.SentinelWindow(settings, lambda: None)
    window.tray = app.SentinelTray(window, lambda: None)
    window.made = made

    def save(**values):
        nonlocal settings
        settings = SentinelSettings(**values)
        changed["at"] += 1
        window._reload_settings()

    window.save = save
    yield window
    for timer in (window._timer, window._poll, window._config_timer):
        timer.stop()
    window.tray.hide()
    window.deleteLater()


def test_he_starts_in_the_saved_look(monkeypatch, window):
    assert window.made == ["classic"] and window.painter.colour != RED


def test_changing_the_look_swaps_his_body_and_his_tray_icon(window):
    icon = window.tray.icon().pixmap(32, 32).toImage()
    window.save(look="cloud")
    assert isinstance(window.painter, looks.CloudPainter)
    assert window.tray.icon().pixmap(32, 32).toImage() != icon


def test_other_settings_do_not_reload_the_look(window):
    window.save(look="classic", wander_speed="fast")
    assert window.made == ["classic"]


def test_the_window_paints_the_mood_he_is_in(window, monkeypatch):
    window.save(look="orb")
    moods = []
    monkeypatch.setattr(window.painter, "paint", lambda *args, **kwargs: moods.append(kwargs["mood"]))
    window.behavior.add_attention("Come here", important=True)
    window._tick()
    window.grab()
    window.hide()
    assert moods and set(moods) == {window._frame.look} == {"alert"}


@pytest.mark.parametrize("look", ["orb", "cloud"])
def test_a_look_picked_while_he_speaks_shows_him_speaking_at_once(window, look):
    window.behavior.set_voice_state(VoiceState.SPEAKING, "Good evening, sir.")
    window.save(look=look)
    window._last_tick -= 0.05
    window._tick()
    window.grab()
    window.hide()
    assert window.painter.mix == {"speaking": 1.0}


@pytest.mark.parametrize("look", SENTINEL_LOOKS)
def test_his_tray_icon_is_easy_to_see(window, look):
    if look != "classic":
        window.save(look=look)
    icon = window.tray.icon().pixmap(32, 32).toImage()
    bright = [1 for _, _, c in pixels(icon, 1) if c.alpha() > 128 and max(c.red(), c.green(), c.blue()) > 170]
    assert len(bright) >= 25
