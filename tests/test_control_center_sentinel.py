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
