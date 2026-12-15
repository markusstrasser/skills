#!/usr/bin/env python3
"""Tests for userprompt-clock.sh: wall-clock fallback + 1-line model-facing runtime meter."""
import json
import os
import re
import subprocess
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "userprompt-clock.sh"


def run(payload: dict, *, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=8,
        env=env,
    )


def test_emits_clock_context_when_no_cockpit_file(tmp_path: Path):
    p = run(
        {"prompt": "hello", "cwd": "/tmp", "session_id": "missing-sid"},
        env_extra={"CLAUDE_COCKPIT_DIR": str(tmp_path)},
    )
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    hso = out["hookSpecificOutput"]
    assert hso["hookEventName"] == "UserPromptSubmit"
    ctx = hso["additionalContext"]
    assert re.match(r"^\[clock: \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+\]$", ctx), ctx


def test_emits_compact_meter_from_atomic_cockpit_snapshot(tmp_path: Path):
    sid = "sess-meter-1"
    (tmp_path / f"claude-cockpit-{sid}").write_text(
        json.dumps(
            {
                "cost": "12.345",
                "context_pct": "42",
                "context_tokens": "168000",
                "compact_window": "400000",
                "duration_ms": "900000",
            }
        ),
        encoding="utf-8",
    )
    p = run(
        {"prompt": "next step", "cwd": "/tmp", "session_id": sid},
        env_extra={"CLAUDE_COCKPIT_DIR": str(tmp_path)},
    )
    assert p.returncode == 0, p.stderr
    ctx = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    assert re.match(
        r"^\[meter: \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+ \| ctx 42% \(168k/400k\) \| \$12\.35 \| 15m\]$",
        ctx,
    ), ctx
    assert len(ctx) < 100  # strictly <25 tokens


def test_corrupt_cockpit_falls_open_to_clock(tmp_path: Path):
    sid = "sess-corrupt"
    (tmp_path / f"claude-cockpit-{sid}").write_text("{not json", encoding="utf-8")
    p = run(
        {"prompt": "hello", "cwd": "/tmp", "session_id": sid},
        env_extra={"CLAUDE_COCKPIT_DIR": str(tmp_path)},
    )
    assert p.returncode == 0, p.stderr
    ctx = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith("[clock: "), ctx


def test_skips_harness_notification_frames(tmp_path: Path):
    p = run(
        {"prompt": "<task-notification>done</task-notification>", "cwd": "/tmp", "session_id": "s1"},
        env_extra={"CLAUDE_COCKPIT_DIR": str(tmp_path)},
    )
    assert p.returncode == 0
    assert p.stdout == ""


def test_fail_open_on_empty_stdin(tmp_path: Path):
    p = subprocess.run(
        [str(HOOK)],
        input="",
        capture_output=True,
        text=True,
        timeout=8,
        env={**os.environ, "CLAUDE_COCKPIT_DIR": str(tmp_path)},
    )
    assert p.returncode == 0
    assert "[clock: " in p.stdout
