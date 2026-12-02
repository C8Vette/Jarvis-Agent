import random
from sentinel.geometry import Point, Rect, Monitor
from sentinel.motion import Wanderer, Gaze
from sentinel.settings import load_sentinel_settings

PRIMARY = Monitor(0, "D1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)
SECOND = Monitor(1, "D2", Rect(1920, 0, 1920, 1080), Rect(1920, 0, 1920, 1040), False)
FAR = Point(-10000, -10000)


def settings(**kw):
    return load_sentinel_settings({"sentinel": kw})


def test_targets_respect_monitor_choice_and_avoid_areas():
    w = Wanderer(settings(monitors=[1], avoid_areas=[[1920, 0, 960, 1040]]), random.Random(3))
    avoid = Rect(1920, 0, 960, 1040).inflated(60)
    for _ in range(500):
        t = w.pick_target(Point(3500, 500), [PRIMARY, SECOND])
        assert SECOND.work_area.contains(t) and not avoid.contains(t)


def test_he_pauses_between_moves():
    w = Wanderer(settings(), random.Random(1)); pos = Point(960, 540); still = 0; travelled = 0.0
    for i in range(600):  # 20 s at 30 fps
        new = w.step(pos, 1 / 30, i / 30, FAR, [PRIMARY]); d = pos.distance(new)
        still += d < 0.01; travelled += d; pos = new
    assert still > 120 and travelled > 300


def test_cursor_close_pushes_him_away():
    w = Wanderer(settings(), random.Random(1))
    assert w.step(Point(960, 540), 0.1, 0.0, Point(1000, 540), [PRIMARY]).x < 960


def test_speed_setting_changes_pace():
    def dist(speed):
        w = Wanderer(settings(wander_speed=speed, restlessness="high"), random.Random(7)); pos = Point(960, 540); total = 0.0
        for i in range(15):  # 0.5 s, inside the first leg for every speed
            new = w.step(pos, 1 / 30, i / 30, FAR, [PRIMARY]); total += pos.distance(new); pos = new
        return total
    assert dist("fast") > 2 * dist("slow")


def test_gaze_priorities():
    g = Gaze(random.Random(1)); c = Point(500, 500)
    g.update(0.0, c, Point(10, 10), True)
    assert g.update(0.5, c, Point(20, 20), True) == Point(20, 20)          # cursor moved recently
    g.note_window(Rect(1000, 0, 400, 300), now=5.0)
    assert g.update(5.1, c, Point(20, 20), True) == Point(1200, 150)        # cursor idle -> new window
    assert g.update(5.2, c, Point(30, 30), False) == Point(1200, 150)       # following off -> ignore cursor
    assert g.update(20.0, c, Point(30, 30), False).distance(c) <= 400       # nothing new -> glance
