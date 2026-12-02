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
