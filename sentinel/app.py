"""The Sentinel desktop process: window, timers, mouse, menus and tray. Start with `python main.py --sentinel`."""
from __future__ import annotations

import math
import sys
import time
import webbrowser
from dataclasses import replace

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QSystemTrayIcon, QWidget

from core.config import ROOT, load_device_config, save_device_config
from sentinel.behavior import Frame, SentinelBehavior
from sentinel.geometry import Point, nearest_monitor, place_bubble_x
from sentinel.link import LinkServer, SentinelAlreadyRunning
from sentinel.looks import make_painter
from sentinel.render import LOOKS, SentinelPainter, blend, canvas_side, fake_voice_level, render_to_image
from sentinel.screen import (
    cursor_pos,
    detect_fullscreen,
    foreground_window_rect,
    keep_topmost,
    list_monitors,
    set_click_through,
)
from sentinel.settings import load_sentinel_settings, merge_sentinel_config, settings_to_dict

CONTROL_CENTER_URL = "http://127.0.0.1:8765"
DEVICE_CONFIG = ROOT / "config" / "device.yaml"
DRAG_THRESHOLD = 5
GAZE_REACH = 300.0


class EventBridge(QObject):
    received = Signal(dict)


class SentinelWindow(QWidget):
    def __init__(self, settings, on_quit) -> None:
        super().__init__(None)
        self._on_quit = on_quit
        self.behavior = SentinelBehavior(settings, list_monitors())
        self.painter = make_painter(settings.look)
        self._look = replace(LOOKS["idle"])
        self._frame: Frame | None = None
        self._last_tick = time.monotonic()
        self._dt = 0.0
        self._press = None  # (global QPoint, window QPoint)
        self._dragging = False
        self._menu_open = False
        self._click_through: bool | None = None
        self._hovering = False
        self._last_window_rect = None
        self._config_mtime = self._mtime()
        self.tray: SentinelTray | None = None

        self.setWindowTitle("Jarvis Sentinel")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self._apply_size()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._poll_screen)
        self._poll.start(500)
        self._config_timer = QTimer(self)
        self._config_timer.timeout.connect(self._reload_settings)
        self._config_timer.start(2000)

        app = QGuiApplication.instance()
        app.screenAdded.connect(self._screens_changed)
        app.screenRemoved.connect(self._screens_changed)
        for screen in app.screens():
            screen.availableGeometryChanged.connect(self._screens_changed)

    # ----- layout --------------------------------------------------------
    @property
    def size_px(self) -> int:
        return self.behavior.settings.size

    def _apply_size(self) -> None:
        side = canvas_side(self.size_px)
        self._side = side
        # Wide enough that a bubble can slide sideways to stay on screen near a monitor edge.
        self._win_w = max(side, 360) * 2
        self._win_h = side + 80
        self.setFixedSize(self._win_w, self._win_h)

    def _orb_offset(self) -> QPointF:
        return QPointF(self._win_w / 2, self._side * 0.42)

    def _orb_global(self) -> Point:
        o = self._orb_offset()
        return Point(self.x() + o.x(), self.y() + o.y())

    def _move_to(self, center: Point) -> None:
        o = self._orb_offset()
        self.move(round(center.x - o.x()), round(center.y - o.y()))

    def _hwnd(self) -> int:
        return int(self.winId())

    # ----- timers --------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()
        self._dt = min(0.1, now - self._last_tick)
        self._last_tick = now
        cursor = cursor_pos()
        frame = self.behavior.tick(now, self._dt, cursor)
        self._frame = frame
        self._look = blend(self._look, LOOKS[frame.look], self._dt)

        if frame.visible and not self.isVisible():
            self.show()
            self._click_through = None
        elif not frame.visible and self.isVisible():
            self.hide()
        if frame.visible:
            if not self._dragging:
                self._move_to(frame.center)
            self._update_hit_test(cursor)
            self.update()

        interval = max(16, int(1000 / max(frame.fps, 1)))
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        if self.tray is not None:
            self.tray.refresh(frame.badge_count)

    def _update_hit_test(self, cursor: Point) -> None:
        near_orb = cursor.distance(self._orb_global()) <= self.size_px / 2 * 1.15
        if near_orb and not self._hovering:
            self.behavior.hover()  # hovering shows a waiting message, even while quiet
        self._hovering = near_orb
        if self.behavior.settings.hologram:
            wanted = True
        else:
            wanted = not (near_orb or self._dragging or self._menu_open or self._press is not None)
        if wanted != self._click_through:
            set_click_through(self._hwnd(), wanted)
            self._click_through = wanted

    def _poll_screen(self) -> None:
        now = time.monotonic()
        own = {self._hwnd()}
        self.behavior.set_fullscreen(detect_fullscreen(self.behavior.monitors, own), now)
        rect = foreground_window_rect(self.behavior.monitors, own)
        if rect is not None and rect != self._last_window_rect:
            self.behavior.note_window(rect, now)
        self._last_window_rect = rect
        if self.isVisible():
            keep_topmost(self._hwnd())

    def _mtime(self) -> float:
        try:
            return DEVICE_CONFIG.stat().st_mtime
        except OSError:
            return 0.0

    def _reload_settings(self) -> None:
        mtime = self._mtime()
        if mtime == self._config_mtime:
            return
        self._config_mtime = mtime
        settings = load_sentinel_settings()
        if not settings.enabled:
            self._on_quit()
            return
        old_size, old_look = self.size_px, self.behavior.settings.look
        self.behavior.update_settings(settings)
        if settings.look != old_look:
            self.wear(settings.look)
        if settings.size != old_size:
            self._apply_size()
        self._click_through = None

    def wear(self, look: str) -> None:
        self.painter = make_painter(look)
        if self.tray is not None:
            self.tray.wear(self.painter)

    def _screens_changed(self, *_args) -> None:
        for screen in QGuiApplication.instance().screens():
            try:
                screen.availableGeometryChanged.disconnect(self._screens_changed)
            except (RuntimeError, TypeError):
                pass
            screen.availableGeometryChanged.connect(self._screens_changed)
        self.behavior.update_monitors(list_monitors())

    # ----- events from Jarvis -------------------------------------------
    def on_event(self, event: dict) -> None:
        self.behavior.handle_event(event, time.monotonic())

    # ----- painting ------------------------------------------------------
    def paintEvent(self, _event) -> None:
        frame = self._frame
        if frame is None:
            return
        qp = QPainter(self)
        try:
            qp.setRenderHint(QPainter.Antialiasing, True)
            center = frame.center
            gx = (frame.gaze.x - center.x) / GAZE_REACH
            gy = (frame.gaze.y - center.y) / GAZE_REACH
            length = math.hypot(gx, gy)
            if length > 1:
                gx, gy = gx / length, gy / length
            t = time.monotonic()
            voice = fake_voice_level(t) if frame.look == "speaking" else 0.0
            qp.save()
            qp.translate((self._win_w - self._side) / 2, 0)
            self.painter.paint(qp, self.size_px, self._look, (gx, gy), t, self._dt, voice, frame.warp,
                               mood=frame.look)
            qp.restore()
            if frame.bubble is not None and frame.warp is None:
                self._paint_bubble(qp, frame)
        finally:
            qp.end()

    def _paint_bubble(self, qp: QPainter, frame: Frame) -> None:
        bubble = frame.bubble
        text = bubble.text + (f"  (+{bubble.more_waiting})" if bubble.more_waiting else "")
        qp.setCompositionMode(QPainter.CompositionMode_SourceOver)
        font = QFont()
        font.setPixelSize(13)
        qp.setFont(font)
        metrics = QFontMetrics(font)
        max_w = 340
        bounds = metrics.boundingRect(0, 0, max_w - 20, 400, Qt.TextWordWrap | Qt.AlignHCenter, text)
        w, h = bounds.width() + 20, bounds.height() + 12
        top = self._side * 0.42 + self.size_px * 0.62 + 6
        orb = self._orb_global()
        area = nearest_monitor(orb, self.behavior.monitors).work_area
        left = place_bubble_x(w, orb.x, area) - self.x()
        left = max(0.0, min(left, self._win_w - w))
        box = QRectF(left, top, w, min(h, self._win_h - top - 2))
        if bubble.amber:
            bg, border, fg = QColor(40, 24, 6, 205), QColor(255, 176, 59, 140), QColor(255, 231, 194)
        else:
            bg, border, fg = QColor(8, 28, 42, 200), QColor(79, 216, 255, 90), QColor(217, 246, 255)
        qp.setPen(QPen(border, 1))
        qp.setBrush(bg)
        qp.drawRoundedRect(box, 8, 8)
        qp.setPen(fg)
        qp.drawText(box.adjusted(10, 6, -10, -6), Qt.TextWordWrap | Qt.AlignHCenter | Qt.AlignVCenter, text)

    # ----- mouse ---------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press = (event.globalPosition().toPoint(), self.pos())
            self._dragging = False
        elif event.button() == Qt.RightButton:
            self._show_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            return
        start, origin = self._press
        delta = event.globalPosition().toPoint() - start
        if not self._dragging and delta.manhattanLength() > DRAG_THRESHOLD:
            self._dragging = True
        if self._dragging:
            self.move(origin + delta)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._press is None:
            return
        if self._dragging:
            self.behavior.drop_at(self._orb_global())
        else:
            self.behavior.click()
        self._press = None
        self._dragging = False

    # ----- menus ---------------------------------------------------------
    def _show_menu(self, at) -> None:
        menu = QMenu()
        menu.addAction("Wander", self.behavior.wander)
        menu.addAction("Stay here", self.behavior.stay_here)
        go = menu.addMenu("Go to")
        for name in self.behavior.settings.spot_names():
            go.addAction(name.replace("_", " ").title(), lambda n=name: self.behavior.go_to(n))
        menu.addAction("Save this spot…", self.save_spot)
        if self.behavior.attention.amber:
            menu.addAction("Dismiss", self.behavior.dismiss)
        menu.addSeparator()
        menu.addAction("Hide", self.behavior.hide)
        menu.addAction("Settings…", open_settings)
        menu.addAction("Quit Sentinel", self._on_quit)
        self._menu_open = True
        self._update_hit_test(cursor_pos())
        try:
            menu.exec(at)
        finally:
            self._menu_open = False

    def save_spot(self) -> None:
        name, ok = QInputDialog.getText(None, "Save this spot", "Name for this spot:")
        name = (name or "").strip()
        if not ok or not name:
            return
        self.behavior.save_spot(name)
        device = load_device_config()
        spots = settings_to_dict(self.behavior.settings)["saved_spots"]
        device["sentinel"] = merge_sentinel_config(device.get("sentinel", {}), {"saved_spots": spots})
        save_device_config(device)
        self._config_mtime = self._mtime()


def open_settings() -> None:
    webbrowser.open(CONTROL_CENTER_URL)


class SentinelTray(QSystemTrayIcon):
    def __init__(self, window: SentinelWindow, on_quit) -> None:
        super().__init__()
        self.window = window
        self._badge = -1
        self.setToolTip("Jarvis Sentinel")
        menu = QMenu()
        self._toggle = menu.addAction("Hide")
        self._toggle.triggered.connect(self._toggle_visible)
        menu.addAction("Wander", window.behavior.wander)
        menu.addAction("Stay here", window.behavior.stay_here)
        self._waiting = menu.addMenu("Waiting messages")
        menu.addSeparator()
        menu.addAction("Settings…", open_settings)
        menu.addAction("Quit Sentinel", on_quit)
        menu.aboutToShow.connect(self._rebuild)
        self._menu = menu
        self.setContextMenu(menu)
        self.wear(window.painter)

    def wear(self, painter: SentinelPainter) -> None:
        self._base = QPixmap.fromImage(render_to_image(painter, 26, LOOKS["idle"], mood=painter.icon_mood)).scaled(
            32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        badge, self._badge = max(self._badge, 0), -1
        self.refresh(badge)

    def _toggle_visible(self) -> None:
        b = self.window.behavior
        b.show() if b._hidden_by_user else b.hide()

    def _rebuild(self) -> None:
        b = self.window.behavior
        self._toggle.setText("Show" if b._hidden_by_user else "Hide")
        self._waiting.clear()
        messages = b.waiting_messages()
        self._waiting.setEnabled(bool(messages))
        for message in messages:
            label = message if len(message) <= 60 else message[:57] + "…"
            action = QAction(label, self._waiting)
            action.triggered.connect(self._open_newest)
            self._waiting.addAction(action)

    def _open_newest(self) -> None:
        b = self.window.behavior
        b.show()
        b.click()

    def refresh(self, badge: int) -> None:
        if badge == self._badge:
            return
        self._badge = badge
        pix = QPixmap(self._base)
        if badge > 0:
            qp = QPainter(pix)
            qp.setRenderHint(QPainter.Antialiasing, True)
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(220, 40, 40))
            qp.drawEllipse(QRectF(16, 0, 16, 16))
            qp.setPen(QColor(255, 255, 255))
            font = QFont()
            font.setPixelSize(11)
            font.setBold(True)
            qp.setFont(font)
            qp.drawText(QRectF(16, 0, 16, 16), Qt.AlignCenter, str(min(badge, 9)))
            qp.end()
        self.setIcon(QIcon(pix))


def run_sentinel() -> None:
    settings = load_sentinel_settings()
    if not settings.enabled:
        print("The Sentinel is turned off in settings.")
        return
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    bridge = EventBridge()
    server = LinkServer(settings.link_port, bridge.received.emit)
    try:
        server.start()
    except SentinelAlreadyRunning:
        print("Sentinel is already running.")
        return

    def quit_sentinel() -> None:
        server.stop()
        app.quit()

    window = SentinelWindow(settings, quit_sentinel)
    bridge.received.connect(window.on_event)
    tray = SentinelTray(window, quit_sentinel)
    window.tray = tray
    tray.show()
    window.show()
    try:
        app.exec()
    finally:
        server.stop()
        tray.hide()
