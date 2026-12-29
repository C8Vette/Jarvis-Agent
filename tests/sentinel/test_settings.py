import datetime
import pytest
from sentinel.settings import SENTINEL_LOOKS, load_sentinel_settings, merge_sentinel_config, settings_to_dict


def test_defaults_when_section_missing():
    s = load_sentinel_settings({})
    assert (s.enabled, s.start_mode, s.size) == (True, "wander", 120)
    assert (s.wander_speed, s.restlessness, s.monitors) == ("normal", "medium", "all")
    assert s.eye_follows_cursor is True and s.hologram is False and s.saved_spots == []
    assert s.spot_names()[:4] == ["top_left", "top_right", "bottom_left", "bottom_right"]
    assert (s.default_stay_spot, s.fullscreen_monitor, s.fullscreen_corner) == ("bottom_right", "auto", "bottom_right")
    assert s.fullscreen_behavior == "warp_quiet" and s.avoid_areas == []
    assert s.quiet_hours_enabled is False and s.link_port == 8766


def test_bad_values_fall_back_to_defaults():
    s = load_sentinel_settings({"sentinel": {
        "size": "huge", "wander_speed": "warp9", "fullscreen_corner": "middle",
        "saved_spots": "nope", "avoid_areas": [[1, 2, 3]], "monitors": [0, "x"], "start_mode": 4}})
    assert s.size == 120 and s.wander_speed == "normal" and s.fullscreen_corner == "bottom_right"
    assert s.saved_spots == [] and s.avoid_areas == [] and s.monitors == [0] and s.start_mode == "wander"


def test_size_is_clamped():
    assert load_sentinel_settings({"sentinel": {"size": 10}}).size == 60
    assert load_sentinel_settings({"sentinel": {"size": 999}}).size == 300


def test_spot_lookup():
    s = load_sentinel_settings({"sentinel": {"default_stay_spot": "top_left",
        "saved_spots": [{"name": "Desk", "monitor": 1, "x": 400, "y": 300}]}})
    assert s.spot("top_right").corner == "top_right"
    assert s.spot("default").corner == "top_left"
    desk = s.spot("DESK")
    assert (desk.name, desk.monitor, desk.x, desk.y, desk.corner) == ("desk", 1, 400, 300, None)
    assert s.spot("kitchen") is None


def test_merge_keeps_unmentioned_keys_and_round_trips():
    merged = merge_sentinel_config({"size": 150}, {"hologram": True, "bogus": 1})
    assert merged["size"] == 150 and merged["hologram"] is True and "bogus" not in merged
    assert settings_to_dict(load_sentinel_settings({"sentinel": merged}))["hologram"] is True


def test_quiet_hours_window_crosses_midnight():
    s = load_sentinel_settings({"sentinel": {"quiet_hours_enabled": True, "quiet_start": "22:00", "quiet_end": "07:00"}})
    assert s.in_quiet_hours(datetime.time(23, 30)) and s.in_quiet_hours(datetime.time(6, 59))
    assert not s.in_quiet_hours(datetime.time(12, 0))
    assert not load_sentinel_settings({}).in_quiet_hours(datetime.time(23, 30))


def test_look_defaults_to_classic():
    assert SENTINEL_LOOKS == ("classic", "red", "orb", "cloud")
    assert load_sentinel_settings({}).look == "classic"


@pytest.mark.parametrize("bad", ["blue", 4, None, ["red"]])
def test_an_unknown_look_means_classic(bad):
    assert load_sentinel_settings({"sentinel": {"look": bad}}).look == "classic"


@pytest.mark.parametrize("look", ["classic", "red", "orb", "cloud"])
def test_look_survives_saving_other_settings(look):
    assert merge_sentinel_config({"look": look}, {"size": 200})["look"] == look
    assert merge_sentinel_config({"size": 200}, {"look": look}) == {**merge_sentinel_config({"size": 200}, {}), "look": look}
