"""Tests for transcript-telemetry-alarm.py (slow tools, flaky outputs, incremental cursor)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "transcript-telemetry-alarm.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("transcript_telemetry_alarm", HOOK)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _append(path: Path, obj: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj) + "\n")


def test_slow_local_harness_bg_task_triggers_once_and_excludes_llmx(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "transcript.jsonl"
    now = 1_800_000_000.0

    # Intentional long llmx run (400s) -> must NOT alarm
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:00Z",
        "content": "Tool is running as a background task with task id: s1/task-1 Task Description: llmx chat -m gpt-6.3-astra 'audit repo'",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:06:40Z",
        "content": '[Message] timestamp=2026-12-03T10:06:40Z sender=s1/task-1 content=Task id "s1/task-1" finished with result:\nCommand exited with code 0.',
    })
    assert mod.handle_payload({"conversationId": "s1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now) == {}

    # Slow local pytest (240s >= 180s) -> MUST alarm
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:10:00Z",
        "content": "Tool is running as a background task with task id: s1/task-2 Task Description: uv run pytest -q tools/",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:14:00Z",
        "content": '[Message] timestamp=2026-12-03T10:14:00Z sender=s1/task-2 content=Task id "s1/task-2" finished with result:\nCommand exited with code 0.',
    })
    out = mod.handle_payload({"conversationId": "s1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now)
    msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "HARNESS SPEED ALARM (pytest, 4.0 min" in msg

    # Re-reading same file with no new lines -> silent (incremental cursor)
    assert mod.handle_payload({"conversationId": "s1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now + 5) == {}


def test_canceled_bg_task_still_counts_as_slow(monkeypatch, tmp_path: Path):
    """agy reports a killed task as `was canceled with result:`. Until 2026-12-23 only `finished` was
    read, so a harness that was killed for being slow never raised the speed alarm."""
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "transcript.jsonl"
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:00Z",
        "content": "Tool is running as a background task with task id: c1/task-1 Task Description: cargo nextest run",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:09:33Z",
        "content": '[Message] timestamp=2026-12-03T10:09:33Z sender=c1/task-1 content=Task id "c1/task-1" was canceled with result:\nTool execution was canceled\nExit code: 0',
    })
    events, state = [], mod.default_adapter_state()
    for line in tr.read_text().splitlines():
        sys.modules["transcript_event_adapter"]._process_agy_obj(json.loads(line), state, 0.0, events)
    (done,) = [e for e in events if isinstance(e, mod.ToolFinished)]
    assert done.duration_s == 573.0
    assert done.exit_code is None  # neither a pass that clears failure strikes nor a failure that adds one
    assert state["bg_starts"] == {}

    out = mod.handle_payload(
        {"conversationId": "c1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=1_800_000_000.0
    )
    assert "HARNESS SPEED ALARM (cargo, 9.6 min" in out["injectSteps"][0]["systemMessage"]["systemMessage"]


def test_slow_repeat_120s_triggers_on_second_run(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "transcript.jsonl"
    now = 1_800_000_000.0

    # First 130s cargo run -> below 180s once-threshold, stays quiet
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:00Z",
        "content": "Tool is running as a background task with task id: s2/task-1 Task Description: cargo test --workspace",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:02:10Z",
        "content": '[Message] timestamp=2026-12-03T10:02:10Z sender=s2/task-1 content=Task id "s2/task-1" finished with result:\nCommand exited with code 0.',
    })
    assert mod.handle_payload({"conversationId": "s2", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now) == {}

    # Second 130s cargo run -> triggers repeat alarm
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:05:00Z",
        "content": "Tool is running as a background task with task id: s2/task-2 Task Description: cargo test --workspace",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:07:10Z",
        "content": '[Message] timestamp=2026-12-03T10:07:10Z sender=s2/task-2 content=Task id "s2/task-2" finished with result:\nCommand exited with code 0.',
    })
    out = mod.handle_payload({"conversationId": "s2", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now + 300)
    msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "HARNESS SPEED ALARM (cargo, 2.2 min, count=2)" in msg


def test_flaky_alarm_fires_on_real_run_and_skips_rg_source_views(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "transcript.jsonl"
    now = 1_800_000_000.0

    # Reading source file mentioning 'did not reproduce' via rg -> must NOT alarm
    _append(tr, {
        "type": "PLANNER_RESPONSE",
        "created_at": "2026-12-03T10:00:00Z",
        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "rg 'did not reproduce' scripts/foo.py"}}],
    })
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:01Z",
        "content": "Command exited with code 0.\nscripts/foo.py:12: did not reproduce",
    })
    assert mod.handle_payload({"conversationId": "s3", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now) == {}

    # Real ratchet run printing 'batch requeued' -> MUST alarm once
    _append(tr, {
        "type": "PLANNER_RESPONSE",
        "created_at": "2026-12-03T10:01:00Z",
        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "uv run python3 tools/ratchet/ratchet.py land"}}],
    })
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:01:05Z",
        "content": "Command exited with code 1.\n[DEGRADED] workspace failure did not reproduce; batch requeued",
    })
    out = mod.handle_payload({"conversationId": "s3", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now + 60)
    msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "HARNESS DEFECT ALARM" in msg
    assert "batch requeued" in msg

    # Self-echo line from an earlier alarm must never re-fire
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:02:00Z",
        "content": 'Command exited with code 0.\nHARNESS DEFECT ALARM: "batch requeued"',
    })
    assert mod.handle_payload({"conversationId": "s3", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now + 120) == {}


def test_claude_dialect_slow_bash_alarm(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "claude.jsonl"
    now = 1_800_000_000.0

    _append(tr, {
        "type": "assistant",
        "timestamp": "2026-12-03T10:00:00Z",
        "message": {"content": [{"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {"command": "uv run pytest -q tests/"}}]},
    })
    _append(tr, {
        "type": "user",
        "timestamp": "2026-12-03T10:04:00Z",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "10 passed"}]},
    })
    out = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "c1", "transcript_path": str(tr), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "HARNESS SPEED ALARM (pytest, 4.0 min" in ctx


def test_mid_session_attach_suppresses_stale_history_alarms(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "large.jsonl"
    now = 1_800_000_000.0
    # Write >16KB of prior history before the hook first attaches, ending in a slow
    # pytest run that would fire HARNESS SPEED ALARM if it were fresh.
    for i in range(30):
        _append(tr, {
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-12-03T09:00:00Z",
            "content": "x" * 700,
            "tool_calls": [{"name": "read_file", "args": {"Path": f"/tmp/f{i}.py"}}],
        })
    _append(tr, {
        "type": "PLANNER_RESPONSE",
        "created_at": "2026-12-03T09:10:00Z",
        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "uv run pytest -q tools/"}}],
    })
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T09:10:00Z",
        "content": "Tool is running as a background task with task id: mid1/task-1 Task Description: uv run pytest -q tools/",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T09:14:00Z",
        "content": '[Message] timestamp=2026-12-03T09:14:00Z sender=mid1/task-1 content=Task id "mid1/task-1" finished with result:\nCommand exited with code 0.',
    })
    assert tr.stat().st_size > 16_384
    # First attach must seed offset silently and NOT alarm on stale pre-attach history...
    assert mod.handle_payload({"conversationId": "mid1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now) == {}
    # ...even though it did see the stale slow run (so the silence is suppression, not a miss).
    assert mod._load_state("mid1")["slow_counts"].get("pytest") == 1

    # A fresh slow run after attach (a different family, so the stale run's cooldown
    # does not apply) MUST alarm.
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:00Z",
        "content": "Tool is running as a background task with task id: mid1/task-2 Task Description: cargo test --workspace",
    })
    _append(tr, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:04:00Z",
        "content": '[Message] timestamp=2026-12-03T10:04:00Z sender=mid1/task-2 content=Task id "mid1/task-2" finished with result:\nCommand exited with code 0.',
    })
    out = mod.handle_payload({"conversationId": "mid1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now + 10)
    assert "HARNESS SPEED ALARM (cargo, 4.0 min" in out["injectSteps"][0]["systemMessage"]["systemMessage"]


def test_read_file_generic_outputs_do_not_fake_bg_start(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "read_only.jsonl"
    now = 1_800_000_000.0

    for i in range(3):
        _append(tr, {
            "type": "PLANNER_RESPONSE",
            "created_at": f"2026-12-03T10:00:0{i}Z",
            "tool_calls": [{"name": "read_file", "args": {"Path": f"/tmp/log_{i}.txt"}}],
        })
        _append(tr, {
            "type": "GENERIC",
            "created_at": f"2026-12-03T10:00:0{i}Z",
            "content": "Created At: x\nCommand exited with code 1.\nTool is running as a background task with task id: \\s*(\\S+)",
        })
    # A log file read back verbatim: a well-formed bg-start line and a FLAKY line under an
    # exit-code header. As a shell result these would register a task and alarm.
    _append(tr, {
        "type": "PLANNER_RESPONSE",
        "created_at": "2026-12-03T10:00:05Z",
        "tool_calls": [
            {"name": "read_file", "args": {"Path": "/tmp/agy_log_a.txt"}},
            {"name": "read_file", "args": {"Path": "/tmp/agy_log_b.txt"}},
        ],
    })
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:05Z",
        "content": "Created At: x\nTool is running as a background task with task id: r1/task-9 Task Description: uv run pytest -q",
    })
    _append(tr, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:00:06Z",
        "content": "Command exited with code 1.\nFLAKY tests/test_x.py::test_y",
    })

    assert mod.handle_payload({"conversationId": "r1", "transcriptPath": str(tr), "cwd": str(tmp_path)}, now=now) == {}
    state = mod._load_state("r1")
    assert state["bg_starts"] == {}
    assert state["flaky_seen"] == []


def test_high_context_never_emits_stop_or_handoff_alarm(monkeypatch, tmp_path: Path):
    """Regression control (2026-12-06 operator catch on agy 5b6c6e56): crossing 300K+
    (pre- or post-compact) must NOT emit a context-budget handoff alarm — runtimes
    auto-compact natively and agents should keep working autonomously."""
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    now = 1_800_000_000.0

    # Antigravity pre-compact (312K) and post-compact #1 (420K) stay completely silent
    tr_agy = tmp_path / "ctx_agy.jsonl"
    _append(tr_agy, {"type": "PLANNER_RESPONSE", "input_tokens": 12_000, "cache_read_tokens": 300_000})
    assert mod.handle_payload({"conversationId": "ctx1", "transcriptPath": str(tr_agy), "cwd": str(tmp_path)}, now=now) == {}
    _append(tr_agy, {"type": "CHECKPOINT", "input_tokens": 5_000, "cache_read_tokens": 40_000})
    _append(tr_agy, {"type": "PLANNER_RESPONSE", "input_tokens": 20_000, "cache_read_tokens": 400_000})
    assert mod.handle_payload({"conversationId": "ctx1", "transcriptPath": str(tr_agy), "cwd": str(tmp_path)}, now=now + 60) == {}

    # Claude pre-compact and post-compact #1 stay completely silent too
    tr_cl = tmp_path / "ctx_claude.jsonl"
    _append(tr_cl, {
        "type": "assistant",
        "isSidechain": False,
        "message": {"content": [], "usage": {"input_tokens": 5_000, "cache_read_input_tokens": 320_000}},
    })
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "ctx-cl", "transcript_path": str(tr_cl), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    ) == {}
    _append(tr_cl, {"type": "system", "subtype": "compact_boundary", "isSidechain": False})
    _append(tr_cl, {"type": "user", "isCompactSummary": True, "isSidechain": False, "message": {"content": "summary"}})
    _append(tr_cl, {
        "type": "assistant",
        "isSidechain": False,
        "message": {"content": [], "usage": {"input_tokens": 5_000, "cache_read_input_tokens": 350_000}},
    })
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "ctx-cl", "transcript_path": str(tr_cl), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 120,
    ) == {}


def test_sidechain_isolation_and_flock_contention(monkeypatch, tmp_path: Path):
    import fcntl

    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    tr = tmp_path / "cl_side.jsonl"
    now = 1_800_000_000.0
    claude = {"hook_event_name": "PostToolUse", "session_id": "side1", "transcript_path": str(tr), "cwd": str(tmp_path)}

    # A slow (4 min) sidechain pytest must NOT alarm or count toward the main session.
    _append(tr, {
        "type": "assistant",
        "isSidechain": True,
        "timestamp": "2026-12-03T10:00:00Z",
        "message": {"content": [{"type": "tool_use", "id": "sc-1", "name": "Bash", "input": {"command": "uv run pytest -q tests/"}}]},
    })
    _append(tr, {
        "type": "user",
        "isSidechain": True,
        "timestamp": "2026-12-03T10:04:00Z",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "sc-1", "content": "10 passed"}]},
    })
    assert mod.handle_payload(claude, dialect="claude", now=now) == {}
    state = mod._load_state("side1")
    assert state["claude_tool_starts"] == {}
    assert state["slow_counts"] == {}

    # Positive control: the same slow run on the main chain alarms, as the first pytest count.
    _append(tr, {
        "type": "assistant",
        "timestamp": "2026-12-03T10:10:00Z",
        "message": {"content": [{"type": "tool_use", "id": "main-1", "name": "Bash", "input": {"command": "uv run pytest -q tests/"}}]},
    })
    _append(tr, {
        "type": "user",
        "timestamp": "2026-12-03T10:14:00Z",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "main-1", "content": "10 passed"}]},
    })
    out = mod.handle_payload(claude, dialect="claude", now=now + 60)
    assert "HARNESS SPEED ALARM (pytest, 4.0 min, count=1)" in out["hookSpecificOutput"]["additionalContext"]

    # D5: when another parallel process holds the session flock, handle_payload returns {} cleanly (no dup alarm)
    lock_path = tmp_path / "state" / "lock1.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    tr_lock = tmp_path / "lock.jsonl"
    _append(tr_lock, {
        "type": "GENERIC",
        "created_at": "2026-12-03T10:10:00Z",
        "content": "Tool is running as a background task with task id: lock1/task-1 Task Description: uv run pytest -q tools/",
    })
    _append(tr_lock, {
        "type": "SYSTEM_MESSAGE",
        "created_at": "2026-12-03T10:14:00Z",
        "content": '[Message] timestamp=2026-12-03T10:14:00Z sender=lock1/task-1 content=Task id "lock1/task-1" finished with result:\nCommand exited with code 0.',
    })
    with lock_path.open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            assert mod.handle_payload(
                {"conversationId": "lock1", "transcriptPath": str(tr_lock), "cwd": str(tmp_path)},
                dialect="agy",
                now=now,
            ) == {}
        finally:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)
    # Once unlocked, the next call processes the delta normally and fires the speed alarm
    out_l = mod.handle_payload(
        {"conversationId": "lock1", "transcriptPath": str(tr_lock), "cwd": str(tmp_path)},
        dialect="agy",
        now=now,
    )
    assert "HARNESS SPEED ALARM (pytest, 4.0 min" in out_l["injectSteps"][0]["systemMessage"]["systemMessage"]


def test_log_only_switch_silences_alarm(monkeypatch, tmp_path: Path):
    import subprocess
    import sys
    from datetime import datetime, timedelta, timezone

    monkeypatch.setenv("HOOK_TRIGGER_LOG", str(tmp_path / "triggers.jsonl"))

    def fire(label: str) -> str:
        # Fresh session state per call so the alarm cooldown cannot mask the switch.
        monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / f"state-{label}"))
        tr = tmp_path / f"transcript-{label}.jsonl"
        payload = json.dumps({"conversationId": "s1", "transcriptPath": str(tr), "cwd": str(tmp_path)})
        run = lambda: subprocess.run([sys.executable, str(HOOK), "--dialect", "agy"], input=payload,
                                     capture_output=True, text=True, timeout=10).stdout.strip()
        _append(tr, {"type": "GENERIC", "created_at": "2026-12-03T09:00:00Z", "content": "hello"})
        run()  # first attach consumes history silently
        _append(tr, {"type": "GENERIC", "created_at": "2026-12-03T10:10:00Z",
                     "content": "Tool is running as a background task with task id: s1/task-1 Task Description: uv run pytest -q tools/"})
        _append(tr, {"type": "SYSTEM_MESSAGE", "created_at": "2026-12-03T10:14:00Z",
                     "content": '[Message] timestamp=2026-12-03T10:14:00Z sender=s1/task-1 content=Task id "s1/task-1" finished with result:\nCommand exited with code 0.'})
        return run()

    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(tmp_path / "none.json"))
    assert "HARNESS SPEED ALARM" in fire("on")
    exp = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    state = tmp_path / "log-only.json"
    state.write_text(json.dumps({"transcript-telemetry-alarm": exp}))
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(state))
    assert fire("off") == "{}"
    assert '"log-only"' in (tmp_path / "triggers.jsonl").read_text()


def test_codex_classic_and_modern_rollouts_trigger_speed_flaky_and_respect_log_only(monkeypatch, tmp_path: Path):
    """Positive + negative controls for Codex rollout parsing via transcript_event_adapter."""
    from datetime import datetime, timedelta, timezone

    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(tmp_path / "none.json"))
    mod = _load_mod()
    now = 1_800_000_000.0

    # 1. Classic Codex response_item (interleaved concurrent exec_command + shell_command + apply_patch + user_message)
    tr_classic = tmp_path / "codex_classic.jsonl"
    _append(tr_classic, {
        "timestamp": "2026-12-22T10:00:00.000Z",
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "exec_command",
            "call_id": "call_slow_1",
            "arguments": json.dumps({"cmd": "uv run pytest -q tests/"}),
        },
    })
    _append(tr_classic, {
        "timestamp": "2026-12-22T10:00:05.000Z",
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "shell_command",
            "call_id": "call_fast_2",
            "arguments": json.dumps({"command": "uv run python3 tools/ratchet/ratchet.py land"}),
        },
    })
    # Interleaved: call_fast_2 finishes FIRST with flaky output (structured JSON)
    _append(tr_classic, {
        "timestamp": "2026-12-22T10:00:10.000Z",
        "type": "response_item",
        "payload": {
            "type": "function_call_output",
            "call_id": "call_fast_2",
            "output": json.dumps({
                "exit_code": 1,
                "wall_time_seconds": 5.0,
                "output": "[DEGRADED] workspace failure did not reproduce; batch requeued\n",
            }),
        },
    })
    # call_slow_1 finishes SECOND after 210s (textual Wall time + Process exited with code)
    _append(tr_classic, {
        "timestamp": "2026-12-22T10:03:30.000Z",
        "type": "response_item",
        "payload": {
            "type": "function_call_output",
            "call_id": "call_slow_1",
            "output": "Chunk ID: c1\nWall time: 210.0 seconds\nProcess exited with code 0\nOutput:\n42 passed\n",
        },
    })
    # Duplicate call_id must be ignored cleanly
    _append(tr_classic, {
        "timestamp": "2026-12-22T10:03:31.000Z",
        "type": "response_item",
        "payload": {
            "type": "function_call_output",
            "call_id": "call_slow_1",
            "output": "Wall time: 210.0 seconds\nProcess exited with code 0\n",
        },
    })
    out = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "codex-c1", "transcript_path": str(tr_classic), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "HARNESS DEFECT ALARM" in ctx and "batch requeued" in ctx
    assert "HARNESS SPEED ALARM (pytest, 3.5 min, count=1)" in ctx

    # 2. Modern Codex event_msg item_completed (CommandExecution with argv + duration dict + flaky output)
    tr_mod = tmp_path / "codex_modern.jsonl"
    _append(tr_mod, {
        "timestamp": "2026-12-22T11:04:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "item_completed",
            "started_at_ms": 1797984000000,
            "completed_at_ms": 1797984240000,
            "item": {
                "type": "CommandExecution",
                "id": "exec-modern-1",
                "command": ["/opt/homebrew/bin/zsh", "-lc", "cargo nextest run -p arena-core"],
                "exit_code": 0,
                "duration": {"secs": 240, "nanos": 0},
                "aggregated_output": "TRY 2 PASS [1.4s] arena-core::test_flaky\n",
            },
        },
    })
    out_m = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "codex-m1", "transcript_path": str(tr_mod), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    )
    ctx_m = out_m["hookSpecificOutput"]["additionalContext"]
    assert "HARNESS SPEED ALARM (cargo, 4.0 min, count=1)" in ctx_m
    assert "HARNESS DEFECT ALARM" in ctx_m and "TRY 2 PASS" in ctx_m

    # 3. Respects hook_log_only.py (`transcript-telemetry-alarm`) on Codex rollouts
    exp = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    lo_file = tmp_path / "log-only.json"
    lo_file.write_text(json.dumps({"transcript-telemetry-alarm": exp}), encoding="utf-8")
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(lo_file))
    monkeypatch.setenv("HOOK_TRIGGER_LOG", str(tmp_path / "triggers.jsonl"))
    tr_lo = tmp_path / "codex_lo.jsonl"
    _append(tr_lo, {
        "timestamp": "2026-12-22T12:04:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "item_completed",
            "item": {
                "type": "CommandExecution",
                "id": "exec-lo-1",
                "command": ["/bin/zsh", "-lc", "uv run pytest -q"],
                "exit_code": 0,
                "duration": {"secs": 200, "nanos": 0},
                "aggregated_output": "",
            },
        },
    })
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "codex-lo", "transcript_path": str(tr_lo), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    ) == {}


def test_zero_parsed_canary_and_partial_line_recovery(monkeypatch, tmp_path: Path):
    """Positive + negative controls for 0-parsed schema-drift canary (24h cooldown) and partial JSONL lines."""
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(tmp_path / "none.json"))
    mod = _load_mod()
    now = 1_800_000_000.0

    # Negative control 1: 25 known metadata-only lines (Codex/Claude) -> NO canary warning
    tr_meta = tmp_path / "meta_only.jsonl"
    for i in range(25):
        _append(tr_meta, {"timestamp": "2026-12-22T10:00:00Z", "type": "event_msg", "payload": {"type": "token_count", "n": i}})
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "meta-ok", "transcript_path": str(tr_meta), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    ) == {}
    assert mod._load_state("meta-ok")["canary_zero_parsed"] == 0

    # Negative control 2: 19 unknown lines (<20 threshold) -> NO canary warning
    tr_short = tmp_path / "short_unknown.jsonl"
    for i in range(19):
        _append(tr_short, {"type": "drifted_v9_event", "seq": i})
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "short19", "transcript_path": str(tr_short), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    ) == {}
    assert mod._load_state("short19")["canary_zero_parsed"] == 0

    # Positive control: >=20 unknown-schema lines with 0 recognized events -> canary fires once, respects 24h cooldown!
    tr_drift = tmp_path / "drifted.jsonl"
    for i in range(22):
        _append(tr_drift, {"type": "drifted_v9_tool_invocation", "seq": i, "blob": "x" * 1000})
    # Even >16KB (mid-session attach size), canary MUST NOT be suppressed!
    assert tr_drift.stat().st_size > 16_384
    out1 = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "drift01", "transcript_path": str(tr_drift), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    )
    ctx1 = out1["hookSpecificOutput"]["additionalContext"]
    assert "TRANSCRIPT PARSER CANARY" in ctx1 and "canary_zero_parsed=1" in ctx1
    assert mod._load_state("drift01")["canary_zero_parsed"] == 1

    # Another 20 drifted lines 1h later -> count increments to 2, warning suppressed by 24h cooldown
    for i in range(20):
        _append(tr_drift, {"type": "drifted_v9_tool_invocation", "seq": 100 + i})
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "drift01", "transcript_path": str(tr_drift), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 3600,
    ) == {}
    assert mod._load_state("drift01")["canary_zero_parsed"] == 2

    # Another 20 drifted lines after 24h+1s -> emits again!
    for i in range(20):
        _append(tr_drift, {"type": "drifted_v9_tool_invocation", "seq": 200 + i})
    out3 = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "drift01", "transcript_path": str(tr_drift), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 24 * 3600 + 1,
    )
    assert "TRANSCRIPT PARSER CANARY" in out3["hookSpecificOutput"]["additionalContext"]
    assert mod._load_state("drift01")["canary_zero_parsed"] == 3

    # Partial / truncated trailing JSON line must NOT be lost across incremental reads!
    tr_part = tmp_path / "partial.jsonl"
    full_line = json.dumps({
        "timestamp": "2026-12-22T11:04:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "item_completed",
            "item": {
                "type": "CommandExecution",
                "id": "exec-part-1",
                "command": "uv run pytest -q tests/",
                "exit_code": 0,
                "duration": {"secs": 210, "nanos": 0},
                "aggregated_output": "",
            },
        },
    })
    split_at = len(full_line) // 2
    tr_part.write_text(full_line[:split_at], encoding="utf-8")
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "part01", "transcript_path": str(tr_part), "cwd": str(tmp_path)},
        dialect="claude",
        now=now,
    ) == {}
    # Complete the line -> next poll reads and alarms!
    with tr_part.open("a", encoding="utf-8") as fh:
        fh.write(full_line[split_at:] + "\n")
    out_p = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "part01", "transcript_path": str(tr_part), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 5,
    )
    assert "HARNESS SPEED ALARM (pytest, 3.5 min" in out_p["hookSpecificOutput"]["additionalContext"]


def test_claude_posttooluse_flaky_parity_sync_and_transcript_dedup(monkeypatch, tmp_path: Path):
    """Positive + negative controls for Claude flaky scanning folded from posttool-harness-defect.sh."""
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(tmp_path / "none.json"))
    mod = _load_mod()
    tr = tmp_path / "claude_flaky.jsonl"
    now = 1_800_000_000.0

    # Negative control: file-read rg quoting flaky marker via sync PostToolUse -> silent
    assert mod.handle_payload(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "clf1",
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "rg 'batch requeued' hooks/"},
            "tool_response": {"stdout": "hooks/foo.sh:5: batch requeued\n", "stderr": ""},
        },
        dialect="claude",
        now=now,
    ) == {}

    # Positive control 1: sync tool_response.stdout fires immediately even before transcript flush!
    out_sync = mod.handle_payload(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "clf1",
            "transcript_path": str(tr),
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "tools/lane-cargo nextest run -p arena-core"},
            "tool_response": {"stdout": "TRY 2 PASS [1.1s] arena-core::net_cap\n", "stderr": ""},
        },
        dialect="claude",
        now=now + 1,
    )
    ctx_sync = out_sync["hookSpecificOutput"]["additionalContext"]
    assert "HARNESS DEFECT ALARM" in ctx_sync and "TRY 2 PASS" in ctx_sync

    # Deduplication: when the exact same tool_result later flushes to the Claude transcript, must NOT double-fire!
    _append(tr, {
        "type": "assistant",
        "timestamp": "2026-12-22T10:00:00Z",
        "message": {"content": [{"type": "tool_use", "id": "tu_f1", "name": "Bash", "input": {"command": "tools/lane-cargo nextest run -p arena-core"}}]},
    })
    _append(tr, {
        "type": "user",
        "timestamp": "2026-12-22T10:00:05Z",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_f1", "content": "TRY 2 PASS [1.1s] arena-core::net_cap\n"}]},
    })
    assert mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "clf1", "transcript_path": str(tr), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 2,
    ) == {}

    # Positive control 2: transcript-only Claude tool_result with a NEW flaky line ALSO fires!
    _append(tr, {
        "type": "assistant",
        "timestamp": "2026-12-22T10:01:00Z",
        "message": {"content": [{"type": "tool_use", "id": "tu_f2", "name": "Bash", "input": {"command": "uv run python3 tools/ratchet/ratchet.py land"}}]},
    })
    _append(tr, {
        "type": "user",
        "timestamp": "2026-12-22T10:01:10Z",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_f2", "is_error": True, "content": "[DEGRADED] failure did not reproduce; batch requeued\n"}]},
    })
    out_tr = mod.handle_payload(
        {"hook_event_name": "PostToolUse", "session_id": "clf1", "transcript_path": str(tr), "cwd": str(tmp_path)},
        dialect="claude",
        now=now + 3,
    )
    assert "HARNESS DEFECT ALARM" in out_tr["hookSpecificOutput"]["additionalContext"]
    assert "batch requeued" in out_tr["hookSpecificOutput"]["additionalContext"]

    # Positive control 3 (ported from test_posttool_harness_defect.py): tail on .log file fires; sed on .sh stays silent
    assert mod.handle_payload(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "clf2",
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "sed -n 1,40p hooks/transcript-telemetry-alarm.py"},
            "tool_response": {"stdout": "ratchet: failure did not reproduce; batch requeued\n", "stderr": ""},
        },
        dialect="claude",
        now=now + 4,
    ) == {}
    out_log = mod.handle_payload(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "clf2",
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "tail -5 /tmp/bgrun/land-batch.log"},
            "tool_response": {"stdout": "ratchet: failure did not reproduce; batch requeued\n", "stderr": ""},
        },
        dialect="claude",
        now=now + 5,
    )
    assert "HARNESS DEFECT ALARM" in out_log["hookSpecificOutput"]["additionalContext"]

    # Negative control 2: green nextest output and mid-line prose mention stay silent
    green = "\n".join([
        "     Summary [ 21.3s] 6992 tests run: 6992 passed (2 slow), 0 skipped",
        "the retry policy says FLAKY tests are logged",
        "- Silent fallback is forbidden; report `[DEGRADED]`.",
    ])
    assert mod.handle_payload(
        {
            "hook_event_name": "PostToolUse",
            "session_id": "clf3",
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "tools/lane-cargo nextest run"},
            "tool_response": {"stdout": green, "stderr": ""},
        },
        dialect="claude",
        now=now + 6,
    ) == {}


def test_mixed_stream_tool_coverage_across_claude_codex_and_agy(tmp_path: Path):
    """Regression: verify tool events parse independently alongside user messages in all 3 harnesses."""
    import transcript_event_adapter as tea

    now = 1_800_000_000.0
    streams = {
        "claude": [
            {"type": "user", "timestamp": "2026-12-22T10:00:00Z", "message": {"content": "run tests"}},
            {"type": "assistant", "timestamp": "2026-12-22T10:00:01Z", "message": {"content": [{"type": "tool_use", "id": "c1", "name": "Bash", "input": {"command": "uv run pytest"}}]}},
            {"type": "user", "timestamp": "2026-12-22T10:00:05Z", "message": {"content": [{"type": "tool_result", "tool_use_id": "c1", "content": "ok"}]}},
        ],
        "codex": [
            {"type": "event_msg", "timestamp": "2026-12-22T10:00:00Z", "payload": {"type": "user_message", "message": "run tests"}},
            {"type": "event_msg", "timestamp": "2026-12-22T10:00:05Z", "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "id": "cx1", "command": ["zsh", "-lc", "uv run pytest"], "exit_code": 0, "duration": {"secs": 4, "nanos": 0}, "aggregated_output": "ok"}}},
        ],
        "agy": [
            {"type": "USER_INPUT", "created_at": "2026-12-22T10:00:00Z", "content": "<USER_REQUEST>\nrun tests\n</USER_REQUEST>"},
            {"type": "PLANNER_RESPONSE", "created_at": "2026-12-22T10:00:01Z", "tool_calls": [{"name": "run_command", "args": {"CommandLine": "\"uv run pytest\""}}]},
            {"type": "GENERIC", "created_at": "2026-12-22T10:00:05Z", "step_index": 2, "content": "Command exited with code 0.\nok\n"},
        ],
    }
    for name, rows in streams.items():
        tr = tmp_path / f"{name}.jsonl"
        for r in rows:
            _append(tr, r)
        res = tea.read_and_parse_transcript(tr, tea.default_adapter_state(), now_ts=now)
        assert any(isinstance(e, tea.UserMessage) for e in res.events), f"{name} missing UserMessage"
        fin = [e for e in res.events if isinstance(e, tea.ToolFinished)]
        assert len(fin) == 1 and fin[0].command == "uv run pytest" and fin[0].exit_code == 0, f"{name} bad ToolFinished: {fin}"


def test_canary_adds_up_unknown_lines_across_small_reads(monkeypatch, tmp_path: Path):
    """Hooks read a few lines per tool call, so a per-read threshold of 20 never fired on real drift."""
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    adapter = sys.modules["transcript_event_adapter"]
    drift = [{"type": "drifted_v9_event"}] * 5
    known = [{"type": "user", "timestamp": "2026-12-03T10:00:00Z", "message": {"role": "user", "content": [{"type": "text", "text": "hi"}]}}]

    def warnings(reads):
        state = mod.default_adapter_state()
        return [bool(adapter.parse_transcript_objects(r, state, now_ts=1_800_000_000.0)[2]) for r in reads]

    assert warnings([drift] * 8) == [False, False, False, True, False, False, False, False]  # then the cooldown
    assert not any(warnings([drift, drift, drift, known] * 3))  # a parsed event starts the count again


def test_every_advisory_the_breaker_queues_is_shown_to_agy(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRANSCRIPT_TELEMETRY_DIR", str(tmp_path / "state"))
    mod = _load_mod()
    spec = importlib.util.spec_from_file_location("breaker_for_queue", HOOK.with_name("pretool-circuit-breaker.py"))
    breaker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(breaker)
    now = 1_800_000_000.0
    for prefix in ("TOOL-NEGLECT ALARM:", "LANE-CARGO ADVISORY:", "DATA-AUDIT ADVISORY:"):
        breaker._queue_agy_advisory("s1234567-rest", f"{prefix} text", now)
        assert mod._pop_pending_advisory("s1234567", now) == f"{prefix} text"
