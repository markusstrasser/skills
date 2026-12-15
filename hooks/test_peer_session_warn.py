"""Hermetic positive & negative control tests for peer-session-count.sh & sessionstart-peer-session-warn.sh."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
PEER_COUNT = HOOKS_DIR / "peer-session-count.sh"
PEER_WARN = HOOKS_DIR / "sessionstart-peer-session-warn.sh"


def _slug(cwd: Path) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "-", str(cwd.resolve()))


def _touch_mtime(path: Path, epoch: float) -> None:
    os.utime(path, (epoch, epoch))


def _run_count(cwd: Path, env_extra: dict[str, str]) -> int:
    env = dict(os.environ)
    env.update(env_extra)
    proc = subprocess.run(
        ["bash", str(PEER_COUNT), str(cwd)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
        timeout=15,
    )
    return int(proc.stdout.strip())


def test_stale_2_day_old_transcript_ignored_and_fresh_counted(tmp_path: Path):
    """improvement-log.md:4572: a fixture peer whose transcript is 2 days old must NOT count as active."""
    repo = tmp_path / "repo"
    repo.mkdir()
    claude_dir = tmp_path / "claude"
    state_dir = tmp_path / "state"
    (claude_dir / "sessions").mkdir(parents=True)
    proj_dir = claude_dir / "projects" / _slug(repo)
    proj_dir.mkdir(parents=True)
    state_dir.mkdir()

    now = 1_800_000_000.0
    two_days_ago = now - 2 * 86400
    five_min_ago = now - 300

    # Stale peer PID 11111 (transcript + session metadata 2 days old)
    stale_meta = claude_dir / "sessions" / "11111.json"
    stale_meta.write_text(json.dumps({"pid": 11111, "sessionId": "stale-sid", "updatedAt": int(two_days_ago * 1000)}))
    _touch_mtime(stale_meta, two_days_ago)
    stale_tr = proj_dir / "stale-sid.jsonl"
    stale_tr.write_text("{}\n")
    _touch_mtime(stale_tr, two_days_ago)

    # Active peer PID 22222 (session metadata old, but transcript updated 5 min ago)
    active_meta = claude_dir / "sessions" / "22222.json"
    active_meta.write_text(json.dumps({"pid": 22222, "sessionId": "active-sid", "updatedAt": int(two_days_ago * 1000)}))
    _touch_mtime(active_meta, two_days_ago)
    active_tr = proj_dir / "active-sid.jsonl"
    active_tr.write_text("{}\n")
    _touch_mtime(active_tr, five_min_ago)

    base_env = {
        "PEER_CLAUDE_DIR": str(claude_dir),
        "PEER_CODEX_DIR": str(tmp_path / "codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_NOW_EPOCH": str(now),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
    }

    # Stale peer alone -> 0 active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111"}) == 0
    # Active peer alone -> 1 active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "22222"}) == 1
    # Both together -> 1 active (stale filtered out)
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111,22222"}) == 1
    # Filter disabled (0) -> both counted
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111,22222", "PEER_ACTIVE_MAX_IDLE_SEC": "0"}) == 2


def test_tab_tool_mtime_and_etime_fallback(tmp_path: Path):
    """Fresh tab-tool marker or newly launched process counts; 16-day-old idle daemon does not."""
    repo = tmp_path / "repo"
    repo.mkdir()
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    now = 1_800_000_000.0

    # PID 33333: fresh tab-tool marker (10 min old)
    tab_fresh = state_dir / "claude-tab-tool-33333"
    tab_fresh.write_text("Edit foo.py")
    _touch_mtime(tab_fresh, now - 600)

    # PID 44444: stale tab-tool marker (90 min old)
    tab_stale = state_dir / "claude-tab-tool-44444"
    tab_stale.write_text("Read bar.py")
    _touch_mtime(tab_stale, now - 5400)

    base_env = {
        "PEER_CLAUDE_DIR": str(tmp_path / "empty_claude"),
        "PEER_CODEX_DIR": str(tmp_path / "empty_codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_NOW_EPOCH": str(now),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
    }

    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "33333"}) == 1
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "44444"}) == 0

    # Brand-new tab with no files yet (etime = 120s <= 2700s) -> active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "55555", "PEER_PROC_ETIME_SEC_55555": "120"}) == 1
    # 16-day-old daemon with no recent activity (etime = 1400000s > 2700s) -> ignored
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "66666", "PEER_PROC_ETIME_SEC_66666": "1400000", "PEER_PROC_COMM_66666": "codex"}) == 0


def test_sessionstart_peer_session_warn_suppresses_stale_and_warns_active(tmp_path: Path):
    """End-to-end SessionStart hook stays silent on stale peers and warns on active peers."""
    repo = tmp_path / "repo"
    repo.mkdir()
    claude_dir = tmp_path / "claude"
    state_dir = tmp_path / "state"
    (claude_dir / "sessions").mkdir(parents=True)
    proj_dir = claude_dir / "projects" / _slug(repo)
    proj_dir.mkdir(parents=True)
    state_dir.mkdir()

    now = time.time()
    stale_meta = claude_dir / "sessions" / "77777.json"
    stale_meta.write_text(json.dumps({"pid": 77777, "sessionId": "s-old", "updatedAt": int((now - 90000) * 1000)}))
    _touch_mtime(stale_meta, now - 90000)
    (proj_dir / "s-old.jsonl").write_text("{}\n")
    _touch_mtime(proj_dir / "s-old.jsonl", now - 90000)

    active_tab = state_dir / "claude-tab-tool-88888"
    active_tab.write_text("Bash pytest")
    _touch_mtime(active_tab, now - 60)

    payload = json.dumps({"cwd": str(repo), "session_id": "my-sess"})
    common = {
        **os.environ,
        "PEER_CLAUDE_DIR": str(claude_dir),
        "PEER_CODEX_DIR": str(tmp_path / "empty_codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
        "HOOK_TRIGGER_LOG": str(tmp_path / "triggers.jsonl"),
        "CLAUDE_HOOK_SMOKE": "0",
    }

    p_stale = subprocess.run(
        ["bash", str(PEER_WARN)],
        input=payload,
        capture_output=True,
        text=True,
        env={**common, "PEER_CANDIDATE_PIDS": "77777"},
        check=True,
        timeout=15,
    )
    assert "PEER SESSION" not in p_stale.stdout

    p_active = subprocess.run(
        ["bash", str(PEER_WARN)],
        input=payload,
        capture_output=True,
        text=True,
        env={**common, "PEER_CANDIDATE_PIDS": "77777,88888"},
        check=True,
        timeout=15,
    )
    assert "PEER SESSION: 1 active peer session(s)" in p_active.stdout
