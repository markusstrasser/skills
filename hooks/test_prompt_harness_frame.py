"""Harness-frame skip (harness_frame.py) tests.
Run: uv run --no-project --with pytest python3 -m pytest -q hooks/test_prompt_harness_frame.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness_frame  # noqa: E402


def test_task_notification_is_frame():
    assert harness_frame.is_harness_frame("<task-notification>\n<status>done</status>")


def test_peer_relay_is_frame():
    assert harness_frame.is_harness_frame("Another Claude session sent a message: hi")


def test_human_prompt_is_not_frame():
    assert not harness_frame.is_harness_frame("should we revisit duckdb invocation now?")


def test_missing_authorship_fails_open_but_keeps_task_notification(monkeypatch, tmp_path):
    monkeypatch.setattr(harness_frame, "AUTHORSHIP", tmp_path / "missing.py")
    monkeypatch.setattr(harness_frame, "_MOD", None)
    assert not harness_frame.is_harness_frame("Another Claude session sent a message: hi")
    assert harness_frame.is_harness_frame("<task-notification>x")
