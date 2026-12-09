"""Tests for hooks/userprompt-gate-digest.py (positive, negative and live controls)."""
import json, os, subprocess, sys, time
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "userprompt-gate-digest.sh"
NOW = int(time.time())


def run(prompt, cwd, env=None):
    e = {**os.environ, "HOOK_TRIGGER_LOG": os.devnull, **(env or {})}  # keep tests off the live trigger log
    r = subprocess.run([str(HOOK)], input=json.dumps({"prompt": prompt, "cwd": str(cwd)}),
                       capture_output=True, text=True, env=e, timeout=60)
    assert r.returncode == 0
    return r.stdout


def fixture(tmp_path):
    repo = tmp_path / "arena"
    (repo / ".git/refs/heads").mkdir(parents=True)
    (repo / ".git/refs/heads/main").write_text("abc\n")
    judge = repo / ".claude/worktrees/ratchet"
    dev = repo / ".claude/worktrees/codex-dev"
    cache = tmp_path / "cache"
    (cache / "ratchet/land/outcomes").mkdir(parents=True)
    rows = [
        # queued, start, end, exit, cwd, cmd, host
        (NOW - 9000, NOW - 9000, NOW - 9000 + 600, 0, str(judge), "nextest run -p arena-env --no-fail-fast --run-ignored all -E package(=arena-env)", ""),
        (NOW - 8000, NOW - 8000, NOW - 8000 + 1800, 100, str(judge), "nextest run --workspace --no-fail-fast --run-ignored all", ""),
        (NOW - 6100, NOW - 6100, NOW - 6100 + 40, 0, str(judge), "nextest run --workspace --no-fail-fast --run-ignored all -E (binary_id(=x::all) & test(=mod::flaky_one)) --no-tests=pass", ""),
        (NOW - 5000, NOW - 5000, NOW - 5000 + 280, 0, str(judge), "nextest run --workspace --no-fail-fast --run-ignored all", "hetzner:arena-judge-1"),
        # A dev tree's slow cold run and its fix-then-rerun are neither gate cost nor flakes.
        (NOW - 30000, NOW - 30000, NOW - 30000 + 99999, 0, str(dev), "nextest run --workspace --no-fail-fast --run-ignored all", ""),
        (NOW - 7000, NOW - 7000, NOW - 7000 + 600, 100, str(dev), "nextest run --workspace --no-fail-fast --run-ignored all", ""),
        (NOW - 6000, NOW - 6000, NOW - 6000 + 30, 0, str(dev), "nextest run --workspace --no-fail-fast --run-ignored all -E (binary_id(=x::all) & test(=mod::fixed_in_dev))", ""),
        # A witness the judge runs on every landing is routine, also when it follows a failure.
        (NOW - 9500, NOW - 9500, NOW - 9500 + 20, 0, str(judge), "nextest run --workspace --no-fail-fast --run-ignored all -E (binary_id(=x::all) & test(=episode::routine_witness))", ""),
        (NOW - 6050, NOW - 6050, NOW - 6050 + 20, 0, str(judge), "nextest run --workspace --no-fail-fast --run-ignored all -E (binary_id(=x::all) & test(=episode::routine_witness))", ""),
        # The judge's bisecting module runs are diagnosis, not a gate leg.
        (NOW - 7900, NOW - 7900, NOW - 7900 + 99999, 100, str(judge), "nextest run -p arena-seat --test all -E test(/^token_config::/) --run-ignored all --no-fail-fast", ""),
        (NOW - 20 * 86400, NOW - 20 * 86400, NOW - 20 * 86400 + 99999, 0, str(repo), "nextest run --workspace", ""),
    ]
    (cache / "cargo-timing.tsv").write_text("".join("\t".join(map(str, r)) + "\n" for r in rows))
    (cache / "ratchet/land/outcomes/a.json").write_text(json.dumps({"reason": "workspace failure did not reproduce; requeued"}))
    (cache / "ratchet/land/outcomes/b.json").write_text(json.dumps({"reason": "landed"}))
    (cache / "gate-digest-tests.json").write_text(json.dumps({"main": "abc", "old": "def", "now_n": 7000, "old_n": 6500, "at": time.time()}))
    return repo, cache, {"GATE_DIGEST_REPO": str(repo), "GATE_DIGEST_CACHE": str(cache)}


def test_positive_control_three_lines_with_numbers(tmp_path):
    repo, cache, env = fixture(tmp_path)
    out = run("why is everything so slow?", repo / "crates", env)
    lines = json.loads(out)["hookSpecificOutput"]["additionalContext"].split("\n")
    assert len(lines) == 3
    # Mac: 600 s and 1800 s -> median 1200 s = 20.0 min (43x of 28 s), max 30.0 min (64x).
    assert "Mac n=2 median 20.0 min (43x) max 30.0 min (64x)" in lines[0]
    assert "Hetzner n=1 median 4.7 min (10x)" in lines[0]
    assert "7000 Rust #[test]" in lines[1] and "+500 vs 7 d ago" in lines[1]
    assert "1 landings requeued" in lines[2] and "flaky_one x1 (last " in lines[2]
    assert "fixed_in_dev" not in lines[2] and "routine_witness" not in lines[2]


def test_negative_controls_silent(tmp_path):
    repo, cache, env = fixture(tmp_path)
    assert run("rename this variable please", repo, env) == ""
    assert run("why is everything so slow?", tmp_path / "elsewhere", env) == ""
    assert run("<task-notification> slow", repo, env) == ""


def test_digest_logs_one_trigger_row_per_fire(tmp_path):
    repo, cache, env = fixture(tmp_path)
    log = tmp_path / "triggers.jsonl"
    env["HOOK_TRIGGER_LOG"] = str(log)
    assert run("why is everything so slow?", repo / "crates", env)
    assert run("rename this variable please", repo, env) == ""
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert [(r["hook"], r["action"]) for r in rows] == [("gate-digest", "remind")]


def test_live_ledger_prints_three_lines():
    arena = Path("/Users/alien/Projects/arena")
    if not (Path.home() / ".cache/arena/cargo-timing.tsv").is_file():
        import pytest; pytest.skip("no live ledger")
    out = run("where are the next 10x speedups?", arena)
    lines = json.loads(out)["hookSpecificOutput"]["additionalContext"].split("\n")
    print("\n".join(lines))
    assert len(lines) == 3 and lines[0].startswith("Gate")
