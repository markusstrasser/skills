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
    assert h.main(["set", "uv-python-guard", "--days", "15"]) == 2
    assert h.active() == {}
    assert h.main(["set", "uv-python-guard", "--days", "14"]) == 0
    assert "uv-python-guard" in h.active()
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
    assert subprocess.run(cli + ["check", "uv-python-guard"], env=env).returncode == 1
    assert subprocess.run(cli + ["set", "uv-python-guard", "--days", "1"], env=env, capture_output=True).returncode == 0
    assert subprocess.run(cli + ["check", "uv-python-guard"], env=env).returncode == 0


def test_set_refuses_unknown_name(state, capsys):
    state.write_text("{}")
    before = state.read_text()
    assert h.main(["set", "no-such-hook"]) == 2
    assert state.read_text() == before
    err = capsys.readouterr().err
    assert "uv-worktree-venv-guard" in err


def test_set_accepts_dispatcher_gate(state):
    assert h.main(["set", "uv-worktree-venv-guard"]) == 0
    assert h.is_log_only("uv-worktree-venv-guard")


def test_set_accepts_declared_standalone_name(state, tmp_path, monkeypatch):
    d = tmp_path / "hooks"
    d.mkdir()
    (d / "my_hook.py").write_text('LOG_ONLY_NAME = "my-standalone-hook"\n')
    (d / "indented.py").write_text('def f():\n    LOG_ONLY_NAME = "not-module-level"\n')
    monkeypatch.setenv("HOOK_LOG_ONLY_DIRS", os.pathsep.join([str(d), str(tmp_path / "missing")]))
    assert "my-standalone-hook" in h.known_names()
    assert "not-module-level" not in h.known_names()
    assert h.main(["set", "my-standalone-hook"]) == 0


def test_suppress_logs_when_active(state, tmp_path, monkeypatch):
    log = tmp_path / "triggers.jsonl"
    monkeypatch.setenv("HOOK_TRIGGER_LOG", str(log))
    assert h.suppress("uv-python-guard", "detail") is False
    assert not log.exists() or "log-only" not in log.read_text()
    assert h.main(["set", "uv-python-guard"]) == 0
    assert h.suppress("uv-python-guard", "x" * 500) is True
    rows = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    assert any(r.get("hook") == "uv-python-guard" and r.get("action") == "log-only" for r in rows)


def test_suppress_fails_open(monkeypatch):
    monkeypatch.setattr(h, "is_log_only", lambda n: 1 / 0)
    assert h.suppress("uv-python-guard") is False
