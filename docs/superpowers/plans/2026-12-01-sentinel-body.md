# Sentinel Body Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Jarvis a desktop body: the Sentinel, a small wireframe-sphere eye that wanders the screen, warps to spots on command, goes quiet beside full-screen apps, and reacts to the voice loop.

**Architecture:** A new `sentinel/` package runs as its own process (`python main.py --sentinel`). All behaviour lives in pure, screen-free Python (settings, geometry, attention queue, motion, behaviour state machine) so it can be unit-tested. A thin PySide6 layer draws him and talks to Windows. The voice loop, router and Control Center reach him through a fire-and-forget UDP link on 127.0.0.1 that never raises and never blocks.

**Tech Stack:** Python 3.12, PySide6 (window, painter, tray), ctypes Win32 calls, stdlib `socket` for the link, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-sentinel-body-design.md` (visual reference: `docs/superpowers/specs/assets/2026-12-01-orb-mockups.html`, option D)

## Global Constraints

- Windows 11, Python 3.12, existing repo layout (`core/`, `skills/`, `ui/control_center/`, `config/`, `scripts/`). Run everything with `.venv\Scripts\python.exe`.
- PySide6 may be imported **only** in `sentinel/render.py`, `sentinel/screen.py` and `sentinel/app.py`. Every module the voice loop, router or Control Center imports (`sentinel/link.py`, `sentinel/settings.py`, `skills/sentinel.py`) must be stdlib + PyYAML only.
- The Sentinel link must never raise into its caller and never block for more than 50 ms (the 300 ms `is_running` ping excepted). If the Sentinel isn't running, the voice loop behaves exactly as today.
- Link is local-only: bind and send on `127.0.0.1`, default port `8766`, every datagram carries the token from `data/sentinel/link.token` (`data/` is already git-ignored).
- Colours: cyan `#4fd8ff` (79,216,255), amber `#ffb03b` (255,176,59). Warp lasts 0.6 s. Important bubble 8 s; ordinary bubble 4 s. Cursor-avoid distance 120 px. Default size 120 px.
- New runtime dependency goes in a new `requirements-sentinel.txt`; test dependency in a new `requirements-dev.txt`.
- New actions follow the existing pattern: `core/actions.py` registry + `config/permissions.yaml` `auto_allow` + `core/router.py` handler map + `core/llm_router.py` prompt.
- All coordinates in the pure modules are Qt logical pixels on the virtual desktop. Positions are the **centre** of the orb.

## Review Focus

- A monitor is unplugged or rearranged while he's running, or a saved spot names a monitor that no longer exists → he lands on the primary monitor, never off-screen. (Tests: Task 2 `test_spot_on_missing_monitor_falls_back_to_primary`, Task 5 `test_monitor_removed_pulls_him_back_on_screen`.)
- `config/device.yaml` `sentinel:` section hand-edited with wrong types or unknown names → defaults, never a crash. (Task 1 `test_bad_values_fall_back_to_defaults`.)
- Sentinel not running, stale token, or nothing on the port → voice loop unaffected, link calls return `False` fast. (Task 6 `test_notify_without_running_sentinel_is_fast_and_silent`; Task 9 `test_voice_turn_survives_link_failure`.)
- Alt-tabbing in and out of a game quickly → no warp ping-pong; full-screen must hold for 1.0 s before he goes quiet and be gone 1.0 s before he comes back. (Task 5 `test_flapping_fullscreen_does_not_warp`.)
- Taskbar on top/left, secondary monitor at negative coordinates, 150 % scaling → corners sit inside the visible work area. (Task 2 `test_top_left_respects_top_taskbar_and_negative_origin`; Task 8 `test_physical_to_logical_at_150_percent`.)

---

## File Structure

| File | Responsibility |
| --- | --- |
| `sentinel/__init__.py` | empty package marker |
| `sentinel/settings.py` | `SentinelSettings`, `Spot`, loading/merging the `sentinel:` config section |
| `sentinel/geometry.py` | `Point`, `Rect`, `Monitor`, corners, spot resolution, clamping |
| `sentinel/attention.py` | attention queue: amber, bubbles, quiet holding |
| `sentinel/motion.py` | `Wanderer` (where he drifts) and `Gaze` (where he looks) |
| `sentinel/behavior.py` | `SentinelBehavior` state machine → one `Frame` per tick; event dispatch |
| `sentinel/link.py` | UDP event link: encode/decode, `notify`, helpers, `LinkServer`, `is_running` |
| `sentinel/render.py` | PySide6 painter port of mockup D, `Look` blending, `render_to_image` |
| `sentinel/screen.py` | monitors from Qt, cursor, Win32 full-screen detection, click-through flags |
| `sentinel/app.py` | window, timers, mouse, right-click menu, tray, settings reload, `run_sentinel()` |
| `skills/sentinel.py` | voice action handlers, spot phrase parsing, starting the process |
| `tests/conftest.py`, `tests/sentinel/…`, `tests/test_voice_sentinel.py`, `tests/test_router_sentinel.py`, `tests/test_control_center_sentinel.py` | tests |
| `main.py` | `--sentinel` flag |
| `core/voice.py` | send voice states |
| `core/actions.py`, `config/permissions.yaml`, `core/router.py`, `core/llm_router.py` | five new actions |
| `core/control_center.py`, `ui/control_center/{index.html,app.js,styles.css}` | Sentinel tab, merge schema, test-signal endpoint |
| `scripts/start_sentinel.ps1`, `scripts/stop_sentinel.ps1`, background scripts, `README.md` | startup and docs |

---

### Task 1: Test setup and Sentinel settings

**Files:**
- Create: `requirements-sentinel.txt` (`PySide6>=6.7`), `requirements-dev.txt` (`pytest>=8.0`), `pytest.ini` (`[pytest]` / `testpaths = tests`), `tests/conftest.py`, `tests/sentinel/__init__.py`, `sentinel/__init__.py`, `sentinel/settings.py`
- Test: `tests/sentinel/test_settings.py`

**Interfaces:**
- Produces:
  - `CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")`
  - `@dataclass Spot(name: str, corner: str | None = None, monitor: int | None = None, x: int | None = None, y: int | None = None)`. `monitor=None` means the primary monitor.
  - `@dataclass SentinelSettings` with fields and defaults: `enabled=True`, `start_mode="wander"` (`wander|stay`), `size=120` (clamped 60–300), `wander_speed="normal"` (`slow|normal|fast`), `restlessness="medium"` (`low|medium|high`), `monitors: str | list[int] = "all"`, `eye_follows_cursor=True`, `hologram=False`, `saved_spots: list[Spot] = []` (custom spots only; corners are built in), `default_stay_spot="bottom_right"`, `fullscreen_monitor: str | int = "auto"`, `fullscreen_corner="bottom_right"`, `fullscreen_behavior="warp_quiet"` (`warp_quiet|hide|ignore`), `avoid_areas: list[tuple[int,int,int,int]] = []` (x, y, w, h), `quiet_hours_enabled=False`, `quiet_start="22:00"`, `quiet_end="07:00"`, `link_port=8766`
  - `SentinelSettings.spot(name: str) -> Spot | None`: corner names resolve to `Spot(name, corner=name)`; `"default"` resolves to `default_stay_spot`; custom names are matched lower-cased.
  - `SentinelSettings.spot_names() -> list[str]`: corners followed by custom names
  - `SentinelSettings.in_quiet_hours(t: datetime.time) -> bool`
  - `load_sentinel_settings(device: dict | None = None) -> SentinelSettings`: reads `device["sentinel"]`; with `None`, reads `load_device_config()`. Any invalid value falls back to its default. Custom spot names are stored lower-cased.
  - `settings_to_dict(s: SentinelSettings) -> dict`: YAML-ready; spots become dicts without `None` keys
  - `merge_sentinel_config(current: dict, incoming: object) -> dict`: overlays only valid keys from `incoming`; returns `settings_to_dict(load_sentinel_settings({"sentinel": merged}))`

- [ ] **Step 1: Install dev and Sentinel deps.** Run `.venv\Scripts\python.exe -m pip install -r requirements-sentinel.txt -r requirements-dev.txt`. Expected: PySide6 and pytest installed.
- [ ] **Step 2: Write `tests/conftest.py`.** It inserts the repo root on `sys.path` and calls `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")` before anything imports Qt.
- [ ] **Step 3: Write the failing tests**

```python
import datetime
from sentinel.settings import load_sentinel_settings, merge_sentinel_config, settings_to_dict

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
```

- [ ] **Step 4: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_settings.py -v`. Expected: FAIL, `ModuleNotFoundError: sentinel.settings`.
- [ ] **Step 5: Implement `sentinel/settings.py`** to the interfaces above. Validation lives in `load_sentinel_settings`; `merge_sentinel_config` reuses it.
- [ ] **Step 6: Run the tests again.** Expected: 6 passed.
- [ ] **Step 7: Commit**

```bash
git add requirements-sentinel.txt requirements-dev.txt pytest.ini tests/ sentinel/
git commit -m "feat(sentinel): settings model and test setup"
```

---

### Task 2: Geometry

**Files:**
- Create: `sentinel/geometry.py`
- Test: `tests/sentinel/test_geometry.py`

**Interfaces:**
- Consumes: `Spot` (Task 1)
- Produces:
  - `@dataclass(frozen=True) Point(x: float, y: float)` with `distance(other) -> float`
  - `@dataclass(frozen=True) Rect(x, y, w, h)` with `right`, `bottom`, `center -> Point`, `contains(p: Point) -> bool`, `inflated(d: float) -> Rect`
  - `@dataclass(frozen=True) Monitor(index: int, name: str, bounds: Rect, work_area: Rect, primary: bool)`. `name` is the Windows device name, e.g. `\\.\DISPLAY1`.
  - `corner_position(work_area: Rect, corner: str, size: int, margin: int = 24) -> Point`
  - `clamp_center(p: Point, area: Rect, size: int) -> Point`: keeps the whole orb inside `area`
  - `primary_monitor(monitors: list[Monitor]) -> Monitor`
  - `nearest_monitor(p: Point, monitors: list[Monitor]) -> Monitor`: by distance to the work area
  - `resolve_spot(spot: Spot, monitors: list[Monitor], size: int) -> Point`: a corner spot gives `corner_position` on its monitor; an x/y spot gives that point clamped into its monitor's work area; a missing monitor index falls back to the primary

- [ ] **Step 1: Write the failing tests**

```python
from sentinel.geometry import Point, Rect, Monitor, corner_position, resolve_spot, nearest_monitor
from sentinel.settings import Spot

PRIMARY = Monitor(0, r"\\.\DISPLAY1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)
LEFT = Monitor(1, r"\\.\DISPLAY2", Rect(-2560, 0, 2560, 1440), Rect(-2560, 48, 2560, 1392), False)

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
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_geometry.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `sentinel/geometry.py`** to the interfaces above.
- [ ] **Step 4: Run the tests again.** Expected: 6 passed.
- [ ] **Step 5: Commit:** `git add sentinel/geometry.py tests/sentinel/test_geometry.py && git commit -m "feat(sentinel): geometry and spot resolution"`

---

### Task 3: Attention queue

**Files:**
- Create: `sentinel/attention.py`
- Test: `tests/sentinel/test_attention.py`

**Interfaces:**
- Produces:
  - `IMPORTANT_SECONDS = 8.0`, `ORDINARY_SECONDS = 4.0`
  - `@dataclass(frozen=True) Bubble(text: str, seconds: float, amber: bool, more_waiting: int = 0)`
  - `class AttentionQueue` with:
    - `add(message: str, important: bool, quiet: bool) -> Bubble | None`
    - `click() -> Bubble | None`: pops the newest important message
    - `dismiss() -> None`: pops the newest important message without showing it
    - `end_quiet() -> list[Bubble]`: held ordinary messages first, then the newest important one if any are waiting
    - properties `amber: bool`, `waiting_count: int` (important messages waiting), `badge_count: int` (waiting + held), `waiting_messages() -> list[str]` (newest first)

- [ ] **Step 1: Write the failing tests**

```python
from sentinel.attention import AttentionQueue

def test_important_outside_quiet_shows_bubble_and_stays_amber():
    q = AttentionQueue()
    b = q.add("Claude needs your OK", important=True, quiet=False)
    assert (b.text, b.seconds, b.amber) == ("Claude needs your OK", 8.0, True)
    assert q.amber and q.waiting_count == 1

def test_click_shows_newest_then_next_and_clears():
    q = AttentionQueue(); q.add("one", True, False); q.add("two", True, False)
    b = q.click(); assert (b.text, b.more_waiting) == ("two", 1)
    b = q.click(); assert (b.text, b.more_waiting) == ("one", 0)
    assert q.click() is None and not q.amber

def test_dismiss_removes_newest_without_bubble():
    q = AttentionQueue(); q.add("one", True, False); q.add("two", True, False); q.dismiss()
    assert q.waiting_messages() == ["one"]

def test_ordinary_outside_quiet_is_brief_and_not_amber():
    q = AttentionQueue(); b = q.add("fyi", False, False)
    assert b.seconds == 4.0 and not b.amber and not q.amber and q.badge_count == 0

def test_quiet_holds_everything_silently_then_delivers():
    q = AttentionQueue()
    assert q.add("fyi", False, quiet=True) is None
    assert q.add("urgent", True, quiet=True) is None
    assert q.amber and q.badge_count == 2
    assert [(b.text, b.amber) for b in q.end_quiet()] == [("fyi", False), ("urgent", True)]
    assert q.waiting_count == 1 and q.badge_count == 1
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_attention.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/attention.py`.**
- [ ] **Step 4: Run the tests again.** Expected: 5 passed.
- [ ] **Step 5: Commit:** `git add sentinel/attention.py tests/sentinel/test_attention.py && git commit -m "feat(sentinel): attention queue"`

---

### Task 4: Motion (wandering and gaze)

**Files:**
- Create: `sentinel/motion.py`
- Test: `tests/sentinel/test_motion.py`

**Interfaces:**
- Consumes: `SentinelSettings` (Task 1); `Point`, `Rect`, `Monitor` (Task 2)
- Produces:
  - `SPEEDS = {"slow": 60.0, "normal": 110.0, "fast": 180.0}` (cruise px/s)
  - `PAUSES = {"low": (6.0, 12.0), "medium": (3.0, 7.0), "high": (1.5, 4.0)}` (pause seconds at each stop)
  - `CURSOR_AVOID_PX = 120`
  - `class Wanderer(settings: SentinelSettings, rng: random.Random)` with:
    - `allowed_monitors(monitors) -> list[Monitor]`: `settings.monitors`, or all of them when the setting matches none
    - `pick_target(current: Point, monitors) -> Point`: random point inside an allowed work area (orb fully inside), at least 200 px from `current`, outside every avoid area inflated by `size/2`; 20 tries, then `current`
    - `step(pos: Point, dt: float, now: float, cursor: Point, monitors) -> Point`: eased move toward the target, pausing on arrival for a random `PAUSES` duration, then picking a new target. The very first step starts moving at once, with no opening pause. If the cursor is within `CURSOR_AVOID_PX`, he moves directly away at 1.5× cruise until 140 px clear.
    - `reset() -> None`: forgets the target, so the next step picks a new one
  - `class Gaze(rng: random.Random)` with:
    - `update(now: float, center: Point, cursor: Point, follow_cursor: bool) -> Point`. Priority: (1) the cursor, if it moved in the last 2.0 s and `follow_cursor`; (2) the centre of the window noted in the last 3.0 s; (3) a random glance point within 400 px, re-picked every 2–5 s.
    - `note_window(rect: Rect, now: float) -> None`

- [ ] **Step 1: Write the failing tests**

```python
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
    assert g.update(5.1, c, Point(20, 20), True) == Point(1200, 150)        # cursor idle → new window
    assert g.update(5.2, c, Point(30, 30), False) == Point(1200, 150)       # following off → ignore cursor
    assert g.update(20.0, c, Point(30, 30), False).distance(c) <= 400       # nothing new → glance
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_motion.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/motion.py`.** Use smoothstep easing over the leg's distance at cruise speed.
- [ ] **Step 4: Run the tests again.** Expected: 5 passed.
- [ ] **Step 5: Commit:** `git add sentinel/motion.py tests/sentinel/test_motion.py && git commit -m "feat(sentinel): wandering and gaze"`

---

### Task 5: Behaviour state machine

**Files:**
- Create: `sentinel/behavior.py`
- Test: `tests/sentinel/test_behavior.py`

**Interfaces:**
- Consumes: Tasks 1–4
- Produces:
  - `class Mode(str, Enum)`: `WANDER = "wander"`, `STAY = "stay"`
  - `class VoiceState(str, Enum)`: `IDLE`, `LISTENING`, `THINKING`, `SPEAKING` (values are lower-case names)
  - `@dataclass(frozen=True) FullscreenInfo(monitors: tuple[int, ...] = (), exclusive: bool = False)`
  - `WARP_SECONDS = 0.6`, `FULLSCREEN_DEBOUNCE = 1.0`, `VOICE_TEXT_SECONDS = 6.0`
  - `@dataclass(frozen=True) Frame(visible: bool, center: Point, gaze: Point, look: str, fps: int, warp: float | None, bubble: Bubble | None, quiet: bool, badge_count: int)`
    - `look` is one of `idle|listening|thinking|speaking|alert`
    - `warp` is progress 0..1. The centre switches from origin to destination at 0.5.
  - `class SentinelBehavior(settings, monitors, start: Point | None = None, rng: random.Random | None = None, clock: Callable[[], datetime.time] | None = None)` with:
    - attribute `mode: Mode` (starts from `settings.start_mode`; STAY starts at the default stay spot)
    - commands: `go_to(spot_name: str) -> bool` (warp + STAY; unknown name → `False`), `stay_here()`, `wander()`, `hide()`, `show()`, `drop_at(p: Point)` (STAY at the clamped `p`, no warp), `save_spot(name: str) -> Spot` (current centre, current monitor)
    - inputs:
      - `set_voice_state(state: VoiceState, text: str = "")`
      - `add_attention(message: str, important: bool)`
      - `click()`, `dismiss()`
      - `set_fullscreen(info: FullscreenInfo, now: float)`
      - `note_window(rect: Rect, now: float)`
      - `update_settings(settings)`, `update_monitors(monitors)`
    - `handle_event(event: dict, now: float) -> None`, a dispatcher for link events:
      - `{"kind":"voice","state":…,"text":…}`
      - `{"kind":"attention","message":…,"important":…}`
      - `{"kind":"command","name":"go|stay|wander|hide|show","target":…}`
      - unknown kinds are ignored
    - `waiting_messages() -> list[str]`
    - `tick(now: float, dt: float, cursor: Point) -> Frame`

**Rules the tests pin:**
- **Look precedence:** voice state (unless IDLE), then `alert` if attention is amber, then `idle`.
- **Speaking text:** a SPEAKING bubble always shows the text, quiet or not. An IDLE state with non-empty text shows that text for `VOICE_TEXT_SECONDS` (muted replies).
- **Quiet** = full-screen quiet, or the time from `clock()` falling in quiet hours. Quiet hours do not stop wandering.
- **Full-screen debounce:** full-screen must persist `FULLSCREEN_DEBOUNCE` before it counts, and must be absent that long before it ends.
- **`warp_quiet` on entry:**
  - Remember the mode and spot.
  - Warp to `fullscreen_corner` on `fullscreen_monitor`, or, when that's `"auto"` or itself full-screen, on the first non-full-screen monitor (primary first, then index order). If all monitors are full-screen, use the first full-screen monitor.
  - Freeze movement and set `fps = 10`.
- **`exclusive=True`, or `fullscreen_behavior == "hide"`:** invisible until full-screen ends.
- **`ignore`:** nothing changes.
- **On exit:**
  - Restore the remembered mode. STAY warps back to its spot; WANDER resumes from where he is.
  - Feed `AttentionQueue.end_quiet()` bubbles out one after another.
  - A command given during full-screen replaces the remembered mode.
- **fps:** 60 while moving, warping or SPEAKING; 30 otherwise; 10 when full-screen quiet; 4 when invisible.
- **Monitors change:** if his centre is no longer inside any work area, he is clamped onto the nearest monitor (no warp).

- [ ] **Step 1: Write the failing tests** (shared helpers at the top of the file)

```python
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
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_behavior.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/behavior.py`.** Use `Wanderer` for WANDER movement, `Gaze` for `Frame.gaze` (using `settings.eye_follows_cursor`) and `AttentionQueue` for bubbles. Bubble timers count down in `tick`.
- [ ] **Step 4: Run the tests again.** Expected: 14 passed.
- [ ] **Step 5: Commit:** `git add sentinel/behavior.py tests/sentinel/test_behavior.py && git commit -m "feat(sentinel): behaviour state machine"`

---

### Task 6: Event link

**Files:**
- Create: `sentinel/link.py`
- Test: `tests/sentinel/test_link.py`

**Interfaces:**
- Consumes: `load_sentinel_settings` (Task 1) for the default port
- Produces:
  - `TOKEN_PATH = ROOT / "data" / "sentinel" / "link.token"` (module attribute, so tests can patch it)
  - `MAX_BYTES = 8192`
  - `class SentinelAlreadyRunning(RuntimeError)`
  - `make_event(kind: str, **fields) -> dict`: returns `{"kind": kind, **fields}`
  - `encode_event(event: dict, token: str) -> bytes`
  - `decode_event(data: bytes, token: str) -> dict | None`: `None` on a bad token, bad JSON, a non-dict or anything over `MAX_BYTES`
  - `notify(event: dict, port: int | None = None) -> bool`: never raises. Reads the token file; `False` if it's missing or the send fails.
  - `send_voice_state(state: str, text: str = "", port: int | None = None) -> bool`
  - `send_attention(message: str, important: bool = True, port: int | None = None) -> bool`
  - `send_command(name: str, target: str = "", port: int | None = None) -> bool`
  - `is_running(timeout: float = 0.3, port: int | None = None) -> bool`: sends `ping`, waits for a `pong` with the same token. On Windows, catch `ConnectionResetError` (ICMP port unreachable) and return `False`.
  - `class LinkServer(port: int, on_event: Callable[[dict], None])` with:
    - `start() -> LinkServer`: binds `127.0.0.1:port` **without** `SO_REUSEADDR`. Raises `SentinelAlreadyRunning` if the port is taken. Writes a fresh `secrets.token_urlsafe(24)` to `TOKEN_PATH` and runs a daemon receive thread that answers pings and calls `on_event` for everything else.
    - `stop()`
    - attribute `port: int` (the real port when started with 0)

- [ ] **Step 1: Write the failing tests**

```python
import time, pytest
from sentinel import link
from sentinel.link import (LinkServer, SentinelAlreadyRunning, decode_event, encode_event,
                           is_running, make_event, notify, send_attention)

@pytest.fixture(autouse=True)
def token_file(tmp_path, monkeypatch):
    monkeypatch.setattr(link, "TOKEN_PATH", tmp_path / "link.token")

def test_round_trip_and_token_check():
    raw = encode_event(make_event("attention", message="hi", important=True), token="abc")
    assert decode_event(raw, "abc")["message"] == "hi"
    assert decode_event(raw, "zzz") is None
    assert decode_event(b"not json", "abc") is None
    assert decode_event(b"x" * 9000, "abc") is None

def test_notify_without_running_sentinel_is_fast_and_silent():
    t = time.perf_counter()
    assert notify(make_event("voice", state="idle")) is False
    assert time.perf_counter() - t < 0.05

def test_server_receives_events_and_answers_ping():
    got = []; srv = LinkServer(0, got.append).start()
    try:
        assert send_attention("hello", True, port=srv.port) is True
        deadline = time.time() + 1
        while not got and time.time() < deadline: time.sleep(0.01)
        assert got[0]["kind"] == "attention" and got[0]["message"] == "hello"
        assert is_running(port=srv.port) is True
    finally:
        srv.stop()
    assert is_running(timeout=0.2, port=srv.port) is False

def test_second_server_on_same_port_refuses():
    srv = LinkServer(0, lambda e: None).start()
    try:
        with pytest.raises(SentinelAlreadyRunning):
            LinkServer(srv.port, lambda e: None).start()
    finally:
        srv.stop()
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_link.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/link.py`** (stdlib only).
- [ ] **Step 4: Run the tests again.** Expected: 4 passed.
- [ ] **Step 5: Commit:** `git add sentinel/link.py tests/sentinel/test_link.py && git commit -m "feat(sentinel): local event link"`

---

### Task 7: Renderer

**Files:**
- Create: `sentinel/render.py`
- Test: `tests/sentinel/test_render.py`

**Interfaces:**
- Produces:
  - `@dataclass Look(energy: float, speed: float, spread: float, tight: float, alert: float)`
  - `LOOKS: dict[str, Look]`, copied from the mockup's `STATES`:
    - `idle (.25,.45,0,0,0)`
    - `listening (.45,.6,0,1,0)`
    - `thinking (.55,2.2,1,0,0)`
    - `speaking (.8,.8,0,0,0)`
    - `alert (.6,.7,0,0,1)`
  - `blend(cur: Look, target: Look, dt: float) -> Look`: moves each field `min(1, dt*3)` of the way
  - `fake_voice_level(t: float) -> float`: the mockup's `voice()` rhythm
  - `canvas_side(size: int) -> int`: returns `int(size * 2.5)`. The orb centre is at `(side/2, side*0.42)` and the radius is `size/2`; the bubble is drawn below by `app.py`.
  - `class SentinelPainter(seed: int = 7)`:
    - Builds 84 Fibonacci-sphere nodes, joined by edges shorter than 0.42.
    - `paint(p: QPainter, size: int, look: Look, gaze: tuple[float, float], t: float, dt: float, voice: float = 0.0, warp: float | None = None) -> None`
    - `gaze` is a unit-ish direction (−1..1, −1..1).
    - Port of mockup `drawSentinel` plus the ambient glow and listening ripple. Colours mix cyan→amber by `look.alert`. Blinks every 2.5–7 s.
    - Warp: scale `1 - warp*2` for warp < 0.5, then `(warp - 0.5)*2`, with a white flash peaking at 0.5.
  - `render_to_image(painter: SentinelPainter, size: int, look: Look, gaze=(0.0, 0.0), t: float = 1.0, voice: float = 0.0, warp: float | None = None) -> QImage`: a transparent `canvas_side × canvas_side` ARGB image

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_render.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/render.py`** by porting `drawSentinel` from `docs/superpowers/specs/assets/2026-12-01-orb-mockups.html`. Use additive blending (`CompositionMode_Plus`) as the mockup does with `lighter`.
- [ ] **Step 4: Run the tests again.** Expected: 4 passed.
- [ ] **Step 5: Look at it.** Run `.venv\Scripts\python.exe -c "from PySide6.QtWidgets import QApplication; a=QApplication([]); from sentinel.render import *; render_to_image(SentinelPainter(),120,LOOKS['thinking']).save('data/sentinel-preview.png')"` and open `data/sentinel-preview.png`. Expected: it matches mockup D's look (wireframe sphere, eye, glow).
- [ ] **Step 6: Commit:** `git add sentinel/render.py tests/sentinel/test_render.py && git commit -m "feat(sentinel): renderer"`

---

### Task 8: Screen adapter, window, tray and `--sentinel`

**Files:**
- Create: `sentinel/screen.py`, `sentinel/app.py`
- Modify: `main.py` (add a `--sentinel` flag that calls `sentinel.app.run_sentinel()`)
- Test: `tests/sentinel/test_screen.py`

**Interfaces:**
- Consumes: everything above
- Produces (`sentinel/screen.py`):
  - `list_monitors() -> list[Monitor]`: from `QGuiApplication.screens()`, logical px; `name = screen.name()`; `primary` from `primaryScreen()`
  - `cursor_pos() -> Point`: `QCursor.pos()`
  - `is_fullscreen_rect(window: Rect, monitor: Rect, window_class: str) -> bool`, pure. `True` when the window covers the monitor within 1 px **and** `window_class` is not one of `Progman`, `WorkerW`, `Shell_TrayWnd`, `Shell_SecondaryTrayWnd`.
  - `physical_to_logical(r: Rect, monitor_physical: Rect, monitor_logical: Rect) -> Rect`, pure: scales each axis by logical/physical size and rounds every field to an `int`
  - `detect_fullscreen(monitors: list[Monitor], own_hwnds: set[int]) -> FullscreenInfo`:
    - Uses ctypes: `GetForegroundWindow`, `GetWindowRect`, `GetClassNameW`, `MonitorFromWindow`, `GetMonitorInfoW` (`MONITORINFOEXW.szDevice` is matched to `Monitor.name`).
    - `exclusive = SHQueryUserNotificationState() == 3` (`QUNS_RUNNING_D3D_FULL_SCREEN`).
    - Ignores own windows. Returns `FullscreenInfo()` on any error.
  - `foreground_window_rect(monitors, own_hwnds) -> Rect | None`: in logical px
  - `set_window_flags(hwnd: int, click_through: bool) -> None`: always `WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED`; adds or removes `WS_EX_TRANSPARENT`
- Produces (`sentinel/app.py`):
  - `run_sentinel() -> None`:
    - Exits quietly if `enabled` is false.
    - If `LinkServer.start()` raises `SentinelAlreadyRunning`, prints "Sentinel is already running." and exits 0.
    - Otherwise builds the window and tray, then runs the Qt loop.
  - `class SentinelWindow(QWidget)`:
    - Frameless, `WindowStaysOnTopHint | Tool`, `WA_TranslucentBackground`, `WA_ShowWithoutActivating`, sized `canvas_side(size)` plus room for the bubble.
    - A `QTimer` drives `behavior.tick` at `Frame.fps`; each frame moves the window so the orb centre sits at `Frame.center`.
    - `Frame.gaze` is converted to a direction `(gaze - center) / 300`, clamped to length 1.
    - Bubble: a rounded box below the orb with the mockup's colours and an amber variant; shows `+N` when `more_waiting > 0`.
    - Mouse:
      - Left-press, then a move over 5 px, is a drag; release calls `drop_at`.
      - A left click without a drag calls `click()`.
      - Right-click opens the menu: Wander, Stay here, Go to ▸ (all `spot_names()`), Save this spot… (`QInputDialog`), Dismiss (only while amber), Hide, Settings… (opens `http://127.0.0.1:8765`), Quit.
      - Save this spot… persists the new spot: `merge_sentinel_config(device["sentinel"], {"saved_spots": [...existing, new]})`, then `save_device_config`.
  - A link event is emitted through a Qt `Signal(dict)` to `behavior.handle_event` on the GUI thread.
  - Timers:
    - Full-screen poll every 500 ms → `set_fullscreen`
    - Foreground poll every 500 ms → `note_window` when the rect changes
    - Settings reload when `config/device.yaml`'s mtime changes, checked every 2 s → `update_settings`, plus re-applying size and hologram
    - `QGuiApplication.screenAdded/screenRemoved` → `update_monitors`
  - `QSystemTrayIcon`:
    - Icon: a 32 px `render_to_image` with a red badge digit when `badge_count > 0`.
    - Menu: Show/Hide, Wander, Stay here, Waiting messages ▸ (selecting one shows it), Settings…, Quit.
  - Quit stops the `LinkServer` and exits the Sentinel only.

- [ ] **Step 1: Write the failing tests**

```python
from sentinel.geometry import Rect
from sentinel.screen import is_fullscreen_rect, physical_to_logical

MON = Rect(0, 0, 2560, 1440)

def test_fullscreen_window_detected():
    assert is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "UnrealWindow")
    assert is_fullscreen_rect(Rect(-1, -1, 2562, 1442), MON, "Chrome_WidgetWin_1")

def test_desktop_and_taskbar_never_count():
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "WorkerW")
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "Progman")

def test_maximised_window_is_not_fullscreen():
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1392), MON, "Notepad")

def test_physical_to_logical_at_150_percent():
    logical_mon = Rect(1707, 0, 1707, 960)   # second 2560×1440 monitor at 150 %
    phys_mon = Rect(2560, 0, 2560, 1440)
    assert physical_to_logical(Rect(2560 + 300, 150, 600, 300), phys_mon, logical_mon) == Rect(1907, 100, 400, 200)
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/sentinel/test_screen.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `sentinel/screen.py`**, then `sentinel/app.py`, then the `main.py` flag.
- [ ] **Step 4: Run all the tests.** `.venv\Scripts\python.exe -m pytest -v`. Expected: all pass.
- [ ] **Step 5: Manual check.** Run `.venv\Scripts\python.exe main.py --sentinel` and confirm each of the following:
  - He wanders across both monitors, pauses, and glances at the cursor and at newly focused windows.
  - Bringing the cursor close makes him drift aside.
  - Right-click → Go to → top_left warps him there (collapse, flash, pop) and he stays.
  - Dragging him drops him in stay mode.
  - Opening a YouTube video full-screen (F) on monitor 1 moves him, within about 1.5 s, to the bottom-right of monitor 2, where he stops roaming. Leaving full-screen restores him.
  - The tray icon menu works, and Quit closes only him.
  - CPU in Task Manager is under 3 % while he's paused.
- [ ] **Step 6: Commit:** `git add sentinel/screen.py sentinel/app.py main.py tests/sentinel/test_screen.py && git commit -m "feat(sentinel): desktop window, tray and --sentinel"`

---

### Task 9: Voice loop sends states

**Files:**
- Modify: `core/voice.py` (wake detection in `run_voice_loop`, `_listen_once`, `_handle_command`, `_run_conversation_session`, `run_push_to_talk_loop`)
- Test: `tests/test_voice_sentinel.py`

**Interfaces:**
- Consumes: `send_voice_state(state: str, text: str = "") -> bool` from `sentinel.link`, imported in `core/voice.py` as `from sentinel.link import send_voice_state`. Call it with positional arguments only (`send_voice_state("speaking", response)`); the tests replace it with a two-positional-argument fake.

**Calls to add:**
- wake word detected → `"listening"`
- `_listen_once`, after recording and before transcription → `"thinking"`
- `_handle_command`, with a response:
  - if speaking: `"speaking"` with the response text before `speak()`, then `"idle"` after it
  - if not speaking: `"idle"` with the response text
- no command heard / session end → `"idle"`

- [ ] **Step 1: Write the failing tests**

```python
import core.voice as voice

class FakeSession:
    def __init__(self, speak): self.should_speak = speak
    def process_text(self, text): return "Opening Steam, sir."

def test_voice_turn_reports_states_in_order(monkeypatch):
    calls = []
    monkeypatch.setattr(voice, "send_voice_state", lambda s, t="": calls.append((s, t)) or True)
    monkeypatch.setattr(voice, "speak", lambda speaker, text: calls.append(("spoke", text)))
    monkeypatch.setattr(voice, "Speaker", lambda: object())
    voice._handle_command(FakeSession(True), object(), "open steam")
    assert calls == [("speaking", "Opening Steam, sir."), ("spoke", "Opening Steam, sir."), ("idle", "")]

def test_muted_turn_shows_text_as_idle(monkeypatch):
    calls = []
    monkeypatch.setattr(voice, "send_voice_state", lambda s, t="": calls.append((s, t)) or True)
    voice._handle_command(FakeSession(False), object(), "open steam")
    assert calls == [("idle", "Opening Steam, sir.")]

def test_voice_turn_survives_link_failure(monkeypatch):
    monkeypatch.setattr(voice, "send_voice_state", lambda s, t="": False)
    monkeypatch.setattr(voice, "speak", lambda speaker, text: None)
    monkeypatch.setattr(voice, "Speaker", lambda: object())
    voice._handle_command(FakeSession(True), object(), "open steam")  # no exception
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_voice_sentinel.py -v`. Expected: FAIL (`send_voice_state` not in `core.voice`).
- [ ] **Step 3: Add the import and the calls listed under Interfaces.**
- [ ] **Step 4: Run all the tests.** `.venv\Scripts\python.exe -m pytest -v`. Expected: all pass.
- [ ] **Step 5: Manual check.** With the Sentinel running, start `python main.py --voice` and say "hey Jarvis, what mode are you in". The eye listens, thinks, then speaks with a bubble. Then quit the Sentinel and repeat: the voice loop behaves exactly as before.
- [ ] **Step 6: Commit:** `git add core/voice.py tests/test_voice_sentinel.py && git commit -m "feat(voice): drive Sentinel states"`

---

### Task 10: Voice commands for the Sentinel

**Files:**
- Create: `skills/sentinel.py`
- Modify: `core/actions.py`, `config/permissions.yaml` (`auto_allow`), `core/router.py` (import, handler map, `_local_route` rules placed **before** the open-verb rules), `core/llm_router.py` (action list and one rule line per action)
- Test: `tests/test_router_sentinel.py`

**Interfaces:**
- Consumes: `send_command`, `is_running` (Task 6); `load_sentinel_settings` (Task 1)
- Produces:
  - Actions, each `AUTO_ALLOW` with `risk="ui_presence"`: `sentinel_go`, `sentinel_stay`, `sentinel_wander`, `sentinel_hide`, `sentinel_show`
  - `normalize_spot(phrase: str, settings: SentinelSettings) -> str | None`:
    - Strips "the", "your", "corner", "spot", "to", "over".
    - Maps "upper/top" + "left/right" and "lower/bottom" + "left/right" to corner names.
    - "corner", "your corner" and "home" → `"default"`.
    - Saved spot names pass through.
    - Anything else → `None`.
  - `spot_from_phrase(phrase: str) -> str | None`: returns `normalize_spot(phrase, load_sentinel_settings())`. The router calls this; it never imports settings itself.
  - `skills/sentinel.py` imports `is_running` and `send_command` by name (`from sentinel.link import is_running, send_command`) and `subprocess` as a module, so the tests can patch them.
  - Handlers (`str -> str`): `sentinel_go(target)`, `sentinel_stay(_)`, `sentinel_wander(_)`, `sentinel_hide(_)`, `sentinel_show(_)`
    - Disabled in settings → `"The Sentinel is turned off in settings, sir."`
    - `sentinel_show` when not running → starts `[sys.executable, str(ROOT / "main.py"), "--sentinel"]` with `creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW`, then returns `"Here I am, sir."`
    - Other commands when not running → `"The Sentinel isn't running. Say 'come back' to bring him up."`
    - Unknown spot → `"I don't know that spot, sir."`
  - Local phrases:

    | Phrase | Action |
    | --- | --- |
    | `go to <spot>` / `move to <spot>` / `warp to <spot>`, **only when `normalize_spot` returns a name** | `sentinel_go` |
    | `stay there` / `stay here` / `stay put` | `sentinel_stay` |
    | `you can wander` / `go wander` / `wander` / `roam` | `sentinel_wander` |
    | `hide` / `hide yourself` | `sentinel_hide` |
    | `come back` / `show yourself` | `sentinel_show` |

- [ ] **Step 1: Write the failing tests**

```python
import core.router as router
import skills.sentinel as sentinel_skill
from sentinel.settings import load_sentinel_settings

S = load_sentinel_settings({"sentinel": {"saved_spots": [{"name": "desk", "x": 10, "y": 10}]}})

def test_normalize_spot():
    assert sentinel_skill.normalize_spot("the top right corner", S) == "top_right"
    assert sentinel_skill.normalize_spot("lower left", S) == "bottom_left"
    assert sentinel_skill.normalize_spot("your corner", S) == "default"
    assert sentinel_skill.normalize_spot("Desk", S) == "desk"
    assert sentinel_skill.normalize_spot("youtube", S) is None

def capture(monkeypatch):
    seen = []
    monkeypatch.setattr(router, "_dispatch_action", lambda a, t, c: seen.append((a, t)) or "ok")
    monkeypatch.setattr(sentinel_skill, "load_sentinel_settings", lambda *a: S)
    return seen

def test_local_phrases_route_to_sentinel(monkeypatch):
    seen = capture(monkeypatch)
    for phrase in ["go to the top right", "stay put", "you can wander", "hide", "come back"]:
        router.route_command(phrase, allow_llm=False)
    assert [a for a, _ in seen] == ["sentinel_go", "sentinel_stay", "sentinel_wander", "sentinel_hide", "sentinel_show"]
    assert seen[0][1] == "top_right"

def test_go_to_website_still_opens_website(monkeypatch):
    seen = capture(monkeypatch)
    router.route_command("go to youtube", allow_llm=False)
    assert seen[0][0] == "open_website"

def test_commands_when_not_running(monkeypatch):
    monkeypatch.setattr(sentinel_skill, "load_sentinel_settings", lambda *a: S)
    monkeypatch.setattr(sentinel_skill, "is_running", lambda *a, **k: False)
    assert "isn't running" in sentinel_skill.sentinel_wander("")
    started = []
    monkeypatch.setattr(sentinel_skill.subprocess, "Popen", lambda *a, **k: started.append(a))
    assert sentinel_skill.sentinel_show("") == "Here I am, sir." and started
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_router_sentinel.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `skills/sentinel.py`.** Register the five actions in `core/actions.py`, add them to `config/permissions.yaml` `auto_allow`, wire the router, and add the LLM prompt lines.
- [ ] **Step 4: Run all the tests.** `.venv\Scripts\python.exe -m pytest -v`. Expected: all pass.
- [ ] **Step 5: Commit:** `git add skills/sentinel.py core/actions.py config/permissions.yaml core/router.py core/llm_router.py tests/test_router_sentinel.py && git commit -m "feat(sentinel): voice commands"`

---

### Task 11: Control Center Sentinel tab

**Files:**
- Modify: `core/control_center.py`:
  - `_merge_device_config`: `if "sentinel" in payload:` calls `merge_sentinel_config`
  - `_state()`: adds `"sentinel"` (from `settings_to_dict`) and `"sentinel_running"` (`is_running(0.2)`)
  - `do_POST`: handles `/api/sentinel/test-signal`
- Modify: `ui/control_center/index.html` (Sentinel tab button and panel), `ui/control_center/app.js` (populate, save and test-signal handlers, following the existing `saveVoice` pattern), `ui/control_center/styles.css` (only if the existing classes don't cover it)
- Test: `tests/test_control_center_sentinel.py`

**Interfaces:**
- Consumes: `merge_sentinel_config`, `settings_to_dict`, `load_sentinel_settings` (Task 1); `send_attention`, `is_running` (Task 6), imported by name at the top of `core/control_center.py` so the test can patch `cc.send_attention`
- Produces:
  - `POST /api/sentinel/test-signal`:
    - Body: `{"important": bool}`. Token header required, as for the other POSTs.
    - Calls `send_attention("Test signal, sir. This is how I'll get your attention.", important)`.
    - Returns `{"ok": <bool sent>}`.
  - UI fields, one per setting in the spec's table:
    - selects for the enums
    - number for size
    - checkboxes for the booleans
    - rows editor for saved spots: name, monitor, then corner **or** x/y
    - rows editor for avoid areas: x, y, w, h
    - time inputs for quiet hours
    - a running/not-running indicator
    - buttons: "Save Sentinel", "Send test signal" (important) and "Send ordinary test"
  - If `ok` is false, the status line reads "The Sentinel isn't running."

- [ ] **Step 1: Write the failing tests**

```python
import json, threading, urllib.request
from http.server import ThreadingHTTPServer
import core.control_center as cc

def test_merge_device_config_sanitises_sentinel():
    out = cc._merge_device_config({"sentinel": {"size": 150}}, {"sentinel": {"hologram": True, "wander_speed": "warp9"}})
    assert out["sentinel"]["size"] == 150 and out["sentinel"]["hologram"] is True
    assert out["sentinel"]["wander_speed"] == "normal"

def test_test_signal_endpoint(monkeypatch):
    sent = []
    monkeypatch.setattr(cc, "send_attention", lambda m, important=True, port=None: sent.append((m, important)) or True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), cc._handler("tok"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/api/sentinel/test-signal",
            data=json.dumps({"important": False}).encode(), method="POST",
            headers={"Content-Type": "application/json", "X-Jarvis-Control-Token": "tok"})
        assert json.load(urllib.request.urlopen(req)) == {"ok": True}
        assert sent == [("Test signal, sir. This is how I'll get your attention.", False)]
    finally:
        server.shutdown()
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_control_center_sentinel.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement the server changes, then the UI.**
- [ ] **Step 4: Run all the tests.** `.venv\Scripts\python.exe -m pytest -v`. Expected: all pass.
- [ ] **Step 5: Manual check.** Run `python main.py --control-center` and `python main.py --sentinel`, then open `http://127.0.0.1:8765` → Sentinel tab:
  - Change the size, then Save: he resizes within 2 s.
  - Turn on Hologram: clicks pass through him.
  - Send test signal: he turns amber with the bubble; clicking him clears it.
  - Send ordinary test: a 4 s bubble, no amber.
  - Stop the Sentinel, then send: the status says he isn't running.
- [ ] **Step 6: Commit:** `git add core/control_center.py ui/control_center tests/test_control_center_sentinel.py && git commit -m "feat(control-center): Sentinel tab and test signal"`

---

### Task 12: Startup scripts and README

**Files:**
- Create: `scripts/start_sentinel.ps1`, which follows `start_jarvis_voice.ps1`:
  - "already running" check on `*main.py --sentinel*`
  - logs to `data\logs\sentinel-stdout.log` / `sentinel-stderr.log`
  - runs `.venv\Scripts\pythonw.exe main.py --sentinel`
- Create: `scripts/stop_sentinel.ps1`, which follows `stop_jarvis_voice.ps1`
- Modify: `scripts/start_jarvis_background.ps1` and `scripts/stop_jarvis_background.ps1` (also start and stop the Sentinel); `core/control_center.py` `_process_status` (list the Sentinel process if it lists the others by command line); `README.md` (a "Sentinel" section: install `requirements-sentinel.txt`, run, voice phrases, settings tab, full-screen behaviour, running the tests with `pip install -r requirements-dev.txt` then `python -m pytest`)

- [ ] **Step 1: Write the scripts and README section.**
- [ ] **Step 2: Manual check.**
  - `.\scripts\start_jarvis_background.ps1` brings up the Control Center, voice and the Sentinel.
  - Running it again doesn't start a second Sentinel.
  - The Control Center Status tab shows the Sentinel process.
  - `.\scripts\stop_jarvis_background.ps1` stops all three.
- [ ] **Step 3: Run the full test suite.** `.venv\Scripts\python.exe -m pytest -v`. Expected: all pass.
- [ ] **Step 4: Commit:** `git add scripts/ core/control_center.py README.md && git commit -m "feat(sentinel): startup scripts and docs"`
