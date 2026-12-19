"""Positive + negative + hermetic tests for session-shape.py."""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_SPEC = importlib.util.spec_from_file_location("session_shape_mod", SCRIPTS_DIR / "session-shape.py")
assert _SPEC and _SPEC.loader
ss = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = ss
_SPEC.loader.exec_module(ss)


def test_short_session_id_strips_vendor_prefixes():
    assert ss.short_session_id("codex:01a215be-5e56-77f0") == "01a215be"
    assert ss.short_session_id("claude:7abc1234-0000") == "7abc1234"
    assert ss.short_session_id("agy:00071fa4-926c") == "00071fa4"
    assert ss.short_session_id("10fe8b2a-b8a1-4ec1") == "10fe8b2a"


def test_extract_features_supports_agy_codex_claude_and_call_counts():
    # Positive control: agy tool calls weighted by real call counts (NOT DISTINCT=1).
    agy_row = {
        "tools_used": json.dumps({"read_file": 10, "run_command": 5, "edit_file": 2, "invoke_subagent": 3}),
        "duration_min": 10.0,
        "transcript_lines": 100,
        "commits": json.dumps(["abc123"]),
    }
    f_agy = ss.extract_features(agy_row)
    assert abs(f_agy["tool_diversity"] - (4 / 20)) < 1e-6  # pre-fix DISTINCT pinned this to 1.0!
    assert abs(f_agy["bash_fraction"] - (5 / 20)) < 1e-6
    assert abs(f_agy["agent_fraction"] - (3 / 20)) < 1e-6
    assert abs(f_agy["read_write_ratio"] - (10 / 3)) < 1e-6
    assert abs(f_agy["tool_intensity"] - 2.0) < 1e-6
    assert f_agy["read_only_flag"] == 0.0

    # Positive control: codex tool calls (exec + spawn_agent + apply_patch + web_search).
    codex_row = {
        "tools_used": json.dumps({"exec": 8, "spawn_agent": 2, "web_search": 2}),
        "duration_min": 4.0,
        "transcript_lines": 40,
        "commits": json.dumps([]),
    }
    f_codex = ss.extract_features(codex_row)
    assert abs(f_codex["bash_fraction"] - (8 / 12)) < 1e-6
    assert abs(f_codex["agent_fraction"] - (2 / 12)) < 1e-6
    assert abs(f_codex["search_density"] - (2 / 12)) < 1e-6
    assert f_codex["read_only_flag"] == 1.0  # 0 writes and 12 total_tools > 5

    # Backward compat: JSON list format with duplicates still counts calls, not distinct names.
    claude_row = {
        "tools_used": json.dumps(["Read", "Read", "Read", "Bash", "Edit"]),
        "duration_min": 5.0,
        "transcript_lines": 50,
        "commits": json.dumps([]),
    }
    f_claude = ss.extract_features(claude_row)
    assert abs(f_claude["tool_diversity"] - (3 / 5)) < 1e-6
    assert abs(f_claude["bash_fraction"] - (1 / 5)) < 1e-6
    assert abs(f_claude["read_write_ratio"] - (3 / 2)) < 1e-6


def test_session_shape_cli_counts_actual_calls_and_strips_uuid_prefix(tmp_path):
    """Hermetic end-to-end DB test: verifies SQL drops DISTINCT and strips vendor prefix before [:8]."""
    db = tmp_path / "agentlogs.db"
    now_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con = sqlite3.connect(str(db))
    con.executescript(
        """
        CREATE TABLE sessions (
            session_pk INTEGER PRIMARY KEY,
            session_uuid TEXT,
            vendor_session_id TEXT,
            project_slug TEXT,
            start_ts TEXT,
            first_message TEXT,
            duration_min REAL,
            cost_usd REAL,
            transcript_lines INTEGER
        );
        CREATE TABLE runs (run_id TEXT PRIMARY KEY, session_pk INTEGER);
        CREATE TABLE tool_calls (tool_call_id TEXT PRIMARY KEY, run_id TEXT, tool_name TEXT);
        CREATE TABLE git_commits (hash TEXT, session_id TEXT);
        """
    )
    sessions = [
        (1, "codex:01a215be-5e56-77f0", "01a215be", "arena", now_iso, "codex run", 10.0, 0.0, 50),
        (2, "agy:00071fa4-926c-42b5", "00071fa4", "arena", now_iso, "agy run", 10.0, 0.0, 50),
        (3, "claude:7abc1234-1111-2222", "7abc1234", "arena", now_iso, "claude run", 10.0, 0.0, 50),
    ]
    con.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", sessions)
    con.executemany("INSERT INTO runs VALUES (?, ?)", [("r1", 1), ("r2", 2), ("r3", 3)])
    # Session 1 calls `exec` 10 times; pre-fix DISTINCT collapsed this to 1 call (tool_diversity=1.0).
    calls = [(f"c1_{i}", "r1", "exec") for i in range(10)]
    calls += [("c2_1", "r2", "read_file"), ("c2_2", "r2", "read_file"), ("c2_3", "r2", "edit_file")]
    calls += [("c3_1", "r3", "Bash"), ("c3_2", "r3", "Read")]
    con.executemany("INSERT INTO tool_calls VALUES (?, ?, ?)", calls)
    con.commit()
    con.close()

    claude_dir = tmp_path / "claude_home"
    claude_dir.mkdir()
    signals_out = tmp_path / "signals.jsonl"
    candidates_out = tmp_path / "candidates.jsonl"

    env = {
        **os.environ,
        "CLAUDE_DIR": str(claude_dir),
        "AGENTLOGS_DB": str(db),
    }
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "session-shape.py"),
            "--days",
            "7",
            "--all",
            "--json",
            "--signals-out",
            str(signals_out),
            "--candidates-out",
            str(candidates_out),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    by_id = {row["uuid"]: row for row in data}
    assert set(by_id) == {"01a215be", "00071fa4", "7abc1234"}
    assert by_id["01a215be"]["session_id"] == sessions[0][1]
    assert "codex:01" not in by_id and "claude:7" not in by_id
    # Actual call counts preserved: 1 unique tool / 10 calls = 0.1 diversity, 10/10 = 1.0 bash_fraction
    assert abs(by_id["01a215be"]["features"]["tool_diversity"] - 0.1) < 1e-3
    assert abs(by_id["01a215be"]["features"]["bash_fraction"] - 1.0) < 1e-3
    assert abs(by_id["01a215be"]["features"]["tool_intensity"] - 1.0) < 1e-3
    # agy read_file (2) + edit_file (1) -> 2 unique / 3 total = 0.667, read_write_ratio = 2 / (1+1) = 1.0
    assert abs(by_id["00071fa4"]["features"]["tool_diversity"] - 0.667) < 1e-3
    assert abs(by_id["00071fa4"]["features"]["read_write_ratio"] - 1.0) < 1e-3
