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


def test_go_to_your_corner_end_to_end(monkeypatch):
    sent = []
    monkeypatch.setattr(sentinel_skill, "load_sentinel_settings", lambda *a: S)
    monkeypatch.setattr(sentinel_skill, "is_running", lambda *a, **k: True)
    monkeypatch.setattr(sentinel_skill, "send_command", lambda name, target="": sent.append((name, target)) or True)
    assert router.route_command("go to your corner", allow_llm=False) == "On my way to my corner, sir."
    assert sentinel_skill.sentinel_go("default") == "On my way to my corner, sir."
    assert sent == [("go", "default"), ("go", "default")]
