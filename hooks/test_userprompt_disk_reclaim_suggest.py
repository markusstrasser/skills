#!/usr/bin/env python3
"""Test userprompt-disk-reclaim-suggest.py: silent above the threshold, lists candidates with
their archive commands below it, loud about a missing or stale suggestion file, rate-limited
per session, and never runs a command. Run: uv run pytest hooks/test_userprompt_disk_reclaim_suggest.py -q
"""

import json
import os
import subprocess
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "userprompt-disk-reclaim-suggest.py"


def run(
    tmp_path: Path,
    free_gb: float,
    session: str = "s1",
    event: str = "UserPromptSubmit",
    cwd: str | None = None,
    prompt: str = "hi",
):
    env = {
        **os.environ,
        "RECLAIM_CACHE_DIR": str(tmp_path),
        "RECLAIM_HOOK_STATE_DIR": str(tmp_path / "hook-state"),
        "RECLAIM_FREE_GB_OVERRIDE": str(free_gb),
    }
    payload = {
        "session_id": session,
        "hook_event_name": event,
        "prompt": prompt,
        "cwd": cwd if cwd is not None else str(tmp_path / "genomics"),
    }
    return subprocess.run(
        ["python3", str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=8,
        env=env,
    )


def write_suggestions(tmp_path: Path, marker: Path, age_seconds: float = 0) -> None:
    (tmp_path / "genomics/.git").mkdir(parents=True, exist_ok=True)
    trees = tmp_path / "genomics/.claude/worktrees"
    for name in ("small", "big"):
        (trees / name).mkdir(parents=True)
    rows = [
        {
            "path": str(trees / "small"),
            "class": "stale-dirty",
            "size_bytes": 100_000_000,
            "idle_hours": 3,
            "dirty_count": 4,
            "commits_not_on_default": 0,
            "unmatched_commits": 0,
            "archive_command": f"touch {marker}",
            "candidate": True,
        },
        {
            "path": str(trees / "big"),
            "class": "unmerged",
            "size_bytes": 2_000_000_000,
            "idle_hours": 30,
            "dirty_count": 0,
            "commits_not_on_default": 3,
            "unmatched_commits": 2,
            "lock_reason": "campaign lane: do not reap until landed",
            "archive_command": f"touch {marker}",
            "candidate": True,
        },
    ]
    path = tmp_path / "worktree-suggestions.json"
    path.write_text(json.dumps({"candidates": rows, "not_candidates": [], "liveness_known": True}))
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


def context(proc) -> str:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def test_silent_above_threshold(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    proc = run(tmp_path, free_gb=45)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_lists_largest_first_with_archive_command_and_runs_nothing(tmp_path):
    marker = tmp_path / "ran"
    write_suggestions(tmp_path, marker)
    proc = run(tmp_path, free_gb=12)
    ctx = context(proc)
    assert "DISK LOW: 12.0 GB free" in ctx
    assert ctx.index("worktrees/big") < ctx.index("worktrees/small")
    assert "2 with no landed match" in ctx
    assert "locked: campaign lane" in ctx
    assert f"archive: `touch {marker}`" in ctx
    assert "Nothing is removed automatically" in ctx
    assert "2 worktree reclaim candidates hold 2.1 GB" in json.loads(proc.stdout)["systemMessage"]
    assert not marker.exists()


def test_leaves_out_trees_already_removed(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    (tmp_path / "genomics/.claude/worktrees/big").rmdir()
    proc = run(tmp_path, free_gb=12)
    ctx = context(proc)
    assert "worktrees/big" not in ctx
    assert "worktrees/small" in ctx
    assert "Left out 1 listed tree already removed from disk." in ctx
    assert "1 worktree reclaim candidates hold 0.1 GB" in json.loads(proc.stdout)["systemMessage"]


def test_all_listed_trees_removed_says_so(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    for name in ("small", "big"):
        (tmp_path / "genomics/.claude/worktrees" / name).rmdir()
    ctx = context(run(tmp_path, free_gb=12))
    assert "lists no existing worktree candidates" in ctx
    assert "Left out 2 listed trees already removed from disk." in ctx


def test_session_start_echoes_event_name(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    proc = run(tmp_path, free_gb=12, event="SessionStart")
    assert json.loads(proc.stdout)["hookSpecificOutput"]["hookEventName"] == "SessionStart"


def test_missing_file_is_loud(tmp_path):
    ctx = context(run(tmp_path, free_gb=12))
    assert "No reclaim suggestion file" in ctx
    assert "worktree_gc.py suggest" in ctx


def test_stale_file_is_loud(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran", age_seconds=3 * 3600)
    ctx = context(run(tmp_path, free_gb=12))
    assert "3.0 h old" in ctx
    assert "disk-guard.log" in ctx


def test_malformed_file_is_loud(tmp_path):
    (tmp_path / "worktree-suggestions.json").write_text("{not json")
    ctx = context(run(tmp_path, free_gb=12))
    assert "unreadable" in ctx


def test_rate_limited_per_session(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    assert run(tmp_path, free_gb=12).stdout
    assert run(tmp_path, free_gb=12).stdout == ""
    assert run(tmp_path, free_gb=12, session="s2").stdout


def test_each_emitted_warning_logs_one_trigger_row(tmp_path, monkeypatch):
    log = tmp_path / "triggers.jsonl"
    monkeypatch.setenv("HOOK_TRIGGER_LOG", str(log))
    write_suggestions(tmp_path, tmp_path / "ran")
    assert run(tmp_path, free_gb=12).stdout
    assert run(tmp_path, free_gb=12).stdout == ""  # deduped: no output, no row
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert [(r["hook"], r["action"]) for r in rows] == [("disk-reclaim-suggest", "warn")]


def test_repeats_when_free_space_falls_further(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    assert run(tmp_path, free_gb=15).stdout
    assert run(tmp_path, free_gb=9).stdout


def test_malformed_stdin_fails_open(tmp_path):
    env = {**os.environ, "RECLAIM_CACHE_DIR": str(tmp_path), "RECLAIM_FREE_GB_OVERRIDE": "12"}
    proc = subprocess.run(
        ["python3", str(HOOK)], input="{oops", capture_output=True, text=True, timeout=8, env=env
    )
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_other_repo_gets_summary_only(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    (tmp_path / "skills/.git").mkdir(parents=True)
    proc = run(tmp_path, free_gb=12, cwd=str(tmp_path / "skills"))
    ctx = context(proc)
    assert ctx.startswith("DISK LOW: 12.0 GB free")
    assert "worktrees/" not in ctx and "\n" not in ctx


def test_lane_worktree_cwd_maps_to_parent_repo(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    ctx = context(run(tmp_path, free_gb=12, cwd=str(tmp_path / "genomics/.claude/worktrees/small")))
    assert "worktrees/big" in ctx


def test_no_repo_cwd_summary_once_per_band(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    outside = str(tmp_path / "nowhere")
    assert run(tmp_path, free_gb=12, cwd=outside).stdout
    assert run(tmp_path, free_gb=11, cwd=outside).stdout == ""  # same 10-15 band
    assert run(tmp_path, free_gb=9, cwd=outside).stdout  # new band


def test_full_list_repeats_only_when_candidate_set_changes(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    assert "worktrees/big" in context(run(tmp_path, free_gb=12))
    assert run(tmp_path, free_gb=12).stdout == ""
    (tmp_path / "genomics/.claude/worktrees/small").rmdir()
    assert "worktrees/big" in context(run(tmp_path, free_gb=12))


def test_harness_frames_are_skipped(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    note = "<task-notification><task-id>x</task-id>done</task-notification>"
    assert run(tmp_path, free_gb=12, prompt=note).stdout == ""
    relay = "Another Claude session sent a message: status?"
    assert run(tmp_path, free_gb=12, prompt=relay).stdout == ""
    assert run(tmp_path, free_gb=12, prompt="what now?").stdout


def test_other_repo_with_a_removed_tree_elsewhere_stays_summary_only(tmp_path):
    """2026-10-21 review: a removed tree in another repo used to trigger a misleading
    'no candidates … the space is elsewhere' context in this repo."""
    write_suggestions(tmp_path, tmp_path / "ran")
    (tmp_path / "genomics/.claude/worktrees/big").rmdir()
    (tmp_path / "skills/.git").mkdir(parents=True)
    ctx = context(run(tmp_path, free_gb=12, cwd=str(tmp_path / "skills")))
    assert "no existing worktree candidates" not in ctx and "\n" not in ctx


def write_flags(tmp_path: Path, age_seconds: float = 0) -> tuple[Path, Path]:
    idle = tmp_path / "tmp/arena-compat-b1"
    trash = tmp_path / ".Trash"
    for p in (idle, trash):
        p.mkdir(parents=True)
    rows = [
        f"trash\t{8 * 1048576}\t0\t{trash}\temptying Trash frees it",
        f"temp\t{9 * 1048576}\t1\t{idle}\tstranded worktree copy (git registration gone): recover edits before deleting",
        f"cache\t{1048576}\t14\t{tmp_path / 'gone-cache'}\t",
    ]
    path = tmp_path / "flags.tsv"
    path.write_text("\n".join(rows) + "\n")
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))
    return idle, trash


def test_flags_outside_worktrees_are_listed_largest_first(tmp_path):
    # 2026-12-01: the hook showed 0.8 GB of worktrees while /private/tmp held 67 GB.
    write_suggestions(tmp_path, tmp_path / "ran")
    idle, trash = write_flags(tmp_path)
    proc = run(tmp_path, free_gb=12)
    ctx = context(proc)
    assert "Outside worktrees" in ctx
    assert ctx.index(str(idle)) < ctx.index(str(trash))
    assert "9.0 GB, temp" in ctx and "untouched >= 1 d" in ctx
    assert "recover edits before deleting" in ctx
    assert "gone-cache" not in ctx  # removed since the scan
    assert "2 flagged paths hold 17.0 GB" in json.loads(proc.stdout)["systemMessage"]


def test_flag_total_stays_one_line_without_worktree_candidates(tmp_path):
    write_flags(tmp_path)
    (tmp_path / "worktree-suggestions.json").write_text(json.dumps({"candidates": []}))
    ctx = context(run(tmp_path, free_gb=12))
    assert "2 flagged paths hold 17.0 GB" in ctx and "reclaim flags" in ctx
    assert "\n" not in ctx


def test_stale_or_missing_flags_file_is_loud(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    ctx_missing = context(run(tmp_path, free_gb=12))
    assert "No reclaim flags file yet" in ctx_missing
    assert "reclaim status" in ctx_missing and "reclaim safe" in ctx_missing
    write_flags(tmp_path, age_seconds=3 * 3600)
    ctx = context(run(tmp_path, free_gb=7, session="s2"))
    assert "flags file is 3.0 h old" in ctx


def write_alerts(tmp_path: Path, age_seconds: float = 0) -> None:
    rows = [
        f"budget\t{25 * 1048576}\t0\t/private/tmp\tactive temp root exceeds 5.0 GB budget",
        "receipt\t0\t0\t/Users/alien/.cache/reclaim/uv_cache_prune.receipt.json\tuv_cache_prune FAILED / stale 342h",
        "uv_lock\t0\t0\t/Users/alien/.cache/uv/.lock\tlock held 10d by PID 9927",
        "volume\t0\t0\t/Volumes/2TBPNY\texternal volume low: 73 GB free (< 100 GB threshold)",
    ]
    path = tmp_path / "alerts.tsv"
    path.write_text("\n".join(rows) + "\n")
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


def test_alerts_tsv_rendered_separately_without_inflating_flags_gb(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    write_flags(tmp_path)
    write_alerts(tmp_path)
    proc = run(tmp_path, free_gb=12)
    out = json.loads(proc.stdout)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    # flags.tsv total stays strictly 17.0 GB (25 GB budget alert NOT double-counted!)
    assert "2 flagged paths hold 17.0 GB" in out["systemMessage"]
    assert "4 active reclaim alerts (`reclaim status`, `reclaim safe`)" in out["systemMessage"]
    assert "Active reclaim alerts (`reclaim status`" in ctx
    assert "uv_lock" in ctx and "PID 9927" in ctx
    assert "uv_cache_prune FAILED" in ctx
    assert "/Volumes/2TBPNY" in ctx
    assert "25.0 GB, budget, /private/tmp" in ctx
    assert "reclaim safe" in ctx


def test_missing_empty_or_stale_alerts_tsv_ignored_cleanly(tmp_path):
    write_suggestions(tmp_path, tmp_path / "ran")
    write_flags(tmp_path)
    # Missing alerts.tsv -> no alert block, still shows reclaim status / safe pointers
    ctx1 = context(run(tmp_path, free_gb=12, session="a1"))
    assert "Active reclaim alerts" not in ctx1
    assert "reclaim status" in ctx1 and "reclaim safe" in ctx1
    # Empty alerts.tsv -> ignored cleanly
    (tmp_path / "alerts.tsv").write_text("")
    ctx2 = context(run(tmp_path, free_gb=12, session="a2"))
    assert "Active reclaim alerts" not in ctx2
    # Stale alerts.tsv (>2h) -> ignored cleanly
    write_alerts(tmp_path, age_seconds=3 * 3600)
    ctx3 = context(run(tmp_path, free_gb=12, session="a3"))
    assert "Active reclaim alerts" not in ctx3


def test_alerts_summary_stays_one_line_without_worktree_candidates(tmp_path):
    write_flags(tmp_path)
    write_alerts(tmp_path)
    (tmp_path / "worktree-suggestions.json").write_text(json.dumps({"candidates": []}))
    ctx = context(run(tmp_path, free_gb=12))
    assert "2 flagged paths hold 17.0 GB" in ctx
    assert "4 active reclaim alerts (`reclaim status`, `reclaim safe`)" in ctx
    assert "\n" not in ctx
