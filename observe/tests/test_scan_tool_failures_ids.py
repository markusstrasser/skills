"""Positive + negative + hermetic tests for scan_tool_failures.py."""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import scan_tool_failures as stf


def _build_db(path: Path) -> None:
    now_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE sessions (
            session_pk INTEGER PRIMARY KEY,
            session_uuid TEXT
        );
        CREATE TABLE runs (
            run_id TEXT PRIMARY KEY,
            session_pk INTEGER,
            vendor TEXT
        );
        CREATE TABLE tool_calls (
            tool_call_id TEXT PRIMARY KEY,
            run_id TEXT,
            args_json TEXT,
            ts_start TEXT,
            status TEXT
        );
        CREATE TABLE events (
            event_id INTEGER PRIMARY KEY,
            tool_call_id TEXT,
            text TEXT
        );
        """
    )
    sessions = [
        (1, "codex:01a215be-5e56-77f0-8fee-409e3e61a869"),
        (2, "codex:01b99999-5e56-77f0-8fee-409e3e61a869"),
        (3, "codex:01c88888-5e56-77f0-8fee-409e3e61a869"),
        (4, "claude:7aaaaaaa-1111-2222-3333-444444444444"),
        (5, "claude:7bbbbbbb-1111-2222-3333-444444444444"),
        (6, "agy:00071fa4-926c-42b5-9eb4-9d3b890d5359"),
    ]
    con.executemany("INSERT INTO sessions VALUES (?, ?)", sessions)
    runs = [
        ("r1", 1, "codex"),
        ("r2", 2, "codex"),
        ("r3", 3, "codex"),
        ("r4", 4, "claude"),
        ("r5", 5, "claude"),
        ("r6", 6, "agy"),
    ]
    con.executemany("INSERT INTO runs VALUES (?, ?, ?)", runs)
    tb = "Traceback (most recent call last):\n  File \"x.py\", line 1\nModuleNotFoundError: No module named 'numpy'\n"
    # Session 1 has TWO failed tool calls (must still count as 1 distinct session);
    # Sessions 1..6 are 6 distinct sessions that pre-fix collapsed to 3 ('codex:01', 'claude:7', 'agy:0007').
    calls = [
        ("tc1a", "r1", "{}", now_iso, "error"),
        ("tc1b", "r1", "{}", now_iso, "error"),
        ("tc2", "r2", "{}", now_iso, "error"),
        ("tc3", "r3", "{}", now_iso, "error"),
        ("tc4", "r4", "{}", now_iso, "error"),
        ("tc5", "r5", "{}", now_iso, "error"),
        ("tc6", "r6", "{}", now_iso, "error"),
    ]
    con.executemany("INSERT INTO tool_calls VALUES (?, ?, ?, ?, ?)", calls)
    events = [(i + 1, tc[0], tb) for i, tc in enumerate(calls)]
    con.executemany("INSERT INTO events VALUES (?, ?, ?)", events)
    con.commit()
    con.close()


def test_short_session_id_strips_vendor_prefix():
    assert stf.short_session_id("codex:01a215be-5e56-77f0") == "01a215be"
    assert stf.short_session_id("claude:7abc1234-9999") == "7abc1234"
    assert stf.short_session_id("agy:00071fa4-926c") == "00071fa4"
    assert stf.short_session_id("10fe8b2a-b8a1-4ec1") == "10fe8b2a"
    assert stf.short_session_id(None) == ""


def test_scan_counts_distinct_sessions_without_vendor_prefix_collapse(tmp_path, monkeypatch):
    """Positive control: 3 codex:01* + 2 claude:7* + 1 agy:0007* = 6 distinct sessions (not 3).
    Negative control: 2 failures in same codex session still count as 1 distinct session (7 fails, 6 sessions)."""
    db = tmp_path / "agentlogs.db"
    _build_db(db)
    monkeypatch.setattr(stf, "DB", db)

    rows = stf.scan(days=7)
    assert len(rows) == 1
    row = rows[0]
    assert row["cluster"] == "missing-module:numpy"
    assert row["fails"] == 7
    assert row["distinct_sessions"] == 6
    assert row["invoker_primary"] == "interactive_agent"
