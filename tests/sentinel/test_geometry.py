from sentinel.geometry import Point, Rect, Monitor, corner_position, resolve_spot, nearest_monitor
from sentinel.settings import Spot

PRIMARY = Monitor(0, r"\.\DISPLAY1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)
LEFT = Monitor(1, r"\.\DISPLAY2", Rect(-2560, 0, 2560, 1440), Rect(-2560, 48, 2560, 1392), False)


def test_bottom_right_corner_sits_inside_work_area():
    assert corner_position(PRIMARY.work_area, "bottom_right", size=120) == Point(1920 - 24 - 60, 1040 - 24 - 60)


def test_top_left_respects_top_taskbar_and_negative_origin():
    assert corner_position(LEFT.work_area, "top_left", size=120) == Point(-2560 + 24 + 60, 48 + 24 + 60)


def test_spot_on_missing_monitor_falls_back_to_primary():
    assert PRIMARY.work_area.contains(resolve_spot(Spot("desk", monitor=5, x=100, y=100), [PRIMARY, LEFT], 120))


def test_corner_spot_on_named_monitor():
    assert resolve_spot(Spot("tl", corner="top_left", monitor=1), [PRIMARY, LEFT], 120) == Point(-2476, 132)


def test_custom_spot_is_clamped_inside_its_monitor():
    assert resolve_spot(Spot("edge", monitor=0, x=5000, y=-50), [PRIMARY], 120) == Point(1860, 60)


def test_nearest_monitor_for_point_off_every_screen():
    assert nearest_monitor(Point(5000, 500), [PRIMARY, LEFT]).index == 0
    assert nearest_monitor(Point(-9000, 500), [PRIMARY, LEFT]).index == 1


def test_bubble_stays_on_screen_near_edges():
    from sentinel.geometry import place_bubble_x
    assert place_bubble_x(300, 84, PRIMARY.work_area) == 8              # would start at -66
    assert place_bubble_x(300, 1900, PRIMARY.work_area) == 1920 - 8 - 300
    assert place_bubble_x(300, 960, PRIMARY.work_area) == 810           # centred when there's room
