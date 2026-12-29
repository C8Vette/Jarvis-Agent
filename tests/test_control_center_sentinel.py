import json, re, threading, urllib.request
from http.server import ThreadingHTTPServer
import pytest
import core.control_center as cc
from sentinel.settings import SENTINEL_LOOKS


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


# ---- the look picker

@pytest.fixture
def page():
    server = ThreadingHTTPServer(("127.0.0.1", 0), cc._handler("tok"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_picking_a_look_changes_nothing_else(page, monkeypatch):
    saved = {"sentinel": {"look": "classic", "size": 150, "saved_spots": [{"name": "desk", "x": 5, "y": 6}]}, "device_name": "PC"}
    before = cc._merge_device_config(saved, {"sentinel": {}})
    monkeypatch.setattr(cc, "load_device_config", lambda: saved)
    writes = []
    monkeypatch.setattr(cc, "save_device_config", writes.append)
    req = urllib.request.Request(f"{page}/api/device", data=json.dumps({"sentinel": {"look": "cloud"}}).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Jarvis-Control-Token": "tok"})
    assert json.load(urllib.request.urlopen(req))["device"]["sentinel"]["look"] == "cloud"
    assert writes == [{**before, "sentinel": {**before["sentinel"], "look": "cloud"}}]


def test_every_look_has_a_card_with_a_moving_preview(page):
    html = urllib.request.urlopen(page).read().decode("utf-8")
    assert re.findall(r'name="sentinelLook" value="(\w+)"', html) == list(SENTINEL_LOOKS)
    for look in SENTINEL_LOOKS:
        assert f"url('looks/{look}.webp')" in html
        answer = urllib.request.urlopen(f"{page}/looks/{look}.webp")
        assert answer.headers["Content-Type"] == "image/webp"
        assert answer.read(4) == b"RIFF"


def test_save_sentinel_leaves_the_look_alone():
    """The page may have been open since before the look was changed somewhere else."""
    script = (cc.UI_ROOT / "app.js").read_text(encoding="utf-8")
    payload = script[script.index("const readSentinel"):script.index("const sendSentinelTest")]
    assert "look" not in payload
