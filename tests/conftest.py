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
