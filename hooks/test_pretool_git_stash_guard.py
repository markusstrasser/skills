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
        "(git stash pop)",
        "OUT=$(git stash apply)",
        "git stash apply abc12",
        "git stash apply HEAD",
    ],
)
def test_bare_stash_pop_or_apply_always_blocks(target: str, peers: int, cmd: str, tmp_path: Path):
    """Bare `git stash pop` / `apply` without explicit `stash@{N}` or SHA blocks even when peer_count=0."""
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
        "git stash apply 3f2a9c1",
        "git stash apply --index 3f2a9c101234567890abcdef1234567890abcdef",
        "git stash pop 3f2a9c1",
        "git stash list",
        "git stash show -p stash@{0}",
        "git stash push -m 'wip' -- foo.py bar.py",
        "git stash push -- ./foo.py",
    ],
)
def test_explicit_ref_pop_apply_and_safe_forms_allowed(target: str, peers: int, cmd: str, tmp_path: Path):
    """Explicit `stash@{N}`/SHA pop/apply, list/show, and path-limited push pass cleanly."""
    proc = _run(target, cmd, tmp_path, peers)
    assert proc.returncode == 0, (target, peers, cmd, proc.stdout, proc.stderr)
    assert proc.stdout.strip() == ""


@pytest.mark.parametrize("target", ["sh", "dispatch"])
@pytest.mark.parametrize("peers", [0, 1])
@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -m 'Document recovery;git stash pop;explain the failure' -- notes.md",
        'git commit -m "Avoid bare git stash apply\ngit stash pop" -- notes.md',
        "cat > notes.md <<'EOF'\ngit stash pop\ngit stash apply\nEOF",
        "echo \"$(cat <<'EOF'\nShe said \"don't\"\ngit stash pop\nEOF\n)\"",
        "# git stash pop",
    ],
)
def test_b12_quoted_messages_heredocs_and_comments_never_block(target: str, peers: int, cmd: str, tmp_path: Path):
    """B12: Quote/heredoc/comment text mentioning `git stash pop` must never block solo or shared."""
    proc = _run(target, cmd, tmp_path, peers)
    assert proc.returncode == 0, (target, peers, cmd, proc.stdout, proc.stderr)
    assert proc.stdout.strip() == ""


@pytest.mark.parametrize("target", ["sh", "dispatch"])
@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -m 'Document recovery;git stash pop;explain the failure'",
        "git commit -m \"$(cat <<'EOF'\nShe said \"don't\"\ngit stash pop\nEOF\n)\"",
    ],
)
def test_b12_solo_bare_commit_with_quoted_stash_pop_never_blocks(target: str, cmd: str, tmp_path: Path):
    """B12 exact repro: solo bare `git commit -m` with quoted/heredoc `git stash pop` must pass."""
    proc = _run(target, cmd, tmp_path, peers=0)
    assert proc.returncode == 0, (target, cmd, proc.stdout, proc.stderr)
    assert proc.stdout.strip() == ""


@pytest.mark.parametrize("target", ["sh", "dispatch"])
@pytest.mark.parametrize(
    "cmd",
    [
        "git stash save -- a.py",
        "git stash save 'wip' -- a.py",
        "git stash push -- .",
        "git stash push -- ./",
        "git stash push -- ./.",
        "git stash push -- :/",
        "git stash push -- ':(top)'",
        "git stash push -- '*'",
        "git stash push -- '*.py'",
        "git stash push -- foo.py .",
        "git stash push -- ..",
        'git stash push -m "--" -u',
    ],
)
def test_b12_tree_wide_save_and_broad_push_pathspecs_rejected(target: str, cmd: str, tmp_path: Path):
    """B12: Legacy `stash save -- <path>` and broad/wildcard `stash push -- <broad>` are peer-gated, NOT safe."""
    shared = _run(target, cmd, tmp_path, peers=1)
    assert shared.returncode == 2, (target, cmd, shared.stdout, shared.stderr)
    assert "peer Claude session" in shared.stderr

    solo = _run(target, cmd, tmp_path, peers=0)
    assert solo.returncode == 0, (target, cmd, solo.stdout, solo.stderr)
    assert "additionalContext" in solo.stdout


@pytest.mark.parametrize("target", ["sh", "dispatch"])
def test_b12_push_repo_root_path_and_real_git_save_positive_control(target: str, tmp_path: Path):
    """B12 positive control: real git proves `stash save -- a.py` sweeps unrelated `b.py`,
    and passing the checkout root path to `stash push -- <root>` is also rejected with a peer."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "a.py").write_text("a=1\n")
    (repo / "b.py").write_text("b=1\n")
    subprocess.run(["git", "add", "a.py", "b.py"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"],
        cwd=repo, check=True,
    )
    (repo / "a.py").write_text("a=2\n")
    (repo / "b.py").write_text("b=2\n")

    # 1. Passing the checkout root directly to `push -- <repo>` must block when peer=1.
    root_block = _run(target, f"git stash push -- {repo}", repo, peers=1)
    assert root_block.returncode == 2, (target, root_block.stdout, root_block.stderr)

    # 2. Guard blocks `git stash save -- a.py` when peer=1.
    save_block = _run(target, "git stash save -- a.py", repo, peers=1)
    assert save_block.returncode == 2, (target, save_block.stdout, save_block.stderr)

    # 3. Empirical positive control on real git: `git stash save -- a.py` actually sweeps b.py too!
    subprocess.run(["git", "stash", "save", "--", "a.py"], cwd=repo, check=True, capture_output=True)
    assert (repo / "b.py").read_text() == "b=1\n"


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
