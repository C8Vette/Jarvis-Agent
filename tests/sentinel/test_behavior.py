import datetime, random
from sentinel.behavior import SentinelBehavior, FullscreenInfo, Mode, VoiceState
from sentinel.geometry import Point, Rect, Monitor, corner_position
from sentinel.settings import load_sentinel_settings

PRIMARY = Monitor(0, "D1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)
SECOND = Monitor(1, "D2", Rect(1920, 0, 1920, 1080), Rect(1920, 0, 1920, 1040), False)
FAR, FS0, NONE = Point(-10000, -10000), FullscreenInfo(monitors=(0,)), FullscreenInfo()


def make(clock=lambda: datetime.time(12, 0), **kw):
    return SentinelBehavior(load_sentinel_settings({"sentinel": kw}), [PRIMARY, SECOND],
                            start=Point(960, 540), rng=random.Random(1), clock=clock)


def run(b, seconds, start=0.0, step=1 / 30):
    frames, now = [], start
    while now < start + seconds:
        now += step; frames.append(b.tick(now, step, FAR))
    return frames, now


def test_go_to_warps_in_0_6_seconds_and_stays():
    b = make(); assert b.go_to("top_left")
    frames, now = run(b, 0.7)
    assert frames[0].warp is not None and frames[-1].warp is None
    assert frames[-1].center == corner_position(PRIMARY.work_area, "top_left", 120)
    later, _ = run(b, 10, start=now)
    assert later[-1].center == frames[-1].center and b.mode is Mode.STAY


def test_unknown_spot_is_refused():
    assert make().go_to("kitchen") is False


def test_fullscreen_moves_him_beside_the_game_quietly():
    b = make(); b.set_fullscreen(FS0, now=0.0)
    frames, _ = run(b, 2.0)
    f = frames[-1]
    assert f.center == corner_position(SECOND.work_area, "bottom_right", 120) and f.quiet and f.fps == 10
    b.add_attention("fyi", important=False); b.add_attention("urgent", important=True)
    f = b.tick(2.1, 0.03, FAR)
    assert f.bubble is None and f.look == "alert" and f.badge_count == 2


def test_flapping_fullscreen_does_not_warp():
    b = make(); b.set_fullscreen(FS0, now=0.0); b.set_fullscreen(NONE, now=0.4)
    frames, _ = run(b, 2.0)
    assert all(f.warp is None and not f.quiet for f in frames)


def test_leaving_fullscreen_restores_stay_spot_and_delivers_held_messages():
    b = make(); b.go_to("top_left"); _, now = run(b, 1.0)
    b.set_fullscreen(FS0, now=now); _, now = run(b, 2.0, start=now)
    b.add_attention("fyi", important=False)
    b.set_fullscreen(NONE, now=now); frames, _ = run(b, 2.0, start=now)
    assert frames[-1].center == corner_position(PRIMARY.work_area, "top_left", 120)
    assert not frames[-1].quiet and b.mode is Mode.STAY
    assert any(f.bubble and f.bubble.text == "fyi" for f in frames)


def test_all_monitors_fullscreen_uses_game_monitor():
    b = make(); b.set_fullscreen(FullscreenInfo(monitors=(0, 1)), now=0.0)
    frames, _ = run(b, 2.0)
    assert frames[-1].center == corner_position(PRIMARY.work_area, "bottom_right", 120)


def test_exclusive_fullscreen_hides_until_it_ends():
    b = make(); b.set_fullscreen(FullscreenInfo(monitors=(0,), exclusive=True), now=0.0)
    frames, now = run(b, 1.5); assert frames[-1].visible is False and frames[-1].fps == 4
    b.set_fullscreen(NONE, now=now); frames, _ = run(b, 1.5, start=now); assert frames[-1].visible


def test_fullscreen_behaviour_ignore():
    b = make(fullscreen_behavior="ignore"); b.set_fullscreen(FS0, now=0.0)
    frames, _ = run(b, 2.0); assert not frames[-1].quiet and frames[-1].visible


def test_hide_keeps_queue_and_show_restores():
    b = make(); b.hide(); b.add_attention("x", important=True)
    f = b.tick(0.1, 0.03, FAR); assert not f.visible and f.badge_count == 1
    b.show(); f = b.tick(0.2, 0.03, FAR); assert f.visible and f.look == "alert"


def test_speaking_bubble_shows_even_when_quiet():
    b = make(); b.set_fullscreen(FS0, now=0.0); run(b, 2.0)
    b.set_voice_state(VoiceState.SPEAKING, "Two assignments are due Thursday, sir.")
    f = b.tick(2.1, 0.03, FAR)
    assert f.look == "speaking" and f.bubble.text == "Two assignments are due Thursday, sir."


def test_drag_drop_enters_stay_without_warp():
    b = make(); b.drop_at(Point(500, 500)); f = b.tick(0.1, 0.03, FAR)
    assert f.center == Point(500, 500) and f.warp is None and b.mode is Mode.STAY


def test_monitor_removed_pulls_him_back_on_screen():
    b = make(); b.drop_at(Point(2800, 500)); b.update_monitors([PRIMARY])
    assert PRIMARY.work_area.contains(b.tick(0.1, 0.03, FAR).center)


def test_quiet_hours_hold_ordinary_bubbles_but_he_still_roams():
    b = make(clock=lambda: datetime.time(23, 0), quiet_hours_enabled=True)
    b.add_attention("fyi", important=False)
    frames, _ = run(b, 15.0)
    assert all(f.bubble is None for f in frames)
    assert frames[0].center != frames[-1].center and b.mode is Mode.WANDER


def test_handle_event_dispatch():
    b = make()
    b.handle_event({"kind": "voice", "state": "listening"}, now=0.0); assert b.tick(0.1, 0.03, FAR).look == "listening"
    b.handle_event({"kind": "command", "name": "go", "target": "top_right"}, now=0.2); assert b.mode is Mode.STAY
    b.handle_event({"kind": "attention", "message": "hi", "important": True}, now=0.3); assert b.waiting_messages() == ["hi"]
    b.handle_event({"kind": "mystery"}, now=0.4)  # ignored, no exception


def test_click_while_quiet_shows_the_message():
    b = make(); b.set_fullscreen(FS0, now=0.0); _, now = run(b, 2.0)
    b.add_attention("Claude needs your OK", important=True)
    b.click(); f = b.tick(now + 0.03, 0.03, FAR)
    assert f.bubble is not None and f.bubble.text == "Claude needs your OK"


def test_hover_while_quiet_shows_message_without_clearing_it():
    b = make(); b.set_fullscreen(FS0, now=0.0); _, now = run(b, 2.0)
    b.add_attention("Claude needs your OK", important=True)
    b.hover(); f = b.tick(now + 0.03, 0.03, FAR)
    assert f.bubble.text == "Claude needs your OK" and f.look == "alert" and b.attention.waiting_count == 1


def test_monitor_unplugged_during_fullscreen_restores_on_screen():
    b = make(); b.drop_at(Point(3000, 500)); _, now = run(b, 0.1)
    b.set_fullscreen(FS0, now=now); _, now = run(b, 2.0, start=now)
    b.update_monitors([PRIMARY])
    f = b.tick(now + 0.03, 0.03, FAR)
    assert PRIMARY.work_area.contains(f.center) and f.quiet
    b.set_fullscreen(NONE, now=now); frames, _ = run(b, 2.0, start=now)
    assert PRIMARY.work_area.contains(frames[-1].center)
