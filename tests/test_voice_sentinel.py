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
