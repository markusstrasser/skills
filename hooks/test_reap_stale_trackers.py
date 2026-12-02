#!/usr/bin/env python3
"""Tests for reap_stale_trackers — the /tmp tracker-leak reaper.

The safety contract is the point of these tests: a tracker grants a session ownership of
files it edited, so reaping a LIVE session's tracker would make its own files look
"foreign" to the commit guard and block it. Every "preserved" test below is a guard
against that.

The final test is a POSITIVE CONTROL on the wiring: it invokes the real
pretool-universal-dispatch.py hook and asserts a stale tracker actually disappears. Without
it, an ImportError inside the hook's `except Exception: pass` would leave the reaper
permanently dead and silent — the exact failure class this whole change exists to fix.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from reap_stale_trackers import (
    MIN_AGE_S,
    SESSION_MAX_AGE_S,
    SNAPSHOT_MAX_AGE_S,
    maybe_reap,
    reap,
)

HOOK = Path(__file__).resolve().parent / "pretool-universal-dispatch.py"
OLD = MIN_AGE_S + 600  # comfortably past the age floor


def _write(directory: Path, name: str, *, age_s: float = 0.0) -> Path:
    path = directory / name
    path.write_text("scripts/whatever.py\n", encoding="utf-8")
    if age_s:
        stamp = time.time() - age_s
        os.utime(path, (stamp, stamp))
    return path


def _dead_pid() -> int:
    """A PID that is definitely not running (spawn a trivial child, reap it)."""
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


def test_reaps_dead_pid_tracker_past_age_floor(tmp_path: Path) -> None:
    stale = _write(tmp_path, f"claude-write-intent-abc-{_dead_pid()}.txt", age_s=OLD)
    assert reap(str(tmp_path)) == 1
    assert not stale.exists()


def test_preserves_live_pid_tracker(tmp_path: Path) -> None:
    """Safety rule 1 — a live session must never lose its ownership claims."""
    live = _write(tmp_path, f"claude-write-intent-abc-{os.getpid()}.txt", age_s=OLD)
    assert reap(str(tmp_path)) == 0
    assert live.exists()


def test_preserves_recent_tracker_even_if_pid_is_dead(tmp_path: Path) -> None:
    """Safety rule 2 — the consuming guard trusts a 30-min window; we floor at 60 min."""
    recent = _write(tmp_path, f"claude-write-intent-abc-{_dead_pid()}.txt", age_s=60)
    assert reap(str(tmp_path)) == 0
    assert recent.exists()


def test_preserves_tracker_with_no_provable_owner(tmp_path: Path) -> None:
    """Safety rule 3 — no PID suffix means no provable owner; keep it."""
    orphan = _write(tmp_path, "claude-session-touched-no-ppid.txt", age_s=OLD)
    assert reap(str(tmp_path)) == 0
    assert orphan.exists()


def test_ignores_non_claude_files(tmp_path: Path) -> None:
    bystander = _write(tmp_path, f"unrelated-{_dead_pid()}.txt", age_s=OLD)
    assert reap(str(tmp_path)) == 0
    assert bystander.exists()


# A UUID whose last group is all digits. The old PID_SUFFIX read it as a PID and os.kill
# raised OverflowError, which aborted every scan on this machine from 2026-11-25.
DIGIT_UUID = "dfaeff2a-d237-4c1d-a428-077044418775"
SESSION = "0308d907-c2a7-46c6-931b-174e453e7cd7"


def test_digit_uuid_tail_neither_crashes_nor_ends_the_scan(tmp_path: Path) -> None:
    """POSITIVE CONTROL for the 2026-11-25 crash: the old matcher raised OverflowError here."""
    uuid_file = _write(tmp_path, f"claude-postcompact-{DIGIT_UUID}", age_s=OLD)
    stale = _write(tmp_path, f"claude-toolcount-{_dead_pid()}", age_s=OLD)
    assert reap(str(tmp_path), transcript_roots=()) == 1
    assert uuid_file.exists(), "a UUID tail is not an owner PID; keep it"
    assert not stale.exists()


def test_reaps_old_tool_call_snapshots(tmp_path: Path) -> None:
    """POSITIVE CONTROL: the PID-only matcher reaped none of these (no PID in the name)."""
    old = SNAPSHOT_MAX_AGE_S + 60
    names = [
        f"claude-bash-snapshot-{SESSION}-toolu_01QeMzvmwS62hfKs3c7GLnrd.txt",
        f"claude-bash-snapshot-{SESSION}-call_10202686618631372661.txt",
        f"claude-bash-snapshot-{SESSION}-repl_a046770b-1436-4bd8-94ee-077044418775.txt",
        f"claude-bash-snapshot-{SESSION}-exec-df9cb410-99c1-49bf-9dc6-186319023815.txt",
    ]
    paths = [_write(tmp_path, n, age_s=old) for n in names]
    counts: dict[str, int] = {}
    assert reap(str(tmp_path), counts=counts, transcript_roots=()) == 4
    assert counts == {"tool-call-snapshot": 4}
    assert not any(p.exists() for p in paths)


def test_keeps_tool_call_snapshot_younger_than_two_hours(tmp_path: Path) -> None:
    """A call can run up to 2 h; its PostToolUse still needs the snapshot."""
    young = _write(tmp_path, f"claude-bash-snapshot-{SESSION}-toolu_01X.txt", age_s=SNAPSHOT_MAX_AGE_S - 600)
    assert reap(str(tmp_path), transcript_roots=()) == 0
    assert young.exists()


def _transcript(root: Path, rel: str, *, age_s: float) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    stamp = time.time() - age_s
    os.utime(path, (stamp, stamp))


def test_reaps_session_start_files_of_ended_sessions(tmp_path: Path) -> None:
    """POSITIVE CONTROL: the claude- prefix filter skipped every session-* file."""
    state, claude, codex = tmp_path / "tmp", tmp_path / "projects", tmp_path / "sessions"
    state.mkdir()
    old = SESSION_MAX_AGE_S + 600
    # The transcript exists but went quiet more than 24 h ago: the session has ended.
    _transcript(claude, f"-Users-x-proj/{SESSION}.jsonl", age_s=old)
    _transcript(claude, f"-Users-x-proj/{DIGIT_UUID}.jsonl", age_s=60)  # the running session
    names = [
        f"session-baseline-{SESSION}.txt",
        f"session-baseline-claudemd-{SESSION}.txt",
        f"session-baseline-plans-{SESSION}.txt",
        f"session-base-sha-{SESSION}.txt",
        f"session-harness-{SESSION}.txt",
        f"session-harness-files-{SESSION}.txt",
    ]
    paths = [_write(state, n, age_s=old) for n in names]
    counts: dict[str, int] = {}
    assert reap(str(state), counts=counts, transcript_roots=(str(claude), str(codex))) == 6
    assert counts == {"session-start": 6}
    assert not any(p.exists() for p in paths)


def test_keeps_session_start_files_of_live_sessions(tmp_path: Path) -> None:
    """A multi-day session's baseline is old by mtime; a fresh transcript keeps it."""
    state, claude, codex = tmp_path / "tmp", tmp_path / "projects", tmp_path / "sessions"
    state.mkdir()
    old = SESSION_MAX_AGE_S + 600
    _transcript(claude, f"-Users-x-proj/{SESSION}.jsonl", age_s=60)
    _transcript(codex, f"2026/11/20/rollout-2026-11-20T01-02-03-{DIGIT_UUID}.jsonl", age_s=60)
    live = [_write(state, f"session-baseline-{sid}.txt", age_s=old) for sid in (SESSION, DIGIT_UUID)]
    young = _write(state, "session-baseline-11111111-2222-3333-4444-555555555555.txt", age_s=3 * 3600)
    touched = _write(state, "session-touched-11111111-2222-3333-4444-555555555555.txt", age_s=old)
    assert reap(str(state), transcript_roots=(str(claude), str(codex))) == 0
    assert all(p.exists() for p in [*live, young, touched])


def test_keeps_session_start_files_when_liveness_is_undecidable(tmp_path: Path, monkeypatch) -> None:
    """Safety rule 3: a failed transcript scan reaps nothing."""
    import reap_stale_trackers

    monkeypatch.setattr(reap_stale_trackers, "_live_sessions", lambda *a, **k: None)
    kept = _write(tmp_path, f"session-baseline-{SESSION}.txt", age_s=SESSION_MAX_AGE_S + 600)
    assert reap(str(tmp_path)) == 0
    assert kept.exists()


def test_keeps_session_start_files_when_no_transcript_is_live(tmp_path: Path) -> None:
    """An empty or unreadable transcript tree proves nothing: the running session has one."""
    state, claude = tmp_path / "tmp", tmp_path / "projects"
    state.mkdir()
    old = SESSION_MAX_AGE_S + 600
    _transcript(claude, f"-Users-x-proj/{SESSION}.jsonl", age_s=old)
    kept = _write(state, f"session-baseline-{SESSION}.txt", age_s=old)
    assert reap(str(state), transcript_roots=(str(claude), str(tmp_path / "absent"))) == 0
    assert kept.exists()


def test_throttle_skips_second_scan(tmp_path: Path) -> None:
    _write(tmp_path, f"claude-write-intent-abc-{_dead_pid()}.txt", age_s=OLD)
    assert maybe_reap(str(tmp_path)) == 1
    # Second call inside the throttle window must be a no-op (the hot-path guarantee).
    _write(tmp_path, f"claude-write-intent-def-{_dead_pid()}.txt", age_s=OLD)
    assert maybe_reap(str(tmp_path)) == 0


def test_hook_wiring_positive_control(tmp_path: Path) -> None:
    """POSITIVE CONTROL: the real hook must actually reap. Catches a silent ImportError.

    The hook swallows exceptions to fail open, so a broken import would make the reaper a
    permanent no-op with zero signal. This proves it fires for real.
    """
    stale = _write(tmp_path, f"claude-bash-snapshot-xyz-{_dead_pid()}.txt", age_s=OLD)
    env = {**os.environ, "CLAUDE_HOOK_STATE_DIR": str(tmp_path)}
    envelope = json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo hi"}})
    subprocess.run(
        [sys.executable, str(HOOK)],
        input=envelope,
        text=True,
        capture_output=True,
        env=env,
        timeout=30,
        check=False,  # the hook may exit 0 or 2; we only care that it reaped
    )
    assert not stale.exists(), "hook did not reap — the reaper is silently dead"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
