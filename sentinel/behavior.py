"""The Sentinel's behaviour: one screen-free state machine that produces a Frame per tick."""
from __future__ import annotations

import datetime
import random
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from sentinel.attention import AttentionQueue, Bubble
from sentinel.geometry import (
    Monitor,
    Point,
    Rect,
    clamp_center,
    corner_position,
    monitor_by_index,
    nearest_monitor,
    primary_monitor,
    resolve_spot,
)
from sentinel.motion import Gaze, Wanderer
from sentinel.settings import SentinelSettings, Spot

WARP_SECONDS = 0.6
FULLSCREEN_DEBOUNCE = 1.0
VOICE_TEXT_SECONDS = 6.0
SPEAKING_LINGER_SECONDS = 2.0


class Mode(str, Enum):
    WANDER = "wander"
    STAY = "stay"


class VoiceState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


@dataclass(frozen=True)
class FullscreenInfo:
    monitors: tuple[int, ...] = ()
    exclusive: bool = False


@dataclass(frozen=True)
class Frame:
    visible: bool
    center: Point
    gaze: Point
    look: str
    fps: int
    warp: float | None
    bubble: Bubble | None
    quiet: bool
    badge_count: int


class SentinelBehavior:
    def __init__(
        self,
        settings: SentinelSettings,
        monitors: list[Monitor],
        start: Point | None = None,
        rng: random.Random | None = None,
        clock: Callable[[], datetime.time] | None = None,
    ) -> None:
        self.settings = settings
        self.monitors = list(monitors)
        self.rng = rng or random.Random()
        self.clock = clock or (lambda: datetime.datetime.now().time())
        self.wanderer = Wanderer(settings, self.rng)
        self.gaze = Gaze(self.rng)
        self.attention = AttentionQueue()

        self.mode = Mode.STAY if settings.start_mode == "stay" else Mode.WANDER
        self._stay_point: Point | None = None
        if self.mode is Mode.STAY:
            self._stay_point = self._spot_point(settings.default_stay_spot)
            self.center = self._stay_point
        else:
            self.center = start or primary_monitor(self.monitors).work_area.center

        self._hidden_by_user = False
        self._warp: list | None = None  # [from, to, elapsed]

        self.voice = VoiceState.IDLE
        self._voice_bubble: Bubble | None = None
        self._voice_bubble_left: float | None = None

        self._bubble: Bubble | None = None
        self._bubble_left = 0.0
        self._bubble_requested = False  # shown because Ethan clicked or hovered: ignores quiet
        self._bubble_queue: list[Bubble] = []

        self._fs_seen = FullscreenInfo()
        self._fs_seen_since = float("-inf")
        self._fs_committed = FullscreenInfo()
        self._fs_effect: str | None = None  # None | "quiet" | "hidden"
        self._remembered: tuple[Mode, Point | None] | None = None
        self._command_during_fs = False
        self._was_quiet = False

    # ----- helpers -------------------------------------------------------
    def _spot_point(self, name: str) -> Point | None:
        spot = self.settings.spot(name)
        if spot is None:
            return None
        return resolve_spot(spot, self.monitors, self.settings.size)

    def _start_warp(self, to: Point) -> None:
        origin = self._warp[1] if self._warp else self.center
        if to == origin and self._warp is None:
            return
        self._warp = [self.center, to, 0.0]

    def _note_command(self) -> None:
        if self._fs_effect is not None:
            self._command_during_fs = True

    def _quiet_now(self) -> bool:
        return (
            self._fs_effect is not None
            or self._hidden_by_user
            or self.settings.in_quiet_hours(self.clock())
        )

    def _show_bubble(self, bubble: Bubble, requested: bool = False) -> None:
        self._bubble = bubble
        self._bubble_left = bubble.seconds
        self._bubble_requested = requested

    def _visible(self) -> bool:
        return not self._hidden_by_user and self._fs_effect != "hidden"

    # ----- commands ------------------------------------------------------
    def go_to(self, spot_name: str) -> bool:
        point = self._spot_point(spot_name)
        if point is None:
            return False
        self.mode = Mode.STAY
        self._stay_point = point
        self._start_warp(point)
        self._note_command()
        return True

    def stay_here(self) -> None:
        self.mode = Mode.STAY
        self._stay_point = self._warp[1] if self._warp else self.center
        self._note_command()

    def wander(self) -> None:
        self.mode = Mode.WANDER
        self._stay_point = None
        self.wanderer.reset()
        self._note_command()

    def hide(self) -> None:
        self._hidden_by_user = True

    def show(self) -> None:
        self._hidden_by_user = False

    def drop_at(self, p: Point) -> None:
        area = nearest_monitor(p, self.monitors).work_area
        point = clamp_center(p, area, self.settings.size)
        self._warp = None
        self.center = point
        self.mode = Mode.STAY
        self._stay_point = point
        self.wanderer.reset()
        self._note_command()

    def save_spot(self, name: str) -> Spot:
        monitor = nearest_monitor(self.center, self.monitors)
        spot = Spot(name=name.strip().lower(), monitor=monitor.index,
                    x=round(self.center.x), y=round(self.center.y))
        self.settings.saved_spots = [s for s in self.settings.saved_spots if s.name != spot.name] + [spot]
        return spot

    # ----- inputs --------------------------------------------------------
    def set_voice_state(self, state: VoiceState, text: str = "") -> None:
        self.voice = state
        if state is VoiceState.SPEAKING and text:
            self._voice_bubble = Bubble(text, 0.0, False)
            self._voice_bubble_left = None  # stays while speaking
        elif state is VoiceState.IDLE and text:
            self._voice_bubble = Bubble(text, VOICE_TEXT_SECONDS, False)
            self._voice_bubble_left = VOICE_TEXT_SECONDS
        elif state is VoiceState.IDLE and self._voice_bubble is not None and self._voice_bubble_left is None:
            self._voice_bubble_left = SPEAKING_LINGER_SECONDS
        elif state in (VoiceState.LISTENING, VoiceState.THINKING):
            self._voice_bubble = None
            self._voice_bubble_left = None

    def add_attention(self, message: str, important: bool) -> None:
        bubble = self.attention.add(message, important, quiet=self._quiet_now())
        if bubble is not None:
            if important:
                self._show_bubble(bubble)
            else:
                self._bubble_queue.append(bubble)

    def click(self) -> None:
        bubble = self.attention.click()
        if bubble is not None:
            self._show_bubble(bubble, requested=True)

    def hover(self) -> None:
        """Show the newest waiting message without clearing it (quiet or not)."""
        if self._bubble is not None and self._bubble_requested:
            return
        bubble = self.attention.peek()
        if bubble is not None:
            self._show_bubble(bubble, requested=True)

    def dismiss(self) -> None:
        self.attention.dismiss()
        if self._bubble is not None and self._bubble.amber:
            self._bubble = None

    def waiting_messages(self) -> list[str]:
        return self.attention.waiting_messages()

    def set_fullscreen(self, info: FullscreenInfo, now: float) -> None:
        if info != self._fs_seen:
            self._fs_seen = info
            self._fs_seen_since = now

    def note_window(self, rect: Rect, now: float) -> None:
        self.gaze.note_window(rect, now)

    def update_settings(self, settings: SentinelSettings) -> None:
        self.settings = settings
        self.wanderer.settings = settings

    def update_monitors(self, monitors: list[Monitor]) -> None:
        if not monitors:
            return
        self.monitors = list(monitors)

        def on_screen(p: Point) -> Point:
            if any(m.work_area.contains(p) for m in self.monitors):
                return p
            return clamp_center(p, nearest_monitor(p, self.monitors).work_area, self.settings.size)

        self.center = on_screen(self.center)
        if self._stay_point is not None:
            self._stay_point = on_screen(self._stay_point)
        if self._remembered is not None and self._remembered[1] is not None:
            self._remembered = (self._remembered[0], on_screen(self._remembered[1]))
        if self._warp is not None:
            self._warp = None
            if self.mode is Mode.STAY and self._stay_point is not None:
                self.center = self._stay_point
        if self._fs_effect == "quiet":
            self._start_warp(self._fullscreen_point(self._fs_committed))
        self.wanderer.reset()

    def handle_event(self, event: dict, now: float) -> None:
        if not isinstance(event, dict):
            return
        kind = event.get("kind")
        try:
            if kind == "voice":
                self.set_voice_state(VoiceState(str(event.get("state", "idle"))), str(event.get("text", "") or ""))
            elif kind == "attention":
                message = str(event.get("message", "")).strip()
                if message:
                    self.add_attention(message, bool(event.get("important", True)))
            elif kind == "command":
                name, target = event.get("name"), str(event.get("target", "") or "")
                if name == "go":
                    self.go_to(target or "default")
                elif name == "stay":
                    self.stay_here()
                elif name == "wander":
                    self.wander()
                elif name == "hide":
                    self.hide()
                elif name == "show":
                    self.show()
                elif name == "dismiss":
                    self.dismiss()
        except ValueError:
            return

    # ----- full-screen ---------------------------------------------------
    def _fullscreen_point(self, info: FullscreenInfo) -> Point:
        busy = set(info.monitors)
        chosen: Monitor | None = None
        if isinstance(self.settings.fullscreen_monitor, int):
            for m in self.monitors:
                if m.index == self.settings.fullscreen_monitor and m.index not in busy:
                    chosen = m
        if chosen is None:
            for m in sorted(self.monitors, key=lambda m: (not m.primary, m.index)):
                if m.index not in busy:
                    chosen = m
                    break
        if chosen is None:
            chosen = monitor_by_index(info.monitors[0] if info.monitors else None, self.monitors)
        return corner_position(chosen.work_area, self.settings.fullscreen_corner, self.settings.size)

    def _apply_fullscreen(self, info: FullscreenInfo) -> None:
        entering = not self._fs_committed.monitors
        self._fs_committed = info
        if not info.monitors:
            self._exit_fullscreen()
            return
        behavior = self.settings.fullscreen_behavior
        if behavior == "ignore":
            self._fs_effect = None
            return
        if entering:
            self._remembered = (self.mode, self._stay_point)
            self._command_during_fs = False
        self._bubble = None
        if info.exclusive or behavior == "hide":
            self._fs_effect = "hidden"
            self._warp = None
            return
        self._fs_effect = "quiet"
        self._start_warp(self._fullscreen_point(info))

    def _exit_fullscreen(self) -> None:
        if self._fs_effect is None:
            return
        self._fs_effect = None
        if not self._command_during_fs and self._remembered is not None:
            mode, stay_point = self._remembered
            self.mode = mode
            self._stay_point = stay_point
            if mode is Mode.STAY and stay_point is not None:
                self._start_warp(stay_point)
            else:
                self.wanderer.reset()
        self._remembered = None
        self._command_during_fs = False

    # ----- tick ----------------------------------------------------------
    def tick(self, now: float, dt: float, cursor: Point) -> Frame:
        if self._fs_seen != self._fs_committed and now - self._fs_seen_since >= FULLSCREEN_DEBOUNCE:
            self._apply_fullscreen(self._fs_seen)

        quiet = self._quiet_now()
        if self._was_quiet and not quiet:
            self._bubble_queue.extend(self.attention.end_quiet())
        if quiet and self._bubble is not None and not self._bubble.amber and not self._bubble_requested:
            self._bubble = None
        self._was_quiet = quiet

        moving = False
        warp_progress: float | None = None
        if self._warp is not None:
            origin, dest, elapsed = self._warp
            elapsed += dt
            progress = elapsed / WARP_SECONDS
            if progress >= 1.0:
                self.center = dest
                self._warp = None
                self.wanderer.reset()
            else:
                self._warp[2] = elapsed
                self.center = origin if progress < 0.5 else dest
                warp_progress = progress
        elif self.mode is Mode.WANDER and self._fs_effect is None and self._visible():
            new = self.wanderer.step(self.center, dt, now, cursor, self.monitors)
            moving = new.distance(self.center) > 0.01
            self.center = new

        if self._voice_bubble_left is not None:
            self._voice_bubble_left -= dt
            if self._voice_bubble_left <= 0:
                self._voice_bubble = None
                self._voice_bubble_left = None

        if self._bubble is not None:
            self._bubble_left -= dt
            if self._bubble_left <= 0:
                self._bubble = None
                self._bubble_requested = False
        if self._bubble is None and self._bubble_queue and not quiet:
            self._show_bubble(self._bubble_queue.pop(0))

        visible = self._visible()
        if self.voice is not VoiceState.IDLE:
            look = self.voice.value
        elif self.attention.amber:
            look = "alert"
        else:
            look = "idle"

        bubble = self._voice_bubble or (self._bubble if (not quiet or self._bubble_requested) else None)
        if not visible:
            bubble = None

        if not visible:
            fps = 4
        elif warp_progress is not None:
            fps = 60
        elif self._fs_effect == "quiet":
            fps = 10
        elif moving or self.voice is VoiceState.SPEAKING:
            fps = 60
        else:
            fps = 30

        return Frame(
            visible=visible,
            center=self.center,
            gaze=self.gaze.update(now, self.center, cursor, self.settings.eye_follows_cursor),
            look=look,
            fps=fps,
            warp=warp_progress,
            bubble=bubble,
            quiet=self._fs_effect == "quiet",
            badge_count=self.attention.badge_count,
        )
