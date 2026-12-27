"""Open Voice Studio without a window and keep it on while Jarvis is running.

Voice Studio can only be Jarvis's voice while it's open. Started this way it has no window,
and it quits by itself after 10 minutes without use, so Jarvis checks in every few minutes.
When Jarvis stops, the checks stop and Voice Studio closes itself soon after.
"""

from __future__ import annotations

import ctypes
import threading
import uuid
from ctypes import wintypes
from typing import Callable
from urllib.parse import urlparse

import httpx

from core.speech import TTSSettings

STORE_APP = "Yupcha.VoiceStudio_7typsprfwscpe!App"
BACKGROUND_FLAG = "--voicestudio-background"
CHECK_SECONDS = 240
NAMES = {"voicestudio", "voice_studio", "voice studio"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def open_app() -> None:
    """Start the Microsoft Store version with no window. Raises OSError if it can't.

    Windows doesn't let other programs reliably run a Store app's .exe, so this asks Windows to
    activate it (IApplicationActivationManager). If it's already open, nothing changes.
    """
    ole32 = ctypes.windll.ole32
    initialized = ole32.CoInitializeEx(None, 0) >= 0
    manager = ctypes.c_void_p()
    try:
        _check(
            ole32.CoCreateInstance(
                _guid("45BA127D-10A8-46EA-8AB7-56EA9078943C"),  # ApplicationActivationManager
                None,
                1 | 4,  # in-process or local server
                _guid("2E941141-7F97-4756-BA1D-9DECDE894A3D"),  # IApplicationActivationManager
                ctypes.byref(manager),
            )
        )
        pid = wintypes.DWORD()
        activate = _method(manager, 3, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p)
        no_error_window = 2
        _check(activate(manager, STORE_APP, BACKGROUND_FLAG, no_error_window, ctypes.byref(pid)))
    finally:
        if manager:
            _method(manager, 2)(manager)  # Release
        if initialized:
            ole32.CoUninitialize()


def _guid(text: str):
    return (ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


def _method(pointer: ctypes.c_void_p, index: int, *argument_types):
    table = ctypes.cast(ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argument_types)(table[index])


def _check(result: int) -> None:
    if result < 0:
        raise ctypes.WinError(result)


class Keeper:
    """Opens Voice Studio once if Jarvis needs it, then keeps it from closing for lack of use.

    It opens it only once, so quitting Voice Studio yourself sticks until Jarvis restarts.
    """

    def __init__(self, load_settings: Callable[[], TTSSettings], say: Callable[[str], None] = print) -> None:
        self._load_settings = load_settings
        self._say = say
        self._done_opening = False

    def check(self) -> None:
        try:
            settings = self._load_settings()
        except Exception:
            return  # a typo in device.yaml; the next check reads it again
        if not settings.enabled or not NAMES & {settings.provider.lower(), settings.fallback_provider.lower()}:
            return

        try:
            # Listing the voices counts as use (a health check doesn't), and it doesn't load the
            # voice model, so graphics memory is still freed when he's quiet.
            httpx.get(f"{settings.voicestudio_url.rstrip('/')}/v1/voices", timeout=httpx.Timeout(5.0, connect=1.0))
            self._done_opening = True
            return
        except httpx.HTTPError:
            pass

        if self._done_opening or urlparse(settings.voicestudio_url).hostname not in LOCAL_HOSTS:
            return
        self._done_opening = True
        try:
            open_app()
        except Exception as exc:
            self._say(f"Could not open Voice Studio, so its voice isn't available: {exc}")


def keep_voice_studio_ready(say: Callable[[str], None] = print) -> None:
    """Run the checks in the background for as long as Jarvis is running."""
    keeper = Keeper(TTSSettings.from_config, say=say)

    def run() -> None:
        pause = threading.Event()
        while True:
            keeper.check()
            pause.wait(CHECK_SECONDS)

    threading.Thread(target=run, name="voice-studio", daemon=True).start()
