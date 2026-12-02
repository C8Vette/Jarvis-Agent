"""Fire-and-forget UDP link between Jarvis and the Sentinel, on 127.0.0.1 only.

Stdlib only. Nothing here may raise into a caller or block the voice loop.
"""
from __future__ import annotations

import json
import secrets
import socket
import threading
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
TOKEN_PATH = ROOT / "data" / "sentinel" / "link.token"
HOST = "127.0.0.1"
MAX_BYTES = 8192


class SentinelAlreadyRunning(RuntimeError):
    pass


def make_event(kind: str, **fields) -> dict:
    return {"kind": kind, **fields}


def encode_event(event: dict, token: str) -> bytes:
    return json.dumps({**event, "token": token}).encode("utf-8")


def decode_event(data: bytes, token: str) -> dict | None:
    if len(data) > MAX_BYTES:
        return None
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or not token:
        return None
    if not secrets.compare_digest(str(payload.pop("token", "")), token):
        return None
    return payload


def _read_token() -> str | None:
    try:
        token = TOKEN_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token or None


def _port(port: int | None) -> int:
    if port is not None:
        return port
    try:
        from sentinel.settings import load_sentinel_settings

        return load_sentinel_settings().link_port
    except Exception:
        return 8766


def notify(event: dict, port: int | None = None) -> bool:
    try:
        token = _read_token()
        if token is None:
            return False
        data = encode_event(event, token)
        if len(data) > MAX_BYTES:
            return False
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(data, (HOST, _port(port)))
        return True
    except Exception:
        return False


def send_voice_state(state: str, text: str = "", port: int | None = None) -> bool:
    return notify(make_event("voice", state=state, text=text[:2000]), port)


def send_attention(message: str, important: bool = True, port: int | None = None) -> bool:
    return notify(make_event("attention", message=message[:2000], important=bool(important)), port)


def send_command(name: str, target: str = "", port: int | None = None) -> bool:
    return notify(make_event("command", name=name, target=target), port)


def is_running(timeout: float = 0.3, port: int | None = None) -> bool:
    try:
        token = _read_token()
        if token is None:
            return False
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(encode_event(make_event("ping"), token), (HOST, _port(port)))
            data, _ = sock.recvfrom(MAX_BYTES + 1)
        reply = decode_event(data, token)
        return bool(reply and reply.get("kind") == "pong")
    except Exception:  # timeout, ConnectionResetError (ICMP port unreachable on Windows), ...
        return False


class LinkServer:
    def __init__(self, port: int, on_event: Callable[[dict], None]) -> None:
        self.port = port
        self.on_event = on_event
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._token = ""

    def start(self) -> "LinkServer":
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, self.port))
        except OSError as exc:
            sock.close()
            raise SentinelAlreadyRunning(f"Port {self.port} is already in use.") from exc
        sock.settimeout(0.5)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._token = secrets.token_urlsafe(24)
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(self._token, encoding="utf-8")
        self._stopping.clear()
        self._thread = threading.Thread(target=self._serve, name="sentinel-link", daemon=True)
        self._thread.start()
        return self

    def _serve(self) -> None:
        while not self._stopping.is_set():
            try:
                data, addr = self._sock.recvfrom(MAX_BYTES + 1)
            except socket.timeout:
                continue
            except OSError:
                if self._stopping.is_set():
                    return
                continue
            event = decode_event(data, self._token)
            if event is None:
                continue
            if event.get("kind") == "ping":
                try:
                    self._sock.sendto(encode_event(make_event("pong"), self._token), addr)
                except OSError:
                    pass
                continue
            try:
                self.on_event(event)
            except Exception:
                pass

    def stop(self) -> None:
        self._stopping.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        try:
            if TOKEN_PATH.read_text(encoding="utf-8").strip() == self._token:
                TOKEN_PATH.unlink()
        except OSError:
            pass
