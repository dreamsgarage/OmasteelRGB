"""Keep every test off the machine it runs on.

The bridge answers differently depending on which SteelSeries keyboard is
connected, and the developer's machine has one plugged in. By default a test
sees no keyboard at all and a private state folder; tests that need a
keyboard fake one on top of this.
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bridge import detect, snapshot  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_hardware_or_state(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(snapshot, "STATE_DIR", str(state))
    monkeypatch.setattr(snapshot, "SNAPSHOT_PATH", str(state / "snapshot.json"))
    monkeypatch.setattr(detect, "_hidraw_nodes", lambda: [])
    monkeypatch.setattr(detect, "RULES_DIRS", (str(tmp_path / "no-rules"),))
    yield
