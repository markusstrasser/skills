"""Positive & negative control tests for git-stash-guard (standalone .sh + dispatcher parity)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent
STASH_SH = HOOKS_DIR / "pretool-git-stash-guard.sh"
DISPATCH = HOOKS_DIR / "pretool-bash-dispatch.py"


def _fake_peer_bin(tmp_path: Path, count: int) -> str:
    p = tmp_path / f"fake_peer_{count}.sh"
    p.write_text(f"#!/bin/sh\necho {count}\n", encoding="utf-8")
    p.chmod(0o755)
    return str(p)


def _run(target: str, cmd: str, tmp_path: Path, peers: int) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, peers)
    env["HOOK_TRIGGER_LOG"] = str(tmp_path / "triggers.jsonl")
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(tmp_path)})
    argv = ["bash", str(STASH_SH)] if target == "sh" else [sys.executable, str(DISPATCH)]
    return subprocess.run(argv, input=payload, capture_output=True, text=True, env=env, timeout=15)


@pytest.mark.parametrize("target", ["sh", "dispatch"])
@pytest.mark.parametrize("peers", [0, 1])
@pytest.mark.parametrize(
    "cmd",
    [
        "git stash pop",
        "git stash pop --index",
        "git stash pop -q",
        "git stash apply",
        "git stash apply --index",
        "git -C /tmp/repo stash pop",
        "cd /tmp && git stash apply",
    ],
)
def test_bare_stash_pop_or_apply_always_blocks(target: str, peers: int, cmd: str, tmp_path: Path):
    """Bare `git stash pop` / `apply` without explicit `stash@{N}` blocks even when peer_count=0."""
    proc = _run(target, cmd, tmp_path, peers)
    assert proc.returncode == 2, (target, peers, cmd, proc.stdout, proc.stderr)
    assert "stash@{N}" in proc.stderr


@pytest.mark.parametrize("target", ["sh", "dispatch"])
@pytest.mark.parametrize("peers", [0, 1])
@pytest.mark.parametrize(
    "cmd",
    [
        "git stash pop stash@{0}",
        "git stash pop --index stash@{2}",
        "git stash apply stash@{1}",
        "git stash apply -q refs/stash@{0}",
        "git stash list",
        "git stash show -p stash@{0}",
        "git stash push -m 'wip' -- foo.py bar.py",
    ],
)
def test_explicit_ref_pop_apply_and_safe_forms_allowed(target: str, peers: int, cmd: str, tmp_path: Path):
    """Explicit `stash@{N}` pop/apply, list/show, and path-limited push pass cleanly."""
    proc = _run(target, cmd, tmp_path, peers)
    assert proc.returncode == 0, (target, peers, cmd, proc.stdout, proc.stderr)
    assert proc.stdout.strip() == ""


@pytest.mark.parametrize("target", ["sh", "dispatch"])
def test_bare_stash_push_still_peer_gated(target: str, tmp_path: Path):
    """Bare `git stash` / `git stash push` (no `-- <paths>`) blocks with peer, advises solo."""
    solo = _run(target, "git stash", tmp_path, peers=0)
    assert solo.returncode == 0
    assert "additionalContext" in solo.stdout

    shared = _run(target, "git stash", tmp_path, peers=1)
    assert shared.returncode == 2
    assert "peer Claude session" in shared.stderr

    empty_dd = _run(target, "git stash push --", tmp_path, peers=1)
    assert empty_dd.returncode == 2
