"""Tests for hook_log_only.py (operator log-only switch)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hook_log_only as h  # noqa: E402


@pytest.fixture
def state(tmp_path, monkeypatch):
    p = tmp_path / "hook-log-only.json"
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(p))
    return p


def _iso(dt):
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def test_set_list_check_clear(state, capsys):
    assert h.main(["set", "uv-python-guard"]) == 0
    act = h.active()
    exp = datetime.fromisoformat(act["uv-python-guard"].replace("Z", "+00:00"))
    assert timedelta(days=6.9) < exp - datetime.now(timezone.utc) <= timedelta(days=7)
    assert h.is_log_only("uv-python-guard") and not h.is_log_only("other")
    assert h.main(["check", "uv-python-guard"]) == 0
    assert h.main(["check", "other"]) == 1
    capsys.readouterr()
    h.main(["list"])
    assert "uv-python-guard" in capsys.readouterr().out
    assert h.main(["clear", "uv-python-guard"]) == 0
    assert h.active() == {}
    assert h.main(["check", "uv-python-guard"]) == 1


def test_expired_entry_ignored(state):
    now = datetime.now(timezone.utc)
    state.write_text(json.dumps({"old": _iso(now - timedelta(seconds=5)), "new": _iso(now + timedelta(days=1))}))
    assert set(h.active()) == {"new"}


def test_max_14_days(state):
    assert h.main(["set", "x", "--days", "15"]) == 2
    assert h.active() == {}
    assert h.main(["set", "x", "--days", "14"]) == 0
    assert "x" in h.active()
    # Hand-edited entry past the cap is ignored.
    state.write_text(json.dumps({"far": _iso(datetime.now(timezone.utc) + timedelta(days=30))}))
    assert h.active() == {}


@pytest.mark.parametrize("content", ["{not json", "[1,2]", '{"x": 5}', '{"x": "garbage"}'])
def test_corrupt_file_reads_empty(state, content):
    state.write_text(content)
    assert h.active() == {}
    assert not h.is_log_only("x")


def test_missing_file_reads_empty(state):
    assert h.active() == {}


def test_cli_check_exit_codes_for_shell(state):
    env = dict(os.environ, HOOK_LOG_ONLY_FILE=str(state))
    cli = [sys.executable, str(HERE / "hook_log_only.py")]
    assert subprocess.run(cli + ["check", "g"], env=env).returncode == 1
    assert subprocess.run(cli + ["set", "g", "--days", "1"], env=env, capture_output=True).returncode == 0
    assert subprocess.run(cli + ["check", "g"], env=env).returncode == 0
