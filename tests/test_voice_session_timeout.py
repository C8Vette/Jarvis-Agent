import core.voice as voice


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now


def test_idle_timer_starts_after_jarvis_finishes_speaking(monkeypatch):
    """A long spoken reply (like the daily brief) must not use up the follow-up window."""
    clock = FakeClock()
    heard = iter(["give me my daily brief", "yes open moodle", ""])
    handled = []

    def handle(session, speaker, command):
        handled.append(command)
        clock.now += 40  # speaking the reply takes longer than the idle timeout
        return speaker

    monkeypatch.setattr(voice.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(voice, "_listen_once", lambda *args: next(heard))
    monkeypatch.setattr(voice, "_handle_command", handle)
    monkeypatch.setattr(voice, "send_voice_state", lambda *args, **kwargs: None)

    voice._run_conversation_session(None, None, 0, object())
    assert handled == ["give me my daily brief", "yes open moodle"]
