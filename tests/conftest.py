import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Qt must use the offscreen platform in tests, set before anything imports PySide6.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


import pytest


@pytest.fixture(autouse=True)
def _no_pending_between_tests():
    from core.conversation import clear_pending

    clear_pending()
    yield
    clear_pending()


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """No test reaches OpenAI: the key is hidden and .env isn't re-read. Tests that need a
    client pass a fake one, or set a fake key and patch OpenAI themselves."""
    import core.brain
    import core.chat
    import core.llm_router
    import core.speech

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for module in (core.brain, core.chat, core.llm_router, core.speech):
        if hasattr(module, "load_dotenv"):
            monkeypatch.setattr(module, "load_dotenv", lambda *args, **kwargs: None)


@pytest.fixture(autouse=True)
def _voice_studio_stays_closed(monkeypatch):
    """No test opens the real Voice Studio app."""
    import core.voice

    monkeypatch.setattr(core.voice, "keep_voice_studio_ready", lambda **kwargs: None)
    monkeypatch.setattr(core.voice.local_speech, "start_loading", lambda **kwargs: None)  # nor loads a model


@pytest.fixture(autouse=True)
def _fresh_history():
    import core.assistant

    core.assistant._RECENT_TURNS.clear()
    yield
    core.assistant._RECENT_TURNS.clear()


@pytest.fixture(autouse=True)
def _no_real_voiceprint(monkeypatch, tmp_path):
    """No test reads or changes the real voiceprint, guest mode or voice model."""
    import core.voice_id

    monkeypatch.setattr(core.voice_id, "DIR", tmp_path / "voice_id")
    monkeypatch.setattr(core.voice_id, "MODEL", tmp_path / "models" / "voice.onnx")
    core.voice_id.set_current_clip(None)
    yield
    core.voice_id.set_current_clip(None)
