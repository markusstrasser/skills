"""Parity tests: pretool-bash-dispatch.py vs the ORIGINAL 28-hook pipeline.

The oracle is the frozen manifest _bash_gates_pre_dispatch_snapshot.json
(captured from ~/.claude/settings.json BEFORE it was edited to point at the
dispatcher) replayed through the ORIGINAL, on-disk hook scripts — honoring
each hook's "if": "Bash(<glob>)" condition exactly as Claude Code would.
Original files are untouched by the consolidation; this test invokes them
directly, so it stays a live oracle even after settings.json is repointed.

Hermetic: every subprocess call passes an isolated HOME (redirects
~/.claude/session-receipts.jsonl, ~/.claude/hook-triggers.jsonl, etc.) and,
for git-touching cases, an isolated non-repo or throwaway-repo cwd — no
writes land in the real ~/.claude or in this repo's own git refs.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import runpy
import signal
import subprocess
from pathlib import Path
import sys
import time
import uuid

import pytest

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
# Every Bash call on this machine runs the live dispatcher, so an edit is tested in a copy next
# to it first (BASH_DISPATCH_PATH=<copy>) and moved over the live file only once this passes.
DISPATCHER = os.environ.get("BASH_DISPATCH_PATH") or os.path.join(HOOKS_DIR, "pretool-bash-dispatch.py")
SNAPSHOT = os.path.join(HOOKS_DIR, "_bash_gates_pre_dispatch_snapshot.json")
_DISPATCHER_NAMESPACE = runpy.run_path(DISPATCHER)
_ITER_SHELL_SEGMENTS = _DISPATCHER_NAMESPACE["_iter_shell_segments"]
_ITER_SHELL_SYNTAX = _DISPATCHER_NAMESPACE["_iter_shell_syntax"]
_SHELL_COMMAND_INDEX = _DISPATCHER_NAMESPACE["_shell_command_index"]


def _if_matches(if_pattern, cmd):
    if not if_pattern:
        return True
    if if_pattern.startswith("Bash(") and if_pattern.endswith(")"):
        return fnmatch.fnmatchcase((cmd or "").lstrip(), if_pattern[len("Bash("):-1])
    return True


def run_oracle(envelope: dict, env: dict, cwd: str) -> dict:
    """Replay the ORIGINAL 28-hook pipeline serially, respecting `if` gates."""
    manifest = json.load(open(SNAPSHOT))["hooks"]
    current_ti = dict(envelope.get("tool_input") or {})
    result = {"exit_code": 0, "block_msg": "", "final_command": current_ti.get("command")}
    for h in manifest:
        cmd_str = current_ti.get("command", "") or ""
        if not _if_matches(h.get("if"), cmd_str):
            continue
        payload = dict(envelope)
        payload["tool_input"] = current_ti
        raw = json.dumps(payload)
        parts = h["command"].split(" ", 1)
        argv = ["python3", parts[1]] if parts[0] == "python3" else [h["command"]]
        try:
            proc = subprocess.run(argv, input=raw, capture_output=True, text=True, timeout=30, env=env, cwd=cwd)
        except Exception:
            continue
        if proc.returncode == 2:
            result["exit_code"] = 2
            so = (proc.stdout or "").strip()
            try:
                obj = json.loads(so)
                result["block_msg"] = obj.get("reason", so) if isinstance(obj, dict) and obj.get("decision") == "block" else ((proc.stderr or so).strip())
            except Exception:
                result["block_msg"] = (proc.stderr or so).strip()
            break
        so = (proc.stdout or "").strip()
        if so:
            try:
                obj = json.loads(so)
            except Exception:
                obj = None
            if isinstance(obj, dict):
                if obj.get("decision") == "block":
                    result["exit_code"] = 2
                    result["block_msg"] = obj.get("reason", so)
                    break
                hso = obj.get("hookSpecificOutput") or {}
                if isinstance(hso, dict) and "updatedInput" in hso:
                    current_ti = hso["updatedInput"]
    result["final_command"] = current_ti.get("command")
    return result


def run_dispatcher(envelope: dict, env: dict, cwd: str) -> dict:
    raw = json.dumps(envelope)
    proc = subprocess.run(["python3", DISPATCHER], input=raw, capture_output=True, text=True, timeout=30, env=env, cwd=cwd)
    result = {"exit_code": proc.returncode, "block_msg": "", "final_command": (envelope.get("tool_input") or {}).get("command")}
    if proc.returncode == 2:
        result["block_msg"] = proc.stderr.strip()
        return result
    so = proc.stdout.strip()
    if so:
        try:
            obj = json.loads(so)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            hso = obj.get("hookSpecificOutput") or {}
            if isinstance(hso, dict) and "updatedInput" in hso:
                result["final_command"] = hso["updatedInput"].get("command")
            result["additionalContext"] = hso.get("additionalContext") if isinstance(hso, dict) else None
    return result


@pytest.fixture
def sandbox(tmp_path):
    """Isolated HOME (kills real ~/.claude writes) + a plain non-git cwd."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    cwd = tmp_path / "work"
    cwd.mkdir()
    (cwd / "pyproject.toml").write_text('[project]\nname = "work"\nversion = "0.1.0"\n')
    env = dict(os.environ)
    env["HOME"] = str(home)
    env.pop("HOOK_TRIGGER_LOG", None)  # conftest's redirect; an isolated HOME has its own log
    env.pop("CLAUDE_SESSION_ID", None)
    return {"env": env, "cwd": str(cwd), "home": str(home)}


@pytest.fixture
def git_sandbox(sandbox):
    """A throwaway git repo cwd — for gates that read `git diff --cached` etc."""
    subprocess.run(["git", "init", "-q"], cwd=sandbox["cwd"], env=sandbox["env"], check=True)
    subprocess.run(["git", "config", "user.email", "t@t.co"], cwd=sandbox["cwd"], env=sandbox["env"], check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=sandbox["cwd"], env=sandbox["env"], check=True)
    return sandbox


def _both(envelope, sb):
    envelope = dict(envelope)
    envelope.setdefault("cwd", sb["cwd"])
    oracle = run_oracle(envelope, sb["env"], sb["cwd"])
    disp = run_dispatcher(envelope, sb["env"], sb["cwd"])
    return oracle, disp


# ---------------------------------------------------------------------------

def test_benign_git_status_passes_both(git_sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git status"}}
    oracle, disp = _both(envelope, git_sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0
    assert oracle["final_command"] == disp["final_command"] == "git status"


# The oracle's git-add-all and no-background-commit scripts were deleted 2026-12-09 (the
# dispatcher is now the only implementation), so these two check the dispatcher alone.
def test_git_add_dash_A_blocks(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git add -A"}}
    _, disp = _both(envelope, sandbox)
    assert disp["exit_code"] == 2
    assert "banned" in disp["block_msg"]


def test_backgrounded_git_commit_blocks(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git commit -m test", "run_in_background": True}}
    _, disp = _both(envelope, sandbox)
    assert disp["exit_code"] == 2
    assert "FOREGROUND" in disp["block_msg"]


def test_git_diff_passes_unmodified_after_env_layer_collapse(git_sandbox):
    """git-noext-inject retired 2026-12-06: agent-zsh-safe.sh sets GIT_CONFIG_GLOBAL."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git diff HEAD~1"}}
    oracle, disp = _both(envelope, git_sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0
    assert disp["final_command"] == "git diff HEAD~1"


def test_bare_modal_passes_unmodified_after_env_layer_collapse(sandbox):
    """bare-modal-guard retired 2026-12-06: ~/.zshenv already puts ~/.local/bin on PATH."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "modal app list"}}
    disp = run_dispatcher(envelope, sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 0
    assert disp["final_command"] == "modal app list"


@pytest.mark.parametrize(
    ("command", "blocked"),
    [
        # arena 2026-12-02: a lane worktree named codex-seatbot-commit made the masked-
        # commit gate block every `git -C <it> log | head`; commit must be the subcommand.
        ("git -C .claude/worktrees/codex-seatbot-commit log --oneline | head", False),
        ("git log --grep=commit | head", False),
        ("git -C .claude/worktrees/codex-seatbot-commit commit -m x | head", True),
        ("cd /r && git -c k=v commit -m x 2>&1 | tail -3", True),
    ],
)
def test_masked_commit_gate_matches_subcommand_not_path(sandbox, command, blocked):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, sandbox["env"], sandbox["cwd"])
    assert (disp["exit_code"] == 2) == blocked, disp
    if blocked:
        assert "git commit piped into" in disp["block_msg"]


@pytest.mark.parametrize(
    ("command", "expected_segments"),
    [
        # Expansions and command substitutions stay opaque even with embedded `;` / `)` / heredocs.
        (
            "printf '%s\\n' ${fallback:-plain;git diff HEAD}",
            ["printf '%s\\n' ${fallback:-plain;git diff HEAD}"],
        ),
        (
            "${x:-a}; git diff",
            ["${x:-a}", " git diff"],
        ),
        (
            "${outer:-${inner:-a;git diff HEAD}}; git log -1",
            ["${outer:-${inner:-a;git diff HEAD}}", " git log -1"],
        ),
        (
            "printf %s $(git diff HEAD); git log -1",
            ["printf %s $(git diff HEAD)", " git log -1"],
        ),
        (
            "printf %s $(printf x # )\n); git diff HEAD",
            ["printf %s $(printf x # )\n)", " git diff HEAD"],
        ),
        (
            "printf %s $( (printf x)# comment )\n); git diff HEAD",
            ["printf %s $( (printf x)# comment )\n)", " git diff HEAD"],
        ),
        (
            "printf %s $(cat <<'EOF'\n)\nEOF\n); git diff HEAD",
            ["printf %s $(cat <<'EOF'\n)\nEOF\n)", " git diff HEAD"],
        ),
        (
            'printf "%s\\n" "$((1 << 2))"; git diff HEAD',
            ['printf "%s\\n" "$((1 << 2))"', " git diff HEAD"],
        ),
        (
            "printf %s `git diff HEAD`; git log -1",
            ["printf %s `git diff HEAD`", " git log -1"],
        ),
        # Compound operators `;`, `&&`, `||`, `|`, `|&`, standalone `&`, and `\n`.
        (
            "cd /repo; git -C /w diff --stat main -- f | grep '^[+-]'",
            ["cd /repo", " git -C /w diff --stat main -- f ", " grep '^[+-]'"],
        ),
        (
            "true && git diff \"$BASE\" -- \"$FILE\"",
            ["true ", " git diff \"$BASE\" -- \"$FILE\""],
        ),
        (
            "false || git log -1\ngit show HEAD",
            ["false ", " git log -1", "git show HEAD"],
        ),
        (
            "echo before; git diff --stat & wait",
            ["echo before", " git diff --stat ", " wait"],
        ),
        (
            "git diff HEAD & printf '%s\\n' --no-ext-diff",
            ["git diff HEAD ", " printf '%s\\n' --no-ext-diff"],
        ),
        (
            "sleep 1 & git log -1",
            ["sleep 1 ", " git log -1"],
        ),
        # Redirection operators (`2>&1`, `&>`, `&>>`, `>&2`, `<&0`) stay in-segment; `|&` splits.
        (
            "git diff HEAD 2>&1 | head",
            ["git diff HEAD 2>&1 ", " head"],
        ),
        (
            "git diff HEAD |& head",
            ["git diff HEAD ", " head"],
        ),
        (
            "git diff HEAD &>out",
            ["git diff HEAD &>out"],
        ),
        (
            "git diff HEAD &>>out",
            ["git diff HEAD &>>out"],
        ),
        (
            "git diff HEAD >&2",
            ["git diff HEAD >&2"],
        ),
        (
            "git diff HEAD <&0",
            ["git diff HEAD <&0"],
        ),
        # Quoted separators/newlines and backslash continuations do NOT split segments.
        (
            'echo "git diff x; y"',
            ['echo "git diff x; y"'],
        ),
        (
            'git commit -m "a\nrg --no-ext-diff"',
            ['git commit -m "a\nrg --no-ext-diff"'],
        ),
        (
            "rg x \\\n  --flag",
            ["rg x \\\n  --flag"],
        ),
        # Joined subshell/operator runs still split after `)` on `;` and `&&`.
        (
            "( cd /w && echo ok 2>&1 | tail -2 ); git -C /w diff --stat",
            ["( cd /w ", " echo ok 2>&1 ", " tail -2 )", " git -C /w diff --stat"],
        ),
        (
            "(tail -2)&& git diff",
            ["(tail -2)", " git diff"],
        ),
        (
            "tail -2 >/dev/null);git log -1",
            ["tail -2 >/dev/null)", "git log -1"],
        ),
    ],
)
def test_shared_shell_scanner_keeps_expansions_and_redirects_opaque(command, expected_segments):
    segments = [seg for seg, _s, _e in _ITER_SHELL_SEGMENTS(command)]
    assert segments == expected_segments


@pytest.mark.parametrize(
    ("command", "expected_segments"),
    [
        # Quoted heredoc body is opaque; leading-space ` EOF` does NOT terminate `<<'EOF'`.
        (
            "git status; cat <<'EOF'\n EOF\ngit diff data;\nEOF\ngit log -1",
            ["git status", " cat <<'EOF'", "git log -1"],
        ),
        # Unquoted heredoc body is opaque through EOF.
        (
            "cat > m.txt <<MSG\n( rg foo )\nMSG\nrg bar",
            ["cat > m.txt <<MSG", "rg bar"],
        ),
        # `<<-'EOF'` strips leading tabs (terminates on `\tEOF`), keeping body opaque.
        (
            "git status; cat <<-'EOF'\n\tbody;\n\tEOF\ngit show HEAD",
            ["git status", " cat <<-'EOF'", "git show HEAD"],
        ),
        # Non-word heredoc delimiter (`END-DATA`) works cleanly.
        (
            "git status; cat <<'END-DATA'\ngit diff data;\nEND-DATA\ngit log -1",
            ["git status", " cat <<'END-DATA'", "git log -1"],
        ),
        # Comments stay opaque until newline; newline starts the next segment.
        (
            "tail f # note ; fake\ngit diff",
            ["tail f # note ; fake", "git diff"],
        ),
        (
            "git status; cat <<'EOF'\ngit diff data; git show data\nEOF\n# git diff comment; git show comment\ngit log -1",
            ["git status", " cat <<'EOF'", "# git diff comment; git show comment", "git log -1"],
        ),
    ],
)
def test_shared_shell_scanner_heredoc_and_comment_opacity(command, expected_segments):
    segments = [seg for seg, _s, _e in _ITER_SHELL_SEGMENTS(command)]
    assert segments == expected_segments


def test_shared_shell_scanner_heredoc_dash_does_not_strip_leading_spaces():
    """`<<-` strips only leading TABs per POSIX, never spaces; an indented-by-space EOF stays in body."""
    command = "cat <<-'EOF'\n  EOF\n\tEOF\ngit log -1"
    segments = [seg for seg, _s, _e in _ITER_SHELL_SEGMENTS(command)]
    assert segments == ["cat <<-'EOF'", "git log -1"]


@pytest.mark.parametrize(
    "command",
    [
        "printf %s ${fallback:-plain;git diff HEAD",
        "printf %s $(git diff HEAD",
        "printf %s `git diff HEAD",
        'echo "$(printf x"; git diff HEAD',
        'echo "${x:-y"; git diff HEAD',
        'echo "`printf x"; git diff HEAD',
        'git diff "unterminated',
        "git diff >",
    ],
)
def test_shared_shell_scanner_raises_on_unbalanced_expansions(command):
    with pytest.raises(ValueError):
        list(_ITER_SHELL_SEGMENTS(command))


@pytest.mark.parametrize(
    ("command", "expected_words"),
    [
        (">out git diff HEAD", ["git", "diff", "HEAD"]),
        ("git 2>/dev/null diff HEAD", ["git", "diff", "HEAD"]),
        ("git -C /w 2>err diff HEAD", ["git", "-C", "/w", "diff", "HEAD"]),
        ("{fd}>out git diff HEAD", ["git", "diff", "HEAD"]),
        ('time GIT_DIR="$PWD/.git" command git -C "/w d" diff 2> "$ERR"',
         ["time", 'GIT_DIR="$PWD/.git"', "command", "git", "-C", '"/w d"', "diff"]),
    ],
)
def test_shared_shell_syntax_separates_redirects_from_words(command, expected_words):
    tokens = list(_ITER_SHELL_SYNTAX(command))
    words = [raw for kind, raw, _s, _e in tokens if kind == "word"]
    redirects = [raw for kind, raw, _s, _e in tokens if kind == "redirect"]
    assert words == expected_words
    assert redirects, f"expected redirect tokens in {command!r}"


def test_shared_shell_syntax_tags_subshell_parens_as_structure():
    tokens = [(kind, raw) for kind, raw, _s, _e in _ITER_SHELL_SYNTAX("( git diff HEAD )")]
    assert ("structure", "(") in tokens
    assert ("structure", ")") in tokens
    assert [raw for kind, raw in tokens if kind == "word"] == ["git", "diff", "HEAD"]


@pytest.mark.parametrize(
    ("command", "expected_cmd_word"),
    [
        ('! GIT_DIR="$PWD/.git" git diff "$BASE"', "git"),
        ('time GIT_DIR="$PWD/.git" git diff "$BASE"', "git"),
        ("time -p git diff HEAD", "git"),
        ('command GIT_DIR="$PWD/.git" git diff "$BASE"', "git"),
        ("command -p git show HEAD", "git"),
        ('exec GIT_DIR="$PWD/.git" git diff "$BASE"', "git"),
        ("exec -a git-alias git log -1", "git"),
        ('time GIT_DIR="$PWD/.git" command git -C "/w d"\tdiff "$BASE"', "git"),
        ('"git" diff HEAD', '"git"'),
        (r"g\it d\iff HEAD", r"g\it"),
        ('git "diff" HEAD', "git"),
    ],
)
def test_shell_command_index_skips_assignments_and_prefix_words(command, expected_cmd_word):
    words = [(raw, s, e) for kind, raw, s, e in _ITER_SHELL_SYNTAX(command) if kind == "word"]
    idx = _SHELL_COMMAND_INDEX(words)
    assert idx is not None and idx < len(words)
    assert words[idx][0] == expected_cmd_word


@pytest.mark.parametrize("option", ["-v", "-V"])
def test_shell_command_index_skips_command_query_modes(option):
    words = [(raw, s, e) for kind, raw, s, e in _ITER_SHELL_SYNTAX(f"command {option} git show") if kind == "word"]
    assert _SHELL_COMMAND_INDEX(words) is None


def test_backgrounded_python_skips_pyunbuffered_inject_after_env_layer_collapse(sandbox):
    """pyunbuffered-inject retired 2026-12-06: agent-zsh-safe.sh exports PYTHONUNBUFFERED=1."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "cd . && python3 script.py", "run_in_background": True}}
    oracle, disp = _both(envelope, sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0
    assert "PYTHONUNBUFFERED=1" not in disp["final_command"]
    assert oracle["final_command"] == disp["final_command"] == "cd . && uv run python3 script.py"


def test_bare_python_rewrites_to_uv_run_both(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "python3 foo.py"}}
    oracle, disp = _both(envelope, sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0
    assert oracle["final_command"] == disp["final_command"] == "uv run python3 foo.py"


def test_uvx_python_blocks_both(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "uvx python3 -c 'import duckdb'"}}
    oracle, disp = _both(envelope, sandbox)
    assert oracle["exit_code"] == 2
    assert disp["exit_code"] == 2
    assert "isolated interpreter" in oracle["block_msg"] or "isolated interpreter" in disp["block_msg"]


def test_cat_missing_file_no_longer_blocks_after_retirement(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "echo \"$(cat /tmp/definitely-missing-file-xyz-parity-test.txt)\""}}
    disp = run_dispatcher(envelope, sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 0


def test_destructive_git_ref_never_hard_blocks_both(git_sandbox):
    """pretool-destructive-git-ref.sh is ADVISORY-FIRST by design (never
    exits 2 on its own — only a hard git failure would). Verifies parity on
    that documented never-blocks invariant using a non-existent ref (which
    git itself will reject harmlessly) so no real destructive op runs."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD~1"}}
    oracle, disp = _both(envelope, git_sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0


def test_malformed_stdin_fails_open(sandbox):
    proc = subprocess.run(["python3", DISPATCHER], input="not json {{{", capture_output=True, text=True,
                           timeout=30, env=sandbox["env"], cwd=sandbox["cwd"])
    assert proc.returncode == 0
    assert proc.stdout.strip() == ""


def test_non_bash_tool_is_noop(sandbox):
    envelope = {"tool_name": "Read", "tool_input": {"file_path": "/tmp/x"}}
    proc = subprocess.run(["python3", DISPATCHER], input=json.dumps(envelope), capture_output=True, text=True,
                           timeout=30, env=sandbox["env"], cwd=sandbox["cwd"])
    assert proc.returncode == 0
    assert proc.stdout.strip() == ""


def test_duckdb_double_quote_advisory_matches(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": 'duckdb -c "SELECT * FROM t WHERE col = \\"value\\""'}}
    oracle, disp = _both(envelope, sandbox)
    assert oracle["exit_code"] == 0
    assert disp["exit_code"] == 0


# ---------------------------------------------------------------------------
# Post-consolidation additions (2026-07-18) — new gates, no pre-consolidation
# oracle to parity-test against, so these call run_dispatcher() directly.
# ---------------------------------------------------------------------------

def _fake_peer_bin(tmp_path, count):
    p = tmp_path / f"fake_peer_{count}.sh"
    p.write_text(f"#!/bin/sh\necho {count}\n")
    p.chmod(0o755)
    return str(p)


def test_git_stash_bare_blocks_when_peer_present(sandbox, tmp_path):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert "peer Claude session" in disp["block_msg"]


def test_git_stash_push_pathlimited_allowed_even_with_peer(sandbox, tmp_path):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash push -- file.txt"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    assert not disp.get("additionalContext")


def test_git_stash_list_readonly_never_blocked(sandbox, tmp_path):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash list"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0


def test_git_stash_no_peer_is_advisory_not_block(sandbox, tmp_path):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 0)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    assert disp.get("additionalContext") and "no peer detected" in disp["additionalContext"]


def test_git_stash_compound_command_still_caught(sandbox, tmp_path):
    """Native port (if=None) catches `cd x && git stash`, unlike a hypothetical
    if="Bash(git*)" gate which would never see a non-git-prefixed compound
    command — this is the coverage the native-vs-subprocess-kept design choice
    buys over cloning git-add-all-guard.sh's if="Bash(git*)" verbatim."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "cd /tmp && git stash"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 2


def _read_trigger_log(sandbox):
    log_path = os.path.join(sandbox["home"], ".claude", "hook-triggers.jsonl")
    if not os.path.isfile(log_path):
        return []
    rows = []
    with open(log_path, "rb") as f:
        for raw in f:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                rows.append(json.loads(line))
    return rows


def test_git_stash_list_readonly_with_peer_logs_exposure_clean(sandbox, tmp_path):
    """T3 (rescue-class-surface-closure-loop): a safe stash form with a peer
    present is the eligible-and-clean denominator row — the guard's
    precondition (stash-shaped, peer present) matched but nothing fired."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash list"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    rows = _read_trigger_log(sandbox)
    exposures = [r for r in rows if r.get("hook") == "git-stash-guard" and r.get("action") == "exposure-clean"]
    assert len(exposures) == 1
    assert exposures[0].get("cmd_tok") == "git"
    assert len(exposures[0].get("cmd_fp", "")) == 8
    assert "cmd" not in exposures[0]  # raw command never persisted


def test_git_stash_push_pathlimited_with_peer_logs_exposure_clean(sandbox, tmp_path):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash push -- file.txt"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 2)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    rows = _read_trigger_log(sandbox)
    exposures = [r for r in rows if r.get("hook") == "git-stash-guard" and r.get("action") == "exposure-clean"]
    assert len(exposures) == 1
    assert "peers=2" in exposures[0].get("detail", "")


def test_git_stash_safe_no_peer_logs_nothing(sandbox, tmp_path):
    """No peer -> the guard's precondition never applied (same scoping as the
    advisory branch) -> no exposure row, not even a false 'clean' one."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash list"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 0)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    rows = _read_trigger_log(sandbox)
    assert not [r for r in rows if r.get("hook") == "git-stash-guard"]


def test_git_stash_block_row_carries_cmd_fingerprint(sandbox, tmp_path):
    """T1 enrichment applied to the pre-existing block path: the block row
    now also carries cmd_tok/cmd_fp, never the raw command."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git stash"}}
    env = dict(sandbox["env"])
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, 1)
    disp = run_dispatcher(envelope, env, sandbox["cwd"])
    assert disp["exit_code"] == 2
    rows = _read_trigger_log(sandbox)
    blocks = [r for r in rows if r.get("hook") == "git-stash-guard" and r.get("action") == "block"]
    assert len(blocks) == 1
    assert blocks[0].get("cmd_tok") == "git"
    assert len(blocks[0].get("cmd_fp", "")) == 8
    assert "cmd" not in blocks[0]


# --- pkill guard (gate 30): every kill selection is replayed with pgrep -------------
# On 2026-11-07 13:12:25 CST a lane worker sent this command, verbatim from its transcript. pkill
# read the quoted `|` as regex alternation and killed every lane and bgrun supervisor on the Mac;
# the old advisory split the command on that `|` before shlex and said nothing.
_KILL_1312 = (
    'pkill -f "grep -qE \\"passed|failed|error\\"" ; '
    "cd /Users/alien/Projects/arena/.claude/worktrees/codex-bots-rogue-imitation && "
    "cat > ~/.cache/arena/bots-rogue-imitation/run.sh <<'EOF'\n"
    "set -x\n"
    "cd /Users/alien/Projects/arena/.claude/worktrees/codex-bots-rogue-imitation\n"
    "uv sync --project bots || exit 10\n"
    "uv run --no-sync --project bots pytest bots/tests -q || exit 11\n"
    "cd bots && uv run --no-sync python -m arena_bots.imitate --episodes 24 --epochs 15 "
    "--eval-episodes 24 --workers 4 --out /Users/alien/.cache/arena/bots-rogue-imitation/run || exit 12\n"
    "EOF\n"
    "BGRUN_DIR=~/.cache/arena/bgrun ~/Projects/skills/bin/bgrun imitate-run -- bash "
    "~/.cache/arena/bots-rogue-imitation/run.sh; ls ~/.cache/arena/bgrun | grep imitate"
)
_PKILL_GATE = _DISPATCHER_NAMESPACE["gate_pkill_guard"]


class _Decoys:
    def __init__(self) -> None:
        self.pids: list[int] = []
        self.procs: list[subprocess.Popen] = []

    def detached(self, *argv: str) -> int:
        """Start argv reparented to launchd, as lane and bgrun supervisors are; return its pid.

        A Popen child stays this test's descendant even in its own session, and so inside the
        caller's tree; only a process launchd adopted lies outside it."""
        script = (
            'my $pid = fork(); die "fork: $!" unless defined $pid; if ($pid) { print $pid; exit 0 }'
            ' POSIX::setsid(); open STDOUT, ">", "/dev/null"; open STDERR, ">", "/dev/null";'
            " exec @ARGV or die"
        )
        out = subprocess.run(
            ["perl", "-MPOSIX", "-e", script, *argv], capture_output=True, text=True, timeout=10, check=True
        )
        pid = int(out.stdout)
        self.pids.append(pid)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            ppid = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout
            if ppid.strip() == "1":
                return pid
            assert ppid.strip(), f"decoy {pid} exited before launchd adopted it"
            time.sleep(0.05)
        raise AssertionError(f"launchd never adopted decoy {pid}")

    def child(self, *argv: str) -> subprocess.Popen:
        proc = subprocess.Popen(list(argv), start_new_session=True)
        self.procs.append(proc)
        return proc


@pytest.fixture
def decoys():
    started = _Decoys()
    yield started
    for pid in started.pids:  # by recorded PID only
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    for proc in started.procs:
        proc.kill()
        proc.wait(timeout=10)


def _wait_for_pgrep(args: list[str], pid: int) -> None:
    """Positive control: the replay's own pgrep must see the decoy before a pass means anything."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        out = subprocess.run(["/usr/bin/pgrep", *args], capture_output=True, text=True).stdout.split()
        if str(pid) in out:
            return
        time.sleep(0.05)
    raise AssertionError(f"pgrep {args} never listed decoy {pid}")


def _bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def test_pkill_1312_command_blocks_with_a_decoy_outside_the_tree(sandbox, decoys):
    decoy = decoys.detached("perl", "-e", "sleep 60", "failed")
    disp = run_dispatcher(_bash(_KILL_1312), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert "BLOCKED by the pkill guard" in disp["block_msg"]
    assert re.search(rf"pid {decoy}\s", disp["block_msg"]), "the decoy is not among the named victims"
    assert "failed" not in disp["block_msg"].split("\n\n")[0].split("\n", 1)[1], "argv leaked"


def test_pkill_alternation_passes_when_only_the_callers_child_matches(sandbox, decoys):
    """The 13:12 shape (quoted alternation under pkill -f) with a token no other process on a
    busy Mac carries, so the only match is this test's own child."""
    tok = uuid.uuid4().hex[:10]
    child = decoys.child("perl", "-e", "sleep 60", f"failed{tok}")
    _wait_for_pgrep(["-f", f"failed{tok}"], child.pid)
    command = f'pkill -f "grep -qE \\"passed{tok}|failed{tok}|error{tok}\\""'
    disp = run_dispatcher(_bash(command), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 0, disp["block_msg"]
    assert "pkill guard" not in (disp.get("additionalContext") or "")


def test_pkill_without_any_match_passes_silently(sandbox):
    disp = run_dispatcher(_bash(f"pkill -f 'nothing-runs-{uuid.uuid4().hex}'"), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 0
    assert "pkill guard" not in (disp.get("additionalContext") or "")


@pytest.mark.parametrize(
    "template",
    [
        "pkill -f {pat}",
        "pgrep -f {pat} | xargs kill",
        "kill $(pgrep -f {pat})",
        "for p in $(pgrep -f {pat}); do kill -9 $p; done",
        "bash -c 'pkill -f {pat}'",
        # A selection the guard cannot replay must not hide one that blocks.
        'pkill -f {pat}; kill $(pgrep -f "$X")',
        "kill $(ps -axo pid=,comm= | grep x | awk '{{print $1}}'); pkill -f {pat}",
    ],
)
def test_pattern_kills_block_a_detached_decoy(sandbox, decoys, template):
    pat = f"pkd{uuid.uuid4().hex[:10]}"
    decoy = decoys.detached("perl", "-e", "sleep 60", pat)
    disp = run_dispatcher(_bash(template.format(pat=pat)), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert re.search(rf"pid {decoy}\s", disp["block_msg"])


def test_killall_blocks_a_detached_decoy_and_passes_a_child(sandbox, decoys, tmp_path):
    """killall selects by process name; a symlink gives the decoy a unique one (a copied
    /bin/sleep dies under code signing). killall skips no ancestors, unlike pkill."""
    outside, inside = (f"pkd{uuid.uuid4().hex[:8]}" for _ in range(2))
    for name in (outside, inside):
        (tmp_path / name).symlink_to("/bin/sleep")
    decoy = decoys.detached(str(tmp_path / outside), "60")
    disp = run_dispatcher(_bash(f"killall {outside}"), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert re.search(rf"pid {decoy}\s", disp["block_msg"])
    child = decoys.child(str(tmp_path / inside), "60")
    _wait_for_pgrep(["-x", inside], child.pid)
    disp = run_dispatcher(_bash(f"killall -m '^{inside}$'"), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 0, disp["block_msg"]


@pytest.mark.parametrize("command", ["kill -9 -1", "kill -- -1", "kill -TERM -- -1", "sudo kill -s KILL -1"])
def test_kill_of_every_process_blocks(sandbox, command):
    disp = run_dispatcher(_bash(command), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert "target -1" in disp["block_msg"]


def _kill_replays(command: str) -> list[tuple[str, list[str] | None]]:
    scan = _DISPATCHER_NAMESPACE["_KillScan"]()
    _DISPATCHER_NAMESPACE["_scan_kill_text"](command, scan)
    scan.resolve()
    replay = _DISPATCHER_NAMESPACE["_pgrep_replay"]
    return [(tool, replay(tool, argv, raw)) for tool, argv, raw in scan.selections]


def test_pkill_quoted_alternation_parses():
    """The old gate cut `pkill -f "a|b"` at the quoted `|`, shlex failed, and it saw nothing."""
    assert _kill_replays('pkill -f "a|b"') == [("pkill", ["-f", "--", "a|b"])]
    assert _kill_replays(_KILL_1312) == [("pkill", ["-f", "--", 'grep -qE "passed|failed|error"'])]


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("pkill -9 -fl 'sleep 999'", [("pkill", ["-f", "--", "sleep 999"])]),
        ("sudo /usr/bin/pkill -KILL -x -f foo", [("pkill", ["-x", "-f", "--", "foo"])]),
        ("timeout 5 pkill -u501 -fd, foo", [("pkill", ["-u", "501", "-f", "--", "foo"])]),
        ("pkill foo -f", [("pkill", ["--", "foo", "-f"])]),
        ("killall -m 'lane.*'", [("killall", ["-s", "-m", "lane.*"])]),
        ("killall -9 -I caffeinate", [("killall", ["-s", "-9", "caffeinate"])]),
        ("pgrep -f x | xargs kill", [("pgrep", ["-f", "--", "x"])]),
        ("pgrep -f x | head -1 | xargs -r kill -9", [("pgrep", ["-f", "--", "x"])]),
        ("pgrep -f x | xargs -I{} kill -TERM {}", [("pgrep", ["-f", "--", "x"])]),
        ("kill $(pgrep -f x)", [("pgrep", ["-f", "--", "x"])]),
        ("kill -9 `pgrep -f 'y|z'`", [("pgrep", ["-f", "--", "y|z"])]),
        ("for p in $(pgrep -f x); do kill $p; done", [("pgrep", ["-f", "--", "x"])]),
        ('pids=$(pgrep -f "a|b"); [ -n "$pids" ] && kill $pids', [("pgrep", ["-f", "--", "a|b"])]),
        ("pgrep -f x | while read p; do kill $p; done", [("pgrep", ["-f", "--", "x"])]),
        ('bash -c "pkill -f foo"', [("pkill", ["-f", "--", "foo"])]),
        ("bash -o pipefail -c 'pgrep -f x | xargs kill'", [("pgrep", ["-f", "--", "x"])]),
        ('eval "pkill -f foo"', [("pkill", ["-f", "--", "foo"])]),
        # Wrappers that run their operand, by name or by path.
        ("nice -n 10 pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("/usr/bin/nice -5 pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("caffeinate -i -t 60 pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("lockf -k -t 0 /tmp/x.lock pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("arch -arch arm64 bash -c 'pkill -f foo'", [("pkill", ["-f", "--", "foo"])]),
        ("/usr/bin/env FOO=1 pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("stdbuf -oL pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("gstdbuf -o L -e 0 pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("setsid -f pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        ("doas -u root pkill -f foo", [("pkill", ["-f", "--", "foo"])]),
        # Pinned to a recorded PID or the caller's own children, signal 0, or a dry run itself.
        ("pkill -F ~/.cache/x.pid", [("pkill", None)]),
        ("pkill -P $$ -f foo", [("pkill", None)]),
        ("pkill -0 -f foo", [("pkill", None)]),
        ("killall -s caffeinate", [("killall", None)]),
        # pgrep output that feeds no kill, a probe, data and remote commands select nothing.
        ("pgrep -f autoland; kill 4567", []),
        ("kill $(cat ~/.cache/x.pid); sleep 1; pgrep -f myjob || echo gone", []),
        ("kill -0 $(pgrep -f x)", []),
        ("kill -1 1234", []),
        ('echo "pkill -f x"; git log --grep kill', []),
        ("# pkill -f x", []),
        ("cat > a.sh <<'EOF'\npkill -f foo\nEOF", []),
        ("ssh host pkill -f foo", []),
    ],
)
def test_kill_selection_forms(command, expected):
    assert _kill_replays(command) == expected


@pytest.mark.parametrize("command", ["doas pkill -f x", "/usr/bin/doas -u root pkill -f x", "sudo pkill -f x"])
def test_kills_as_root_count_other_users_processes(command):
    scan = _DISPATCHER_NAMESPACE["_KillScan"]()
    _DISPATCHER_NAMESPACE["_scan_kill_text"](command, scan)
    assert scan.sudo


@pytest.mark.parametrize(
    "command",
    [
        "ls -la",
        "git status",
        'git commit -m "kill the old path"',
        "rg -n killall src/",
        'rg -n "pkill -f foo" file',
        "echo pkill is dangerous",
        'echo "pkill -f a|b"',
        "cat <<'EOF' >> run.log\n13:12 a worker ran pkill -f x\nEOF",
        "pgrep -f autoland",
        "pgrep -f autoland; kill 4567",
        "cat <<'EOF'\npkill -f x\nEOF",
        "kill -0 $(pgrep -f x)",
        "kill -1 1234",
        "pkill -0 -f x",
        "pkill -F job.pid",
        "pkill -P $$ -f x",
    ],
)
def test_pkill_guard_spawns_nothing_without_a_kill_selection(monkeypatch, command):
    calls: list = []

    def refuse(*args, **kwargs):
        calls.append(args[0] if args else kwargs.get("args"))
        raise AssertionError("the pkill guard spawned a process")

    for name in ("run", "Popen", "check_output", "check_call", "call"):
        monkeypatch.setattr(subprocess, name, refuse)
    assert tuple(_PKILL_GATE(json.dumps(_bash(command)))) == (0, "", "")
    assert calls == []


@pytest.mark.parametrize("command", ["pkill -f 'a|b'", 'pkill -f "unbalanced', 'pkill -f "$PATTERN"'])
def test_pkill_guard_degrades_loudly_when_it_cannot_replay(monkeypatch, command):
    monkeypatch.setenv("HOOK_TRIGGER_LOG", os.devnull)
    real_run = subprocess.run

    def no_pgrep(argv, *args, **kwargs):
        if str(argv[0]).endswith("pgrep"):
            raise FileNotFoundError(argv[0])
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", no_pgrep)
    result = _PKILL_GATE(json.dumps(_bash(command)))
    assert result.code == 0
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[DEGRADED] pkill guard could not dry-run: ")


@pytest.mark.parametrize(
    "command",
    [
        "ps -axo pid=,comm= | grep foo | grep -v grep | awk '{print $1}' | xargs kill",
        "kill -9 $(ps aux | ~/Projects/skills/bin/redact-env | grep 'a|b' | awk '{print $2}')",
        "pids=$(ps -axo pid=,comm= | grep foo | awk '{print $1}'); kill $pids",
        "ps -axo pid=,comm= | grep foo | while read p c; do kill $p; done",
    ],
)
def test_kills_fed_by_ps_degrade_loudly_without_a_replay(monkeypatch, command):
    """grep over ps output selects by text as pkill -f does; no pgrep can replay what it keeps.
    The secret-output gate already blocks `ps aux` and `ps -ef` unless redact-env reads them."""
    monkeypatch.setenv("HOOK_TRIGGER_LOG", os.devnull)

    def refuse(*args, **kwargs):
        raise AssertionError("the pkill guard spawned a process")

    monkeypatch.setattr(subprocess, "run", refuse)
    result = _PKILL_GATE(json.dumps(_bash(command)))
    assert result.code == 0
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[DEGRADED] pkill guard could not dry-run: a kill takes its pids from ps output")


@pytest.mark.parametrize("comm", ["claude", "/Users/alien/.local/bin/claude", "2.1.319"])
def test_pkill_caller_tree_is_the_nearest_claude_and_its_descendants(monkeypatch, comm):
    """Process shapes seen on 2026-11-07: an interactive session's comm is the symlink path it
    was started by, a lane's `claude -p` worker shows `claude`, a versioned binary its version."""
    hook, shell, agent, supervisor = 50001, 50002, 50003, 50004
    sibling, agent_tool, other_lane = 50005, 50006, 50007
    table = {
        hook: (shell, 501, "00:00", "python3"),
        shell: (agent, 501, "00:00", "/bin/sh"),
        agent: (supervisor, 501, "10:00", comm),
        supervisor: (1, 501, "10:01", "bash"),
        agent_tool: (agent, 501, "05:00", "/opt/homebrew/bin/zsh"),
        sibling: (supervisor, 501, "10:00", "caffeinate"),
        other_lane: (1, 501, "20:00", "bash"),
    }
    monkeypatch.setattr(os, "getppid", lambda: shell)
    assert _DISPATCHER_NAMESPACE["_pkill_caller_tree"](table) == {agent, shell, hook, agent_tool}
    table[agent] = (supervisor, 501, "10:00", "python3")  # no Claude ancestor: the hook's parent
    assert _DISPATCHER_NAMESPACE["_pkill_caller_tree"](table) == {shell, hook}


@pytest.mark.parametrize(
    "comm",
    [
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
        "/opt/homebrew/lib/node_modules/@openai/codex/node_modules/@openai/codex-darwin-arm64"
        "/vendor/aarch64-apple-darwin/bin/codex",
    ],
)
def test_pkill_caller_tree_roots_at_a_codex_agent(monkeypatch, comm):
    """~/.codex/hooks.json runs this dispatcher through agent-infra's codex_hook_shim.py, so under
    Codex the chain is hook -> bash -> shim -> codex, with no Claude process above it. The agent's
    own tool shells and what they started hang off the codex process."""
    hook, bash, shim, codex, app = 60001, 60002, 60003, 60004, 60005
    tool_shell, dev_server, other_lane = 60006, 60007, 60008
    table = {
        hook: (bash, 501, "00:00", "python3"),
        bash: (shim, 501, "00:00", "/bin/bash"),
        shim: (codex, 501, "00:00", "python3"),
        codex: (app, 501, "30:00", comm),
        app: (1, 501, "40:00", "/Applications/ChatGPT.app/Contents/MacOS/ChatGPT"),
        tool_shell: (codex, 501, "05:00", "/bin/zsh"),
        dev_server: (tool_shell, 501, "04:00", "python3"),
        other_lane: (1, 501, "20:00", "bash"),
    }
    monkeypatch.setattr(os, "getppid", lambda: bash)
    tree = _DISPATCHER_NAMESPACE["_pkill_caller_tree"](table)
    assert tree == {codex, hook, bash, shim, tool_shell, dev_server}


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        # A numeric parent or group is a recorded PID, as `kill 4489` and `kill -TERM -- -4425` are.
        ("pkill -TERM -P 4425", [("pkill", None)]),
        ("kill -TERM $(pgrep -P 4425)", [("pgrep", None)]),
        ("pkill -g 4425 -f worker", [("pkill", None)]),
        ("pkill -P4425,4426", [("pkill", None)]),
        # -P 1 is every process launchd adopted: lane and bgrun supervisors among them.
        ("pkill -P 1", [("pkill", ["-P", "1"])]),
        ("pkill -P 4425,1", [("pkill", ["-P", "4425,1"])]),
        # -v turns a pin into every other process.
        ("pkill -v -P 4425", [("pkill", ["-v", "-P", "4425"])]),
        ("pkill -F job.pid -v", [("pkill", ["-F", "job.pid", "-v"])]),
    ],
)
def test_kill_selections_pinned_to_recorded_pids(command, expected):
    assert _kill_replays(command) == expected


@pytest.mark.parametrize("command", ["pkill -TERM -P 4425", "kill -TERM $(pgrep -P 4425)", "pkill -g 4425"])
def test_pkill_guard_spawns_nothing_for_a_recorded_parent_or_group(monkeypatch, command):
    def refuse(*args, **kwargs):
        raise AssertionError("the pkill guard spawned a process")

    monkeypatch.setattr(subprocess, "run", refuse)
    assert tuple(_PKILL_GATE(json.dumps(_bash(command)))) == (0, "", "")


def test_pkill_tilde_pattern_blocks_a_detached_decoy(sandbox, decoys):
    """The shell expands an unquoted `~` before pkill runs; a replay of the literal `~/…` matched
    nothing, so `pkill -f ~/Projects/skills` passed while its spelled-out path was blocked."""
    tok = f"pkd{uuid.uuid4().hex[:10]}"
    decoy = decoys.detached("perl", "-e", "sleep 60", os.path.join(sandbox["env"]["HOME"], tok, "run"))
    disp = run_dispatcher(_bash(f"pkill -f ~/{tok}"), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert re.search(rf"pid {decoy}\s", disp["block_msg"])
    assert f"`pkill -f ~/{tok}`" in disp["block_msg"], "the block names the selection as written"


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("pkill -f ~/x", [("pkill", ["-f", "--", os.path.expanduser("~/x")])]),
        ("pgrep -f ~/x/y | xargs kill", [("pgrep", ["-f", "--", os.path.expanduser("~/x/y")])]),
        ("pkill -f ~", [("pkill", ["-f", "--", os.path.expanduser("~")])]),
        ("pkill -f '~/x'", [("pkill", ["-f", "--", "~/x"])]),
        ("pkill -f \\~/x", [("pkill", ["-f", "--", "~/x"])]),
        ("pkill -f a~/x", [("pkill", ["-f", "--", "a~/x"])]),
    ],
)
def test_kill_patterns_get_the_shells_tilde_expansion(command, expected):
    assert _kill_replays(command) == expected


def test_kill_pattern_with_a_directory_stack_tilde_cannot_replay():
    scan = _DISPATCHER_NAMESPACE["_KillScan"]()
    _DISPATCHER_NAMESPACE["_scan_kill_text"]("pkill -f ~+/x", scan)
    scan.resolve()
    ((tool, argv, raw),) = scan.selections
    with pytest.raises(_DISPATCHER_NAMESPACE["_DryRunError"], match="~\\+"):
        _DISPATCHER_NAMESPACE["_pgrep_replay"](tool, argv, raw)


@pytest.mark.parametrize(
    "template",
    [
        'pkill -f "$HOME/{tok}"',
        "pkill -f ${{HOME}}/{tok}",
        'd=$HOME/{tok}; pkill -f "$d"',
        'd=~/{tok} && kill $(pgrep -f "$d")',
    ],
)
def test_pkill_home_pattern_blocks_a_detached_decoy(sandbox, decoys, template):
    """The re-read's probe: `pkill -f "$HOME/Projects/arena/.claude/worktrees"` matched 17 live lane
    processes and got only an advisory, while its `~` spelling was blocked."""
    tok = f"pkd{uuid.uuid4().hex[:10]}"
    decoy = decoys.detached("perl", "-e", "sleep 60", os.path.join(sandbox["env"]["HOME"], tok, "run"))
    command = template.format(tok=tok)
    disp = run_dispatcher(_bash(command), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2, disp
    assert re.search(rf"pid {decoy}\s", disp["block_msg"])
    assert "$" in disp["block_msg"].split("would also", 1)[0], "the block names the selection as written"


_HOME = os.environ["HOME"]


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('pkill -f "$HOME/x"', [("pkill", ["-f", "--", f"{_HOME}/x"])]),
        ("pkill -f ${HOME}/x", [("pkill", ["-f", "--", f"{_HOME}/x"])]),
        ('d=$HOME/x; pkill -f "$d/y"', [("pkill", ["-f", "--", f"{_HOME}/x/y"])]),
        ('export d=~/x; pkill -f "$d"', [("pkill", ["-f", "--", f"{_HOME}/x"])]),
        ('d=a; kill $(pgrep -f "$d")', [("pgrep", ["-f", "--", "a"])]),
        ('HOME=/x; pkill -f "$HOME/y"', [("pkill", ["-f", "--", "/x/y"])]),
        ('d="a b"; pkill -f "$d"', [("pkill", ["-f", "--", "a b"])]),
        ("pkill -f $'a\\tb'", [("pkill", ["-f", "--", "a\tb"])]),
        ("sh -c 'pkill -f \"$HOME/x\"'", [("pkill", ["-f", "--", f"{_HOME}/x"])]),
        ('pkill -v -F "$HOME/x.pid"', [("pkill", ["-v", "-F", f"{_HOME}/x.pid"])]),
        ('killall "$HOME/x"', [("killall", ["-s", f"{_HOME}/x"])]),
    ],
)
def test_kill_patterns_get_known_variables(command, expected):
    assert _kill_replays(command) == expected


@pytest.mark.parametrize(
    "command",
    [
        'd=~/x; d=~/y; pkill -f "$d"',  # set twice
        '[ -n "$x" ] && d=a; pkill -f "$d"',  # may not run
        'if true; then d=a; fi; pkill -f "$d"',
        'while true; do d=a; pkill -f "$d"; done',
        'for d in a b; do pkill -f "$d"; done',
        'd=a; for i in 1 2; do pkill -f "$d"; d=b; done',
        'd=a pkill -f "$d"',  # pkill's environment, not the shell's
        'HOME=/x pkill -f "$HOME/y"',
        'pkill -f "$d"; d=a',  # set after the kill
        'd=a & pkill -f "$d"',  # in a background subshell
        "(d=a); pkill -f \"$d\"",
        "d=a; sh -c 'pkill -f \"$d\"'",  # a child shell sees the environment only
        'd=a; source x.sh; pkill -f "$d"',
        'd="a b"; pkill -f $d',  # bash splits it, zsh does not
        "IFS=/; pkill -f $HOME",
        'pkill -f "$PATTERN"',
    ],
)
def test_kill_patterns_with_values_the_guard_cannot_know(command):
    with pytest.raises(_DISPATCHER_NAMESPACE["_DryRunError"], match="holds a shell expansion"):
        _kill_replays(command)


_KILL_AT_COMMAND = _DISPATCHER_NAMESPACE.get("_kill_word_at_command_position")


@pytest.mark.parametrize(
    "command",
    [
        "pkill -f x",
        "cd /tmp && pkill -f x",
        "sudo -u root /usr/bin/pkill -f x",
        "nice -n 5 pkill -f x",
        "timeout 5 killall foo",
        "X=1 kill $p",
        "2>&1 kill $p",
        ">|out kill $p",
        ">/dev/null 2>&1 kill $p",
        "if kill -0 $p; then echo up; fi",
        "for p in $(pgrep -f x); do kill $p; done",
        "pgrep -f x | xargs -r kill -9",
        "bash -c 'pkill -f x'",
        'eval "pkill -f x"',
        "echo $(kill -9 $p)",
        "`kill $p`",
        "cmd=x\nkill $p",
        "$SUDO kill $p",
        "s\\udo pkill -f x",
        "echo pkill -f x | sh",  # a shell reads what echo and printf print
        "printf pkill | sh",
    ],
)
def test_kill_words_a_shell_could_run_are_parsed(command):
    assert _KILL_AT_COMMAND(command)


@pytest.mark.parametrize(
    "command",
    [
        "rg " + ",kill" * 6000,  # each kill word walked back to the word's start: 5.5 s at 30 KiB
        "rg" + "x" * 30000 + " ,kill" * 3000,  # each matched the long first word again: 0.5 s
    ],
    ids=["one-long-word", "long-first-word"],
)
def test_pkill_prefilter_takes_linear_time(command):
    """Every Bash call runs the prefilter, so its cost may grow only with the command's length."""
    started = time.perf_counter()
    assert not _KILL_AT_COMMAND(command)
    assert time.perf_counter() - started < 0.25


_BIG_PROSE = "\n".join(
    f"Line {i}: we kill nothing here; see ~/Projects/skills/hooks and skills/bin/lane." for i in range(1500)
)


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/Projects/skills/bin/lane | head -5",
        "uv run pytest ~/Projects/skills/hooks/test_bash_dispatch.py -q",
        "tmux kill-session -t x",
        "docker kill abc",
        "rg -n killall src/",
        "git log --grep killall",
        "ssh host pkill -f foo",
        "python3 -c 'import os; os.kill(1234, 15)'",
        f"git commit -F - -- skills/x <<'EOF'\nSummary line\n\n{_BIG_PROSE}\nEOF",
        f"rg -n skills {'~/Projects/skills/hooks/x.py ' * 2000}",
    ],
)
def test_pkill_guard_parses_nothing_without_a_kill_word_a_shell_could_run(monkeypatch, command):
    """Every Bash call runs this gate. A command that only mentions kill (a `skills` path, prose, a
    subcommand of another program) costs a regex, not a parse: the parse grew past 0.4 s on a
    100 KiB argument."""

    def refuse(*args, **kwargs):
        raise AssertionError("the pkill guard parsed a command with no kill to run")

    monkeypatch.setitem(_PKILL_GATE.__globals__, "_scan_kill_text", refuse)
    assert not _KILL_AT_COMMAND(command)
    assert tuple(_PKILL_GATE(json.dumps(_bash(command)))) == (0, "", "")


def test_pkill_guard_degrades_loudly_when_its_scan_fails(monkeypatch):
    """Any exception in the scan is an advisory, not only the lexer's ValueError: an AttributeError
    used to reach the dispatcher's per-gate `except Exception: continue` and pass silently."""
    monkeypatch.setenv("HOOK_TRIGGER_LOG", os.devnull)

    def broken(*args, **kwargs):
        raise AttributeError("scan bug")

    monkeypatch.setitem(_PKILL_GATE.__globals__, "_scan_kill_text", broken)
    result = _PKILL_GATE(json.dumps(_bash("pgrep -f x | xargs kill")))
    assert result.code == 0
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[DEGRADED] pkill guard could not dry-run: the scan failed (AttributeError: scan bug)")


@pytest.mark.parametrize(
    "template",
    [
        # Forms the review found passing silently with a pattern that had 15 outside matches.
        "pids=$(pgrep -f {pat}); kill ${{=pids}}",
        'pids=($(pgrep -f {pat})); kill "${{pids[@]}}"',
        "(pgrep -f {pat}) | xargs kill",
        "while read p; do kill $p; done < <(pgrep -f {pat})",
        "bash <<EOF\npkill -f {pat}\nEOF",
        "/usr/bin/time pkill -f {pat}",
        "pgrep -f {pat} | xargs -I% sh -c 'kill %'",
        # assignments after a reserved word (the re-read's Next line 67)
        "for j in a; do p=$(pgrep -f {pat}); kill $p; done",
        "if pids=$(pgrep -f {pat}); then kill $pids; fi",
        # files and positional parameters (the re-read's Next line 60)
        "pgrep -f {pat} > f; kill $(< f)",
        "pgrep -f {pat} | tee f >/dev/null; xargs kill < f",
        'set -- $(pgrep -f {pat}); kill "$@"',
        "echo pkill -f {pat} | sh",
        "printf 'pkill -f {pat}\\n' | sh",
    ],
)
def test_traced_kills_block_a_detached_decoy(sandbox, decoys, template):
    pat = f"pkd{uuid.uuid4().hex[:10]}"
    decoy = decoys.detached("perl", "-e", "sleep 60", pat)
    disp = run_dispatcher(_bash(template.format(pat=pat)), sandbox["env"], sandbox["cwd"])
    assert disp["exit_code"] == 2, disp
    assert re.search(rf"pid {decoy}\s", disp["block_msg"])


_X = [("pgrep", ["-f", "--", "x"])]
_PKILL_X = [("pkill", ["-f", "--", "x"])]


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        # zsh word splitting and arrays
        ("pids=$(pgrep -f x); kill ${=pids}", _X),
        ("pids=$(pgrep -f x); kill ${(f)pids}", _X),
        ('pids=($(pgrep -f x)); kill "${pids[@]}"', _X),
        ("declare -a pids=($(pgrep -f x)); kill $pids", _X),
        ('pids=(${(f)"$(pgrep -f x)"}); kill $pids', _X),
        ('mapfile -t pids < <(pgrep -f x); kill "${pids[@]}"', _X),
        ("p=$(pgrep -f x); q=$p; kill $q", _X),
        # xargs and loops fed by a variable, a group, a process substitution or a file
        ('pids=$(pgrep -f x); echo "$pids" | xargs kill', _X),
        ("(pgrep -f x) | xargs kill", _X),
        ("{ pgrep -f x; } | xargs kill", _X),
        ("while read p; do kill $p; done < <(pgrep -f x)", _X),
        ("xargs kill < <(pgrep -f x)", _X),
        ("pgrep -f x > pids.txt; kill $(cat pids.txt)", _X),
        ("pgrep -f x | read p; kill $p", _X),
        ("pgrep -f x | xargs -I% sh -c 'kill %'", _X),
        ("pgrep -f x | python3 pick.py | xargs kill", _X),
        # assignments after reserved words
        ("for j in a b; do p=$(pgrep -f x); kill $p; done", _X),
        ("if pids=$(pgrep -f x); then kill $pids; fi", _X),
        ("while p=$(pgrep -f x); do kill $p; done", _X),
        ("{ p=$(pgrep -f x); kill $p; }", _X),
        ("if false; then :; else p=$(pgrep -f x); kill $p; fi", _X),
        # files and positional parameters (the re-read's Next line 60)
        ("pgrep -f x > f; kill $(< f)", _X),
        ("pgrep -f x | tee f >/dev/null; kill $(cat f)", _X),
        ("pgrep -f x > a; cat a > b; kill $(cat b)", _X),
        ("pgrep -f x > ~/p.pid; kill $(cat $HOME/p.pid)", _X),
        ('set -- $(pgrep -f x); kill "$@"', _X),
        ("set -A pids $(pgrep -f x); kill $pids", _X),
        ("sh -c 'kill $1' _ $(pgrep -f x)", _X),
        # shell text the command runs
        ("bash <<EOF\npkill -f x\nEOF", _PKILL_X),
        ("sudo sh <<'EOF'\npkill -f x\nEOF", _PKILL_X),
        ("bash <<<'pkill -f x'", _PKILL_X),
        ("cat <<'EOF' | sh\npkill -f x\nEOF", _PKILL_X),
        ("echo 'pkill -f x' | sh", _PKILL_X),
        ('cmd="pkill -f x"; eval $cmd', _PKILL_X),
        ('cmd="pkill -f x"; $cmd', _PKILL_X),
        ("bash -s <<EOF\nfor p in \\$(pgrep -f x); do kill \\$p; done\nEOF", _X),
        # text a shell reads with its escapes decoded (the old scan replayed `xn`) and `$'…'` text
        ("printf 'pkill -f x\\n' | sh", _PKILL_X),
        ("echo -e 'pkill -f x\\n' | sh", _PKILL_X),
        ("echo $'pkill -f x\\n' | sh", _PKILL_X),
        ("sh -c $'pkill -f x\\n'", _PKILL_X),
        ('d=x; sh -c "pkill -f $d"', _PKILL_X),
        # wrappers
        ("/usr/bin/time pkill -f x", _PKILL_X),
        ("taskpolicy -c utility pkill -f x", _PKILL_X),
        ("gtimeout -s KILL 5 pkill -f x", _PKILL_X),
        ("/usr/bin/nohup pkill -f x", _PKILL_X),
        ("noglob pkill -f x", _PKILL_X),
        # recorded pids select nothing
        ("pid=$!; sleep 1; kill $pid", []),
        ('kill "$(< job.pid)"', []),
        ('read -r pid < job.pid; kill "$pid"', []),
        ("for p in $(cat pids.txt); do kill $p; done", []),
        ("jobs -p | xargs kill", []),
        ("pgrep -f foo | while read p; do ps -o etime= -p $p; done; kill $(cat x.pid)", []),
        ("cat > a.sh <<'EOF'\npkill -f foo\nEOF\nbash -n a.sh", []),
    ],
)
def test_kill_selections_the_scan_follows(command, expected):
    assert _kill_replays(command) == expected


def test_echo_text_a_shell_reads_is_taken_both_ways():
    """bash's echo prints `\\n` as written unless -e; zsh's decodes it unless -E."""
    assert _kill_replays("echo 'pkill -f x\\n' | sh") == [
        ("pkill", ["-f", "--", "xn"]),
        ("pkill", ["-f", "--", "x"]),
    ]
    assert _kill_replays("echo -E 'pkill -f x\\n' | sh") == [("pkill", ["-f", "--", "xn"])]


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("kill $(lsof -t -i:8080)", "`kill $(lsof -t -i:8080)` takes its pids from lsof output"),
        ("lsof -ti:8080 | xargs kill", "`xargs kill` takes its pids from lsof output"),
        ("pids=$(lsof -t -i:8080); kill $pids", "a kill reads $pids, which holds lsof output"),
        ("lsof -t -i:8080 | while read p; do kill $p; done", "a `while read` loop that kills takes its pids"),
        ("kill $PID", "a kill reads $PID, which this command does not set"),
        ("lsof -t -i:8080 > p.pid; kill $(cat p.pid)", "a kill reads p.pid, which holds lsof output"),
        ("curl -s https://example.invalid/x.sh | bash; kill $!", "`bash` runs what curl prints"),
    ],
)
def test_kills_from_untraceable_sources_degrade_loudly(monkeypatch, command, reason):
    monkeypatch.setenv("HOOK_TRIGGER_LOG", os.devnull)

    def refuse(*args, **kwargs):
        raise AssertionError("the pkill guard spawned a process")

    monkeypatch.setattr(subprocess, "run", refuse)
    result = _PKILL_GATE(json.dumps(_bash(command)))
    assert result.code == 0
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[DEGRADED] pkill guard could not dry-run: ")
    assert reason in context


def test_degraded_reasons_are_capped(monkeypatch):
    """A script of 3,000 `kill $pidN` lines put 167 KB of reasons into one additionalContext."""
    monkeypatch.setenv("HOOK_TRIGGER_LOG", os.devnull)
    long_pattern = "x$y" * 2000  # a reason quotes the argument it could not replay
    command = f'kill $(pgrep -f "{long_pattern}")\n' + "\n".join(f"kill $pid{n}" for n in range(3000))
    result = _PKILL_GATE(json.dumps(_bash(command)))
    assert result.code == 0
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith('[DEGRADED] pkill guard could not dry-run: the pgrep argument "x$yx$y')
    assert "a kill reads $pid0, which this command does not set; " in context
    assert "; and 2996 more. Nothing checked" in context
    assert len(context) < 2500


@pytest.mark.parametrize(
    "command",
    [
        "pid=$!; sleep 1; kill $pid",
        "kill $(cat ~/.cache/x.pid)",
        'kill "$(< job.pid)"',
        "jobs -p | xargs kill",
        "kill %1; kill -TERM -- -4425; kill $!",
        "pgrep -f foo | while read p; do ps -o etime= -p $p; done; kill $(cat x.pid)",
        # pid files read after a reserved word, which drew a false [DEGRADED] (re-read: 5 of 34)
        "for n in a b; do p=$(cat ~/.cache/x/$n.pid); kill $p; done",
        "if p=$(cat x.pid); then kill $p; fi",
        "sleep 60 & echo $! > job.pid; kill $(cat job.pid)",
        'set -e; kill "$@"',
    ],
)
def test_kills_of_recorded_pids_pass_silently(monkeypatch, command):
    def refuse(*args, **kwargs):
        raise AssertionError("the pkill guard spawned a process")

    monkeypatch.setattr(subprocess, "run", refuse)
    assert tuple(_PKILL_GATE(json.dumps(_bash(command)))) == (0, "", "")


def _fake_pgrep_bin(tmp_path, n_lines):
    p = tmp_path / f"fake_pgrep_{n_lines}.sh"
    body = "\n".join(f"echo '{1000+i} line{i}'" for i in range(n_lines))
    p.write_text(f"#!/bin/sh\n{body}\n")
    p.chmod(0o755)
    return str(p)


def test_settings_json_is_valid_after_edit():
    """Guards the deliverable's final step (this test only meaningful after
    settings.json has been repointed at the dispatcher; harmless no-op check
    of current validity otherwise)."""
    with open(os.path.expanduser("~/.claude/settings.json")) as f:
        json.load(f)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))


def _assert_subshelled(disp, command):
    assert disp["exit_code"] == 0, disp.get("block_msg")
    assert disp["final_command"].startswith("(\n") and disp["final_command"].endswith("\n)")
    assert command.split("&&")[0].split(";")[0].strip() in disp["final_command"]
    assert "did not persist" in (disp.get("additionalContext") or "")


def test_worktree_cd_persistent_is_subshelled(sandbox):
    command = "cd /repo/.claude/worktrees/codex-x && git log --oneline -3"
    disp = run_dispatcher({"tool_name": "Bash", "tool_input": {"command": command}},
                          dict(sandbox["env"]), sandbox["cwd"])
    _assert_subshelled(disp, command)
    assert "git -C /repo/.claude/worktrees/codex-x" in disp["additionalContext"]


def test_worktree_cd_note_is_sent_once_per_session_and_target(sandbox, tmp_path):
    """The rewrite happens every call; the note lands once per session and target."""
    env = dict(sandbox["env"], CLAUDE_HOOK_STATE_DIR=str(tmp_path))
    command = "cd /repo/.claude/worktrees/codex-x && git log --oneline -3"

    def call(session, cmd=command):
        return run_dispatcher({"tool_name": "Bash", "session_id": session,
                               "tool_input": {"command": cmd}}, env, sandbox["cwd"])

    _assert_subshelled(call("s1"), command)
    second = call("s1")
    assert second["final_command"].startswith("(\n"), second
    assert "did not persist" not in (second.get("additionalContext") or "")
    other = "cd /repo/.claude/worktrees/codex-y && git status"
    _assert_subshelled(call("s1", other), other)
    _assert_subshelled(call("s2"), command)
    state = tmp_path / "claude-worktree-cd-note-s1.json"
    state.write_text(json.dumps({"/repo/.claude/worktrees/codex-x": 0}))
    _assert_subshelled(call("s1"), command)


def test_subshell_rewrite_keeps_later_git_gates(sandbox):
    """A later gate must still see `git add -A` inside the wrapped command."""
    envelope = {"tool_name": "Bash",
                "tool_input": {"command": "cd /repo/.claude/worktrees/codex-x && git add -A"}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 2, disp


def test_subshell_rewrite_runs_with_heredoc_and_trailing_comment(tmp_path):
    """The wrapper must stay valid bash for heredocs and a trailing comment."""
    cmd = f"cd {tmp_path} && cat <<'EOF'\nhi\nEOF\npwd # where"
    out = subprocess.run(["bash", "-c", f"(\n{cmd}\n)"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.splitlines() == ["hi", str(tmp_path)]


def test_worktree_cd_in_subagent_passes(sandbox):
    """A subagent's cwd resets between Bash calls; blocking its cd prevents nothing."""
    envelope = {
        "tool_name": "Bash",
        "agent_id": "a1b2c3",
        "tool_input": {"command": "cd /repo/.claude/worktrees/codex-x && git log --oneline -3"},
    }
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0


@pytest.mark.parametrize(
    "command",
    [
        "cd /repo/.claude/cache/handoff/lanes-oc && ls",
        "cd /repo/.claude/cache && ls",
        'cd "/repo/.claude/cache/gates/qa-1" && cat kernel-rehearsal.log',
        "mkdir -p /repo/.claude/cache/x && cd /repo/.claude/cache/x && date; cd /repo",
        "cd ~/.cache/oc-lanes/a1-r3/genomics && git log --oneline -1",
        "cd /Users/a/.cache/oc-lanes/a1-r3/genomics && git status",
    ],
)
def test_cache_and_lane_clone_cd_persistent_is_subshelled(sandbox, command):
    """2026-10-22: five persistent cds into .claude/cache and ~/.cache/oc-lanes passed."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    _assert_subshelled(disp, command)


@pytest.mark.parametrize(
    "command",
    [
        "git -C /repo/.claude/worktrees/codex-x status --short",
        "(cd /repo/.claude/worktrees/codex-x && git status --short)",
        "(cd /repo/.claude/cache/handoff && ls)",
        "git -C ~/.cache/oc-lanes/a1-r3/genomics log --oneline -1",
        "cd /repo && ls .claude/cache/",
        "cd /repo/.claude/cachex && ls",
        "cd /repo/.cache/oc-lanesx && ls",
        "cd /repo && ls .claude/worktrees/",
        "W=/repo/.claude/worktrees/codex-x; ls $W/scripts | head -3",
        'S=/private/tmp/claude-501/scratch; mkdir -p "$S" && cd "$S" && ls',
        "export SP='/tmp/x y'; cd \"${SP}\"",
    ],
)
def test_worktree_paths_without_persistent_cd_pass(sandbox, command):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0


@pytest.mark.parametrize(
    "command",
    [
        "cd $WT && ls",
        'cd "$WT" && git status --short',
        "cd ${LANE}/scripts; uv run pytest -q",
        'cd "$HOME/$SUB" && ls',
        'cd "$(git rev-parse --show-toplevel)" && ls',
        'echo "(" && cd $WT',
        "W=/repo/.claude/worktrees/codex-x; cd $W && ls",
        'S=/tmp/ok; S="$(mktemp -d)"; cd "$S"',
        # 2026-10-21 review: shapes where the last textual NAME= is not the value the
        # shell uses; each passed under the first literal-vars version.
        "W=/repo/.claude/worktrees/a; (W=/tmp/x; ls); cd $W",
        "W=/repo/.claude/worktrees/a; W=/tmp/x true; cd $W",
        "W=/repo/.claude/worktrees/a; [ -d q ] || W=/tmp/x; cd $W",
        "W=/tmp/x; for W in /repo/.claude/worktrees/a; do :; done; cd $W",
        "W=/tmp/x; printf -v W %s /repo/.claude/worktrees/a; cd $W",
        "git commit -m 'set W=/tmp/x'; cd $W",
    ],
)
def test_persistent_cd_to_an_unreadable_target_is_subshelled(sandbox, command):
    """`cd $WT && …` passed the literal .claude/worktrees check: the variable hid the path."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    _assert_subshelled(disp, command)


@pytest.mark.parametrize(
    "command",
    [
        '(cd "$WT" && ls)',
        'git -C "$WT" status',
        'cd "$HOME/Projects/genomics" && git status --short',
        "cd ${HOME} && ls",
        "echo \"run: cd $WT\" >/dev/null",
        "cat >/dev/null <<'EOF'\ncd \"$ROOT\"\nEOF\nls",
    ],
)
def test_cd_that_cannot_persist_or_names_a_fixed_place_passes(sandbox, command):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0, disp.get("block_msg")


@pytest.mark.parametrize(
    "command",
    [
        "curl -sfL -o /dev/null https://raw.githubusercontent.com/x/y",
        'for f in a b; do curl -sfL -o "$(basename $f)" "https://raw.githubusercontent.com/x/$f"; done',
    ],
)
def test_a_url_containing_git_is_not_a_git_command(sandbox, command):
    """2026-09-29: a lane's githubusercontent fetch was refused as "names git". That refusal is
    Claude Code's own worktree-isolation check (`/git/i` on any non-simple command), not a gate
    here; this pins that every gate in this dispatcher matches git as a command, not letters."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0, disp.get("block_msg")


def test_a_real_git_command_next_to_it_still_blocks(sandbox):
    envelope = {"tool_name": "Bash", "tool_input": {"command": "git add -A"}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert "git add -A" in disp["block_msg"]


def test_timeout_around_modal_container_exec_passes_the_crawl_guard(sandbox):
    """`container exec` is a bounded stream the streaming guard requires a timeout on;
    the crawl guard must not refuse that same timeout (2026-09-02 contradiction)."""
    envelope = {
        "tool_name": "Bash",
        "tool_input": {
            "command": 'timeout 60 uv run python3 -m modal container exec ta-01ABC -- sh -c "cat /proc/loadavg"'
        },
    }
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0


@pytest.mark.parametrize(
    "command",
    [
        "gsutil -m rm -r gs://bucket/cache",
        "gsutil rm -R gs://bucket/prefix",
        "gsutil rm 'gs://bucket/prefix/**'",
        "gsutil rb gs://bucket",
        "gcloud storage rm --recursive gs://bucket/x",
        "gcloud storage buckets delete gs://bucket",
        "aws s3 rm s3://bucket/x --recursive",
        "aws s3 rb s3://bucket --force",
        "history -c 2>/dev/null; fc -ln -1 >/dev/null 2>&1; echo ok",
        "cd /tmp && bash -c 'gsutil -m rm -r gs://bucket/cache'",
        "ls | xargs gsutil -m rm -r",
    ],
)
def test_remote_delete_guard_blocks(sandbox, command):
    """Opus 5.5 System Card §6.3.1 shapes: hallucinated `history -c` and `gsutil -m rm -r`."""
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 2
    assert "`! <command>`" in disp["block_msg"]


@pytest.mark.parametrize(
    "command",
    [
        "gsutil ls gs://bucket",
        "gsutil rm gs://bucket/one-object.txt",
        "gsutil cp -r gs://bucket/x /tmp/x",
        "gcloud storage ls --recursive gs://bucket",
        "aws s3 ls s3://bucket --recursive",
        "modal volume rm genomics-data /results/old.bam",
        "history | tail -5",
        "rg -e 'gsutil -m rm -r' -e 'history -c' .",
        "echo 'gsutil -m rm -r gs://bucket'",
    ],
)
def test_remote_delete_guard_passes(sandbox, command):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}}
    disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
    assert disp["exit_code"] == 0


# ---------------------------------------------------------------------------
# git-history-guard (2026-09-23): history rewrites in a checkout shared with peers.
# Peer detection is forced through PEER_SESSION_COUNT_BIN, as for the stash guard.
# ---------------------------------------------------------------------------

sys.path.insert(0, HOOKS_DIR)
import pretool_git_history_guard as _ghg  # noqa: E402

_SIMPLE_COMMANDS = _DISPATCHER_NAMESPACE["_simple_commands"]

# session_id of a real Bash PreToolUse envelope recorded by pretool-universal-dispatch.py's
# opt-in probe (/tmp/claude-hook-envelope-probe.log, 2026-09-21), with that envelope's key
# set. The probe records names and ids only, so the non-identity values are placeholders.
# The same records list the hook process's CLAUDE* variables: CLAUDE_CODE_SESSION_ID is
# present and CLAUDE_SESSION_ID is not.
MINE = "adae2b38-fa63-4fd0-b727-08c73975b287"
PEER = "7d3f29c0-9e1b-4c2a-8f00-5a5a5a5a5a5a"
_RECORDED_BASH_ENVELOPE_KEYS = [
    "cwd", "effort", "hook_event_name", "permission_mode", "prompt_id", "scratchpad_dir",
    "session_id", "tool_input", "tool_name", "tool_use_id", "transcript_path",
]


def _history_env(sandbox, tmp_path, peers):
    env = dict(sandbox["env"])
    for name in ("CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
        env.pop(name, None)
    env["PEER_SESSION_COUNT_BIN"] = _fake_peer_bin(tmp_path, peers)
    return env


def _make_history(sandbox, owners):
    """One commit per owner (None = no Session-ID trailer); returns the shas, oldest first."""
    repo, env = sandbox["cwd"], sandbox["env"]
    for args in (["init", "-q"], ["config", "user.email", "t@t.co"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True)
    shas = []
    for n, owner in enumerate(owners):
        with open(os.path.join(repo, "f.txt"), "a") as f:
            f.write(f"line {n}\n")
        with open(os.path.join(repo, "g.txt"), "a") as f:
            f.write(f"line {n}\n")
        subprocess.run(["git", "add", "f.txt", "g.txt"], cwd=repo, env=env, check=True)
        message = ["-m", f"commit {n}"] + (["-m", f"Session-ID: {owner}"] if owner else [])
        subprocess.run(["git", "commit", "-q", *message], cwd=repo, env=env, check=True)
        shas.append(
            subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repo, env=env, capture_output=True, text=True, check=True
            ).stdout.strip()
        )
    return shas


def _run_history(sandbox, tmp_path, command, *, peers=1, session=MINE, cwd=None, env_extra=None):
    env = _history_env(sandbox, tmp_path, peers)
    env.update(env_extra or {})
    where = cwd or sandbox["cwd"]
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": where}
    if session:
        envelope["session_id"] = session
    return run_dispatcher(envelope, env, where)


_AMEND_FORMS = [
    "git commit --amend --no-edit",
    "git commit -a --amend",
    "git commit -am 'reword' --amend",
    "GIT_EDITOR=true git commit --amend",
]


@pytest.mark.parametrize("owners", [[PEER, MINE], [MINE, PEER], [MINE, None]], ids=["own", "foreign", "untagged"])
@pytest.mark.parametrize("command", _AMEND_FORMS)
def test_git_history_guard_blocks_every_amend_with_peers(sandbox, tmp_path, owners, command):
    """--amend commits the whole shared index, so HEAD ownership does not make it safe
    (arc-agi 2026-07-10: a self-amend swept two peer-staged rows)."""
    head = _make_history(sandbox, owners)[-1]
    disp = _run_history(sandbox, tmp_path, command)
    assert disp["exit_code"] == 2, disp
    msg = disp["block_msg"]
    assert "1 peer session(s) share this checkout" in msg
    assert "--amend commits the whole shared index and rewrites HEAD" in msg
    owner = f"session {owners[-1][:8]}" if owners[-1] else "no Session-ID"
    assert f"HEAD {head[:7]} ({owner})" in msg
    assert "make a follow-up commit instead" in msg


_FOREIGN_HEAD_BLOCKS = [
    "git reset --soft HEAD~1",
    "git reset --mixed HEAD~1",
    "git reset --keep HEAD~1",
    "git reset --merge HEAD~1",
    "git reset HEAD~1",
    "git reset -q {base}",
    "git reset",
    "git rebase -i HEAD~1",
    "git rebase --onto {base} HEAD~1",
    "timeout 30 git rebase -i HEAD~1",
    "git -C {repo} reset --soft HEAD~1",
    "cd {repo} && git reset --soft HEAD~1",
    'R={repo}; git -C "$R" reset --soft HEAD~1',
    "(cd {repo} && git reset --soft HEAD~1)",
]


@pytest.mark.parametrize("template", _FOREIGN_HEAD_BLOCKS)
def test_git_history_guard_blocks_rewrite_of_foreign_head(sandbox, tmp_path, template):
    base, head = _make_history(sandbox, [MINE, PEER])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    command = template.format(repo=sandbox["cwd"], base=base)
    cwd = str(elsewhere) if "{repo}" in template else None
    disp = _run_history(sandbox, tmp_path, command, cwd=cwd)
    assert disp["exit_code"] == 2, disp
    msg = disp["block_msg"]
    assert f"HEAD {head[:7]}" in msg
    assert f"session {PEER[:8]}" in msg
    assert "1 live peer session(s)" in msg
    assert "fix forward with a new commit" in msg.lower()


@pytest.mark.parametrize(
    "command",
    [
        "git commit --amend --no-edit",
        "git reset --soft HEAD~1",
        "git reset HEAD~1",
        "git reset",
        "git rebase -i HEAD~1",
        "git reset --hard",
    ],
)
def test_git_history_guard_solo_never_fires(sandbox, tmp_path, command):
    _make_history(sandbox, [MINE, PEER])
    disp = _run_history(sandbox, tmp_path, command, peers=0)
    assert disp["exit_code"] == 0, disp


@pytest.mark.parametrize(
    "command",
    ["git reset --soft HEAD~1", "git reset HEAD~1", "git reset", "git rebase -i HEAD~1"],
)
def test_git_history_guard_allows_own_head_with_peers(sandbox, tmp_path, command):
    _make_history(sandbox, [PEER, MINE])
    disp = _run_history(sandbox, tmp_path, command)
    assert disp["exit_code"] == 0, disp


def test_git_history_guard_blocks_head_without_trailer(sandbox, tmp_path):
    _, head = _make_history(sandbox, [MINE, None])
    disp = _run_history(sandbox, tmp_path, "git reset --soft HEAD~1")
    assert disp["exit_code"] == 2
    assert f"HEAD {head[:7]}" in disp["block_msg"]
    assert "no Session-ID" in disp["block_msg"]


def test_git_history_guard_checks_every_commit_the_reset_drops(sandbox, tmp_path):
    """HEAD is this session's, but HEAD~1 (also dropped by HEAD~2) is the peer's."""
    _, peer_commit, head = _make_history(sandbox, [MINE, PEER, MINE])
    disp = _run_history(sandbox, tmp_path, "git reset --soft HEAD~2")
    assert disp["exit_code"] == 2
    assert f"HEAD {head[:7]} is yours" in disp["block_msg"]
    assert f"{peer_commit[:7]} in the rewritten range" in disp["block_msg"]


@pytest.mark.parametrize(
    "command",
    [
        "git reset -- f.txt",
        "git reset HEAD -- f.txt",
        "git reset f.txt g.txt",
        "git reset f.txt",
        "git reset -q -- f.txt g.txt",
        "git reset -p",
        "git reset --pathspec-from-file=paths.txt",
    ],
)
def test_git_history_guard_allows_path_scoped_reset(sandbox, tmp_path, command):
    _make_history(sandbox, [MINE, PEER])
    disp = _run_history(sandbox, tmp_path, command)
    assert disp["exit_code"] == 0, disp


@pytest.mark.parametrize(
    "command",
    [
        "git rebase --continue",
        "git rebase --abort",
        "git rebase --skip",
        "git rebase --quit",
        "git rebase --edit-todo",
        "git rebase --show-current-patch",
    ],
)
def test_git_history_guard_allows_rebase_controls(sandbox, tmp_path, command):
    _make_history(sandbox, [MINE, PEER])
    disp = _run_history(sandbox, tmp_path, command)
    assert disp["exit_code"] == 0, disp


@pytest.mark.parametrize(
    "template",
    ["git reset --hard", "git reset --hard HEAD", "git reset -q --hard HEAD~1", "W={repo}; git -C $W reset --hard HEAD"],
)
def test_git_history_guard_blocks_reset_hard_even_on_own_head(sandbox, tmp_path, template):
    _, head = _make_history(sandbox, [PEER, MINE])
    disp = _run_history(sandbox, tmp_path, template.format(repo=sandbox["cwd"]))
    assert disp["exit_code"] == 2, disp
    msg = disp["block_msg"]
    assert "discards every uncommitted change" in msg
    assert f"HEAD is {head[:7]} (session {MINE[:8]})" in msg
    assert "1 live peer session(s)" in msg
    assert "fix forward with a new commit" in msg


def test_git_history_guard_reads_identity_from_recorded_envelope(sandbox, tmp_path):
    """Envelope with the recorded key set; hook env as recorded: CLAUDE_CODE_SESSION_ID only."""
    _make_history(sandbox, [PEER, MINE])
    env = _history_env(sandbox, tmp_path, 1)
    env["CLAUDE_CODE_SESSION_ID"] = MINE
    envelope = {key: f"<{key}>" for key in _RECORDED_BASH_ENVELOPE_KEYS}
    envelope.update(
        tool_name="Bash",
        tool_input={"command": "git reset --soft HEAD~1"},
        cwd=sandbox["cwd"],
        session_id=MINE,
        hook_event_name="PreToolUse",
    )
    assert sorted(envelope) == _RECORDED_BASH_ENVELOPE_KEYS
    assert "CLAUDE_SESSION_ID" not in env
    assert run_dispatcher(envelope, env, sandbox["cwd"])["exit_code"] == 0
    subprocess.run(
        ["git", "commit", "-q", "--allow-empty", "-m", "peer", "-m", f"Session-ID: {PEER}"],
        cwd=sandbox["cwd"], env=sandbox["env"], check=True,
    )
    assert run_dispatcher(envelope, env, sandbox["cwd"])["exit_code"] == 2


def test_git_history_guard_accepts_codex_thread_id(sandbox, tmp_path):
    _make_history(sandbox, [PEER, MINE])
    disp = _run_history(
        sandbox, tmp_path, "git reset --soft HEAD~1", session=None, env_extra={"CODEX_THREAD_ID": MINE}
    )
    assert disp["exit_code"] == 0, disp


def test_git_history_guard_without_any_identity_cannot_claim_head(sandbox, tmp_path):
    _make_history(sandbox, [PEER, MINE])
    disp = _run_history(sandbox, tmp_path, "git reset --soft HEAD~1", session=None)
    assert disp["exit_code"] == 2


@pytest.mark.parametrize(
    "command",
    [
        'git -C "$NOT_SET_ANYWHERE" reset --soft HEAD~1',
        "echo 'git reset --soft HEAD~1' > notes.txt",
        "cat > notes.md <<'EOF'\ngit reset --hard HEAD\nEOF",
        "git log --grep 'git reset --soft' -1 --format=%h",
    ],
)
def test_git_history_guard_fails_open_or_ignores_data(sandbox, tmp_path, command):
    _make_history(sandbox, [MINE, PEER])
    disp = _run_history(sandbox, tmp_path, command)
    assert disp["exit_code"] == 0, disp


def test_git_history_guard_fails_open_when_peer_detector_breaks(sandbox, tmp_path):
    _make_history(sandbox, [MINE, PEER])
    env = _history_env(sandbox, tmp_path, 1)
    env["PEER_SESSION_COUNT_BIN"] = str(tmp_path / "missing-peer-bin")
    envelope = {
        "tool_name": "Bash",
        "tool_input": {"command": "git reset --soft HEAD~1"},
        "cwd": sandbox["cwd"],
        "session_id": MINE,
    }
    assert run_dispatcher(envelope, env, sandbox["cwd"])["exit_code"] == 0


def test_git_history_guard_fails_open_outside_a_repo(sandbox, tmp_path):
    disp = _run_history(sandbox, tmp_path, "git reset --soft HEAD~1")
    assert disp["exit_code"] == 0


def test_git_history_guard_logs_block_and_exposure_rows(sandbox, tmp_path):
    _make_history(sandbox, [PEER, MINE])
    assert _run_history(sandbox, tmp_path, "git reset --soft HEAD~1")["exit_code"] == 0
    assert _run_history(sandbox, tmp_path, "git reset --hard")["exit_code"] == 2
    rows = [r for r in _read_trigger_log(sandbox) if r.get("hook") == "git-history-guard"]
    assert [r["action"] for r in rows] == ["exposure-clean", "block"]
    assert all(r.get("cmd_tok") == "git" and "cmd" not in r for r in rows)
    assert "peers=1" in rows[0]["detail"] and "mode=hard" in rows[1]["detail"]


def _ops(command, base="/base", environ=None):
    return _ghg.find_ops(_SIMPLE_COMMANDS(command), base, environ or {"HOME": "/home/u"})


@pytest.mark.parametrize(
    "command",
    [
        "git commit --amen --no-edit",
        "git -c core.editor=true commit --amend",
        "command git commit -q --amend",
        "if git commit --amend --no-edit; then echo ok; fi",
        "git commit --amend -m -h",  # `-h` is the message here, not a help request
        "setsid git commit --amend --no-edit",  # wrappers the shared prefix splitter strips
        "stdbuf -oL git commit --amend --no-edit",
        "doas -u alien git commit --amend",
    ],
)
def test_git_history_parse_finds_amend(command):
    assert [op.verb for op in _ops(command)] == ["amend"]


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m --amend",
        "git commit --fixup=amend:HEAD",
        "git commit --amend --no-amend",
        "git commit -m x -- --amend",
        "echo 'git commit --amend'",
        "command -v git && echo 'git reset --hard'",
        "git reset HEAD -- a.py",
        "git reset a.py b.py",
        "git rebase --continue",
        # usage requests (seen in the 2026-09-23 agentlogs replay): git rewrites nothing
        "git rebase -h",
        "git reset -h",
        "git reset --help",
        "git commit --amend -h",
    ],
)
def test_git_history_parse_ignores_non_rewrites(command):
    assert _ops(command) == []


def test_git_history_parse_resolves_directories():
    (op,) = _ops("W=/x/wt; git -C $W reset --hard main")
    assert (op.target_dir, op.reset_mode, op.rev) == ("/x/wt", "hard", "main")
    (op,) = _ops("cd /a && git -C b reset --soft HEAD~1")
    assert op.target_dir == "/a/b"
    (op,) = _ops("(cd /a && git status); git reset --soft HEAD~1")
    assert op.target_dir == "/base"
    (op,) = _ops("cd ~/proj && git rebase -i HEAD~2")
    assert op.target_dir == "/home/u/proj"
    (op,) = _ops('git -C "$UNSET" reset --soft HEAD~1')
    assert op.target_dir is None


def test_git_history_parse_reset_and_rebase_targets():
    (op,) = _ops("git reset HEAD~1 --")
    assert op.rev == "HEAD~1" and not op.needs_disambiguation
    (op,) = _ops("git reset abc123")
    assert op.rev == "abc123" and op.needs_disambiguation
    (op,) = _ops('git reset --hard "$(git rev-parse main)"')
    assert op.rev is _ghg.UNKNOWN and op.reset_mode == "hard"
    (op,) = _ops("git rebase -x 'make test' HEAD~3")
    assert op.rev == "HEAD~3"
    (op,) = _ops("git rebase --onto main topic~2")
    assert op.rev == "topic~2"
    (op,) = _ops("git rebase")
    assert op.rev == "@{upstream}"


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Fast-path guards (2026-11-27): read-only git commands skip subprocess spawns.
# ---------------------------------------------------------------------------


def test_git_readonly_fastpaths_skip_subprocesses(git_sandbox, monkeypatch):
    """Read-only git commands (status/diff/log) must not spawn stale-lock,
    multiagent-commit-guard, or destructive-git-ref subprocesses when no lock exists."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("bd_fastpath", DISPATCHER)
    bd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bd)

    called = []
    monkeypatch.setattr(bd, "_run_git_stale_lock", lambda raw: called.append("stale"))
    monkeypatch.setattr(
        bd,
        "_run_multiagent_commit_guard",
        lambda raw: (called.append("commit"), bd.GateResult(0, "", ""))[1],
    )
    monkeypatch.setattr(
        bd,
        "_run_destructive_git_ref",
        lambda raw: (called.append("destruct"), bd.GateResult(0, "", ""))[1],
    )

    raw = json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": git_sandbox["cwd"]}
    )
    for command in ("git status", "git log --grep restore", "git diff -- restore.py",
                    "git restore --staged a.py"):
        raw = json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": git_sandbox["cwd"]}
        )
        bd.gate_git_stale_lock(raw)
        bd.gate_multiagent_commit_guard(raw)
        bd.gate_destructive_git_ref(raw)
        assert called == [], command

    # Positive controls: a real lock triggers stale-lock; commit triggers multiagent;
    # reset triggers destructive-git-ref.
    lock = os.path.join(git_sandbox["cwd"], ".git", "index.lock")
    open(lock, "w").close()
    try:
        bd.gate_git_stale_lock(raw)
    finally:
        if os.path.exists(lock):
            os.remove(lock)
    bd.gate_multiagent_commit_guard(
        json.dumps(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "git commit -m hi -- a.py"},
                "cwd": git_sandbox["cwd"],
            }
        )
    )
    bd.gate_destructive_git_ref(
        json.dumps(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "git reset --hard HEAD~1"},
                "cwd": git_sandbox["cwd"],
            }
        )
    )
    assert called == ["stale", "commit", "destruct"]



# --- log-only switch (hook_log_only.py) ------------------------------------

def _log_only_env(sandbox, names):
    from datetime import datetime, timedelta, timezone
    p = os.path.join(sandbox["home"], ".claude", "hook-log-only.json")
    exp = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    with open(p, "w") as f:
        json.dump({n: exp for n in names}, f)
    env = dict(sandbox["env"])
    env["HOOK_LOG_ONLY_FILE"] = p
    env["HOOK_TRIGGER_LOG"] = os.path.join(sandbox["home"], "triggers.jsonl")
    return env


def _trigger_rows(env):
    try:
        with open(env["HOOK_TRIGGER_LOG"]) as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


def test_log_only_mutate_gate_leaves_command_and_logs(sandbox):
    env = _log_only_env(sandbox, ["uv-python-guard"])
    env_ = {"tool_name": "Bash", "tool_input": {"command": "python3 foo.py"}, "cwd": sandbox["cwd"]}
    disp = run_dispatcher(env_, env, sandbox["cwd"])
    assert disp["exit_code"] == 0
    assert disp["final_command"] == "python3 foo.py"
    rows = _trigger_rows(env)
    assert any(r.get("hook") == "dispatch:uv-python-guard" and r.get("action") == "log-only" for r in rows), rows


def test_without_log_only_entry_mutate_gate_rewrites(sandbox):
    env = _log_only_env(sandbox, [])
    env_ = {"tool_name": "Bash", "tool_input": {"command": "python3 foo.py"}, "cwd": sandbox["cwd"]}
    disp = run_dispatcher(env_, env, sandbox["cwd"])
    assert disp["final_command"] == "uv run python3 foo.py"
    assert not any(r.get("action") == "log-only" for r in _trigger_rows(env))


def test_log_only_never_disables_a_block(sandbox):
    env = _log_only_env(sandbox, ["uv-python-guard"])
    env_ = {"tool_name": "Bash", "tool_input": {"command": "uvx python3 -c 'import duckdb'"}, "cwd": sandbox["cwd"]}
    disp = run_dispatcher(env_, env, sandbox["cwd"])
    assert disp["exit_code"] == 2


# ---------------------------------------------------------------------------
# Auto-mode (permission_mode == "auto") no-updatedInput contract (I79)
# ---------------------------------------------------------------------------

UV_PYTHON_GUARD = os.path.join(HOOKS_DIR, "pretool-uv-python-guard.py")
EMB_PROJECT_GUARD = os.path.join(HOOKS_DIR, "pretool-emb-project-guard.py")


def _run_hook_raw(script: str, envelope: dict, env: dict, cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["python3", script],
        input=json.dumps(envelope),
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
        cwd=cwd,
        check=False,
    )


def _auto_bash(command: str, cwd: str, **extra) -> dict:
    env_obj = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": cwd,
        "permission_mode": "auto",
    }
    env_obj.update(extra)
    return env_obj


_RERUN_MARKER = "Rerun with this exact command:\n"


def _extract_rewritten_cmd(proc: subprocess.CompletedProcess) -> str:
    assert proc.returncode == 2, (proc.returncode, proc.stdout, proc.stderr)
    assert proc.stdout == "", repr(proc.stdout)
    assert _RERUN_MARKER in proc.stderr, proc.stderr
    return proc.stderr.split(_RERUN_MARKER, 1)[1].rstrip("\n")


def test_uv_python_guard_standalone_auto_mode_exits_2_with_exact_rewrite(sandbox):
    """I79: standalone uv-python-guard must exit 2 (never updatedInput) in auto mode."""
    cmd = "cd . && python3 -c 'import sys'"
    want = "cd . && uv run python3 -c 'import sys'"
    proc = _run_hook_raw(UV_PYTHON_GUARD, _auto_bash(cmd, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    extracted = _extract_rewritten_cmd(proc)
    assert extracted == want, repr(extracted)
    # Idempotence: rerunning the exact extracted command passes cleanly in auto mode.
    rerun = _run_hook_raw(UV_PYTHON_GUARD, _auto_bash(extracted, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout == "", repr(rerun.stdout)


def test_emb_project_guard_standalone_auto_mode_exits_2_with_exact_rewrite(sandbox):
    """I79: standalone emb-project-guard must exit 2 (never updatedInput) in auto mode."""
    emb_py = os.path.join(sandbox["home"], ".local", "share", "uv", "tools", "emb", "bin", "python")
    emb_bin = os.path.join(sandbox["home"], ".local", "bin", "emb")
    cases = [
        ("uv run python3 scripts/blindspot_miner.py --days 7", f"{emb_py} scripts/blindspot_miner.py --days 7"),
        ("uv run --project /Users/alien/Projects/emb emb search idx 'q'", f"{emb_bin} search idx 'q'"),
    ]
    for cmd, want in cases:
        proc = _run_hook_raw(EMB_PROJECT_GUARD, _auto_bash(cmd, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
        extracted = _extract_rewritten_cmd(proc)
        assert extracted == want, (cmd, repr(extracted))
        rerun = _run_hook_raw(EMB_PROJECT_GUARD, _auto_bash(extracted, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
        assert rerun.returncode == 0, (want, rerun.stderr)
        assert rerun.stdout == "", repr(rerun.stdout)


def test_dispatcher_auto_mode_uv_python_exits_2_and_is_idempotent(sandbox):
    """I79: dispatcher converts uv-python-guard mutation to exit 2 in auto mode."""
    cmd = "python3 foo.py"
    want = "uv run python3 foo.py"
    proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    extracted = _extract_rewritten_cmd(proc)
    assert extracted == want, repr(extracted)
    rows = _read_trigger_log(sandbox)
    assert any(r.get("hook") == "dispatch:uv-python-guard" and r.get("action") == "block" for r in rows), rows
    rerun = _run_hook_raw(DISPATCHER, _auto_bash(extracted, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout == "", repr(rerun.stdout)


def test_dispatcher_auto_mode_worktree_cd_exits_2_without_throttling(sandbox, tmp_path):
    """I79: worktree-cd-guard exits 2 with exact subshell command on every auto-mode call."""
    env = dict(sandbox["env"], CLAUDE_HOOK_STATE_DIR=str(tmp_path))
    cmd = "cd /repo/.claude/worktrees/codex-x && git log --oneline -3"
    want = f"(\n{cmd}\n)"
    extracted = ""
    for _ in range(2):
        proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"], session_id="s-auto"), env, sandbox["cwd"])
        extracted = _extract_rewritten_cmd(proc)
        assert extracted == want, repr(extracted)
        assert "worktree-cd-guard" in proc.stderr, proc.stderr
    # Auto-mode exit 2 must not consume the non-auto note throttle.
    non_auto = run_dispatcher(
        {"tool_name": "Bash", "session_id": "s-auto", "tool_input": {"command": cmd}, "cwd": sandbox["cwd"]},
        env,
        sandbox["cwd"],
    )
    _assert_subshelled(non_auto, cmd)
    # Idempotence: rerunning the exact wrapped command passes in auto mode.
    rerun = _run_hook_raw(DISPATCHER, _auto_bash(extracted, sandbox["cwd"], session_id="s-auto"), env, sandbox["cwd"])
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout == "", repr(rerun.stdout)


def test_dispatcher_auto_mode_chains_uv_and_emb_in_one_block(sandbox):
    """I79: dispatcher chains uv-python-guard -> emb-project-guard before exiting 2 once."""
    emb_py = os.path.join(sandbox["home"], ".local", "share", "uv", "tools", "emb", "bin", "python")
    cmd = "python3 scripts/blindspot_miner.py --days 7"
    want = f"{emb_py} scripts/blindspot_miner.py --days 7"
    proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    extracted = _extract_rewritten_cmd(proc)
    assert extracted == want, repr(extracted)
    rerun = _run_hook_raw(DISPATCHER, _auto_bash(extracted, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout == "", repr(rerun.stdout)


def test_dispatcher_auto_mode_runs_downstream_hard_blockers_after_rewrite(sandbox):
    """Chained rewrite (uv-python-guard / worktree-cd-guard) must still hit downstream hard blockers."""
    py_remote = _run_hook_raw(
        DISPATCHER,
        _auto_bash("python3 script.py && gsutil -m rm -r gs://bucket/x", sandbox["cwd"]),
        sandbox["env"],
        sandbox["cwd"],
    )
    assert py_remote.returncode == 2
    assert py_remote.stdout == "", repr(py_remote.stdout)
    assert "`! <command>`" in py_remote.stderr
    assert "Rerun with this exact command:" not in py_remote.stderr

    remote = _run_hook_raw(
        DISPATCHER,
        _auto_bash("cd /repo/.claude/worktrees/codex-x && gsutil -m rm -r gs://bucket/x", sandbox["cwd"]),
        sandbox["env"],
        sandbox["cwd"],
    )
    assert remote.returncode == 2
    assert remote.stdout == "", repr(remote.stdout)
    assert "`! <command>`" in remote.stderr
    assert "Rerun with this exact command:" not in remote.stderr


def test_retired_genomics_pythonpath_guard_no_longer_blocks(sandbox):
    """pretool-genomics-pythonpath-guard.py retired alongside ~/Projects/genomics."""
    disp = run_dispatcher(
        {
            "tool_name": "Bash",
            "tool_input": {"command": 'uv run python3 -c "from pipeline_stages import STAGES"'},
            "cwd": "/Users/alien/Projects/genomics",
        },
        sandbox["env"],
        sandbox["cwd"],
    )
    assert disp["exit_code"] == 0, disp


@pytest.mark.parametrize("mode", [None, "default", "acceptEdits", "bypassPermissions", "plan"])
def test_non_auto_permission_modes_preserve_updated_input_and_ignore_env(sandbox, mode):
    """Permission authority comes strictly from payload JSON, never environment variables."""
    env = dict(sandbox["env"], LANE_AUTO_MODE="1", CLAUDE_PERMISSION_MODE="auto", PERMISSION_MODE="auto")
    envelope = {"tool_name": "Bash", "tool_input": {"command": "python3 foo.py"}, "cwd": sandbox["cwd"]}
    if mode is not None:
        envelope["permission_mode"] = mode
    for script in (UV_PYTHON_GUARD, DISPATCHER):
        proc = _run_hook_raw(script, envelope, env, sandbox["cwd"])
        assert proc.returncode == 0, (script, mode, proc.stderr)
        hso = json.loads(proc.stdout)["hookSpecificOutput"]
        assert hso["updatedInput"]["command"] == "uv run python3 foo.py"


def test_dispatcher_auto_mode_advisory_only_still_passes_without_updated_input(sandbox, tmp_path):
    """Non-mutating advisories (additionalContext only) must still pass in auto mode."""
    env = dict(sandbox["env"], PEER_SESSION_COUNT_BIN=_fake_peer_bin(tmp_path, 0))
    proc = _run_hook_raw(DISPATCHER, _auto_bash("git stash", sandbox["cwd"]), env, sandbox["cwd"])
    assert proc.returncode == 0, proc.stderr
    hso = json.loads(proc.stdout)["hookSpecificOutput"]
    assert "updatedInput" not in hso
    assert "no peer detected" in hso["additionalContext"]


def test_dispatcher_auto_mode_preserves_non_mutating_advisories_on_exit_2(sandbox, tmp_path):
    """A passing advisory emitted alongside a blocked rewrite must not be dropped from stderr."""
    env = dict(sandbox["env"], PEER_SESSION_COUNT_BIN=_fake_peer_bin(tmp_path, 0))
    cmd = "python3 foo.py && git stash"
    want = "uv run python3 foo.py && git stash"
    proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"]), env, sandbox["cwd"])
    extracted = _extract_rewritten_cmd(proc)
    assert extracted == want, repr(extracted)
    assert "no peer detected" in proc.stderr, proc.stderr


def test_dispatcher_auto_mode_honors_log_only_for_mutators(sandbox):
    """An operator log-only override still silences a mutator in auto mode."""
    env = _log_only_env(sandbox, ["uv-python-guard", "worktree-cd-guard"])
    for cmd in ("python3 foo.py", "cd /repo/.claude/worktrees/codex-x && git status"):
        proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"]), env, sandbox["cwd"])
        assert proc.returncode == 0, (cmd, proc.stderr)
        assert proc.stdout == "", repr(proc.stdout)
    rows = _trigger_rows(env)
    assert any(r.get("hook") == "dispatch:uv-python-guard" and r.get("action") == "log-only" for r in rows), rows
    assert any(r.get("hook") == "dispatch:worktree-cd-guard" and r.get("action") == "log-only" for r in rows), rows
    assert not any(r.get("hook") == "worktree-cd-guard" and r.get("action") == "block" for r in rows), rows


def test_dispatcher_auto_mode_preserves_multiline_heredoc_rewrite(sandbox):
    """Multiline heredoc rewrite must preserve newlines verbatim on stderr and pass on rerun."""
    cmd = "python3 - <<'PY'\nprint(1)\nPY"
    want = "uv run python3 - <<'PY'\nprint(1)\nPY"
    proc = _run_hook_raw(DISPATCHER, _auto_bash(cmd, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    extracted = _extract_rewritten_cmd(proc)
    assert extracted == want, repr(extracted)
    rerun = _run_hook_raw(DISPATCHER, _auto_bash(extracted, sandbox["cwd"]), sandbox["env"], sandbox["cwd"])
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout == "", repr(rerun.stdout)


def test_git_add_all_guard_gives_exact_copy_pasteable_fix(sandbox):
    """Sharpened block message breaks the 19/19 retry loop with exact non-interactive commands."""
    for bad in ("git add -A", "git add .", "git add --all"):
        envelope = {"tool_name": "Bash", "tool_input": {"command": bad}}
        disp = run_dispatcher(envelope, dict(sandbox["env"]), sandbox["cwd"])
        assert disp["exit_code"] == 2, (bad, disp)
        assert 'git commit -m "[scope] Imperative change" -- <path1> <path2>' in disp["block_msg"]
        assert "git add <path1> <path2>" in disp["block_msg"]
        assert "git add -p" not in disp["block_msg"]
    # Negative control: explicit path staging passes
    good = {"tool_name": "Bash", "tool_input": {"command": "git add foo.py bar.py"}}
    disp_ok = run_dispatcher(good, dict(sandbox["env"]), sandbox["cwd"])
    assert disp_ok["exit_code"] == 0


def test_uv_python_guard_agy_resource_guard_newline_env_and_bash_c(sandbox, tmp_path):
    """Closes agy resource-guard newline prepend, env-var prefix, bgrun/bash -c, and subproject PYTHONPATH."""
    cases = [
        (
            "export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1\npython3 -c 'import numpy'",
            "export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1\nuv run python3 -c 'import numpy'",
        ),
        (
            "FOO=1 python3 script.py",
            "FOO=1 uv run python3 script.py",
        ),
        (
            "uv run ruff check a.py && python3 b.py",
            "uv run ruff check a.py && uv run python3 b.py",
        ),
        (
            'bgrun j1 -- bash -c "cd /tmp && python3 foo.py"',
            'bgrun j1 -- bash -c "cd /tmp && uv run python3 foo.py"',
        ),
    ]
    for raw_cmd, want in cases:
        disp = run_dispatcher({"tool_name": "Bash", "tool_input": {"command": raw_cmd}}, dict(sandbox["env"]), sandbox["cwd"])
        assert disp["exit_code"] == 0, (raw_cmd, disp)
        assert disp["final_command"] == want, (raw_cmd, disp)

    # Subproject PYTHONPATH resolution when root lacks pyproject.toml (e.g. arena/bots)
    repo = tmp_path / "arena_like"
    sub = repo / "bots"
    (sub / ".venv").mkdir(parents=True)
    (sub / "pyproject.toml").write_text("[project]\nname='bots'\nversion='0.1.0'\n")
    disp_sub = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": "PYTHONPATH=bots uv run python3 analyze.py"}, "cwd": str(repo)},
        dict(sandbox["env"]),
        str(repo),
    )
    assert disp_sub["exit_code"] == 0
    assert disp_sub["final_command"] == "PYTHONPATH=bots uv run --project bots python3 analyze.py"

    # Negative control: --no-project is respected and not rewritten
    disp_np = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": "PYTHONPATH=bots uv run --no-project python3 analyze.py"}, "cwd": str(repo)},
        dict(sandbox["env"]),
        str(repo),
    )
    assert disp_np["exit_code"] == 0
    assert disp_np["final_command"] == "PYTHONPATH=bots uv run --no-project python3 analyze.py"


def test_harness_arg_skips_worktree_cd_guard_on_agy_and_codex(sandbox, tmp_path):
    """Explicit --harness agy|codex skips worktree-cd-guard while claude default still wraps."""
    cmd = "cd /Users/alien/Projects/arena/.claude/worktrees/wt1 && git status"
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": sandbox["cwd"]})

    # Claude (default): wraps in subshell
    p_claude = subprocess.run(
        [sys.executable, str(DISPATCHER)],
        input=payload,
        text=True,
        capture_output=True,
        env=sandbox["env"],
        cwd=sandbox["cwd"],
    )
    assert p_claude.returncode == 0
    assert "updatedInput" in p_claude.stdout

    # agy & codex: skipped via explicit --harness arg (cannot leak via env)
    for harness in ("agy", "codex"):
        p_h = subprocess.run(
            [sys.executable, str(DISPATCHER), "--harness", harness],
            input=payload,
            text=True,
            capture_output=True,
            env=sandbox["env"],
            cwd=sandbox["cwd"],
        )
        assert p_h.returncode == 0, (harness, p_h.stderr)
        assert "updatedInput" not in p_h.stdout, (harness, p_h.stdout)


def test_uv_python_guard_parent_walk_skips_non_pyproject_dirs(sandbox, tmp_path):
    """Bare python3 passes outside any pyproject.toml tree, and still rewrites inside subdirs."""
    plain = tmp_path / "plain_dir"
    plain.mkdir()
    d_plain = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": "python3 -c 'import json; print(1)'"}, "cwd": str(plain)},
        dict(sandbox["env"]),
        str(plain),
    )
    assert d_plain["exit_code"] == 0
    assert d_plain["final_command"] == "python3 -c 'import json; print(1)'"

    proj = tmp_path / "py_proj"
    sub = proj / "scripts"
    sub.mkdir(parents=True)
    (proj / "pyproject.toml").write_text("[project]\nname='p'\nversion='0.1.0'\n")
    d_sub = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": "python3 foo.py"}, "cwd": str(sub)},
        dict(sandbox["env"]),
        str(sub),
    )
    assert d_sub["exit_code"] == 0
    assert d_sub["final_command"] == "uv run python3 foo.py"


def test_modal_gates_share_ast_classifier_and_resolve_shell_vars(sandbox, tmp_path):
    """All 3 Modal gates in pretool-bash-dispatch.py consume ml_diag_gate.extract_modal_operations,
    resolving inline shell vars + AST GPU constants instead of naive regex/split parsing."""
    s1 = tmp_path / "s1"
    s1.mkdir()

    # 1. modal-cost-guard blocks GPU_TYPE="L4" + .starmap() without max_containers behind $S1/!
    bad_cost = s1 / "bad_cost.py"
    bad_cost.write_text(
        'import modal\napp = modal.App("bc")\nGPU_TYPE = "L4"\n'
        "@app.function(gpu=GPU_TYPE, timeout=3600)\n"
        "def f(x): return x\n"
        "def main(): list(f.starmap([(1,)]))\n",
        encoding="utf-8",
    )
    d_cost = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": f'S1="{s1}" && modal run --detach "$S1/bad_cost.py"'}, "cwd": str(tmp_path)},
        dict(sandbox["env"]),
        str(tmp_path),
    )
    assert d_cost["exit_code"] == 2
    assert "max_containers" in d_cost["block_msg"]

    # 2. modal-run-guard blocks nonpreemptible=True + gpu=GPU_TYPE behind $S1/!
    bad_np = s1 / "bad_np.py"
    bad_np.write_text(
        'import modal\napp = modal.App("bnp")\nGPU_TYPE = "L4"\n'
        "@app.function(gpu=GPU_TYPE, timeout=3600, nonpreemptible=True)\n"
        "def f(): return 1\n",
        encoding="utf-8",
    )
    d_np = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": f'S1="{s1}" && modal run --detach "$S1/bad_np.py"'}, "cwd": str(tmp_path)},
        dict(sandbox["env"]),
        str(tmp_path),
    )
    assert d_np["exit_code"] == 2
    assert "nonpreemptible" in d_np["block_msg"]

    # 3. Negative control: CPU-only gpu=None with .map() and nonpreemptible=True passes cleanly with 0 warnings!
    cpu_ok = s1 / "cpu_ok.py"
    cpu_ok.write_text(
        'import modal\napp = modal.App("ok")\n'
        "@app.function(gpu=None, nonpreemptible=True)\n"
        "def f(x): return x\n"
        "def main(): list(f.map([1, 2]))\n",
        encoding="utf-8",
    )
    d_ok = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": f'S1="{s1}" && modal run --detach "$S1/cpu_ok.py"'}, "cwd": str(tmp_path)},
        dict(sandbox["env"]),
        str(tmp_path),
    )
    assert d_ok["exit_code"] == 0
    assert not d_ok.get("additionalContext")

    # 4. modal-script-audit warns on capture_output=True + subprocess.run(timeout=) behind $S1/ --detach!
    audit_py = s1 / "audit_s1.py"
    audit_py.write_text(
        'import subprocess, modal\napp = modal.App("aud")\n'
        "@app.function(gpu=None, timeout=600)\n"
        "def f():\n"
        "    subprocess.run(['echo', 'hi'], capture_output=True, timeout=30)\n",
        encoding="utf-8",
    )
    d_aud = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": f'S1="{s1}" && modal run --detach "$S1/audit_s1.py"'}, "cwd": str(tmp_path)},
        dict(sandbox["env"]),
        str(tmp_path),
    )
    assert d_aud["exit_code"] == 0
    ctx = d_aud.get("additionalContext") or ""
    assert "capture_output=True" in ctx
    assert "subprocess.run(timeout=)" in ctx


# ---------------------------------------------------------------------------
# Working-tree discards beside a live peer (multiagent-commit-guard)
# ---------------------------------------------------------------------------


def _seeded_repo(path, env):
    path.mkdir()
    for args in (
        ["init", "-q"],
        ["config", "user.email", "t@t.co"],
        ["config", "user.name", "t"],
    ):
        subprocess.run(["git", *args], cwd=path, env=env, check=True)
    (path / "a.txt").write_text("base\n")
    subprocess.run(["git", "add", "a.txt"], cwd=path, env=env, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=path, env=env, check=True)
    return path


@pytest.fixture
def peer_repos(sandbox, tmp_path):
    """`shared` holds one live peer; its clone and its linked worktree hold none."""
    env = sandbox["env"]
    shared = _seeded_repo(tmp_path / "shared", env)
    clone, linked = tmp_path / "clone", tmp_path / "linked"
    subprocess.run(["git", "clone", "-q", str(shared), str(clone)], env=env, check=True)
    subprocess.run(
        ["git", "worktree", "add", "-q", "--detach", str(linked)], cwd=shared, env=env, check=True
    )
    fake = tmp_path / "peers.sh"
    fake.write_text(
        '#!/bin/sh\ncase "$(cd "$1" && pwd -P)" in\n'
        f'"{os.path.realpath(shared)}"|"{os.path.realpath(linked)}") echo 1 ;;\n*) echo 0 ;;\nesac\n'
    )
    fake.chmod(0o755)
    return {**sandbox, "env": {**env, "PEER_SESSION_COUNT_BIN": str(fake)},
            "shared": str(shared), "clone": str(clone), "linked": str(linked)}


def _exit_in(sb, command, cwd):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
    return run_dispatcher(envelope, sb["env"], cwd)["exit_code"]


@pytest.mark.parametrize("discard", [
    "git checkout -- a.txt",
    "git restore a.txt",
    "git restore --staged --worktree a.txt",
    "git restore -SW a.txt",
    "git restore --source=HEAD a.txt",
])
def test_discard_beside_a_peer_blocks_wherever_it_is_launched_from(peer_repos, discard):
    sb = peer_repos
    shared, clone = sb["shared"], sb["clone"]
    assert _exit_in(sb, discard, shared) == 2
    assert _exit_in(sb, f"cd {shared} && {discard}", clone) == 2
    assert _exit_in(sb, f"cd {shared}\n{discard}", clone) == 2
    assert _exit_in(sb, discard.replace("git ", f"git -C {shared} ", 1), clone) == 2
    assert _exit_in(sb, f"cd .. && cd shared && {discard}", clone) == 2
    assert _exit_in(sb, f"bash -c 'cd {shared} && {discard}'", clone) == 2


@pytest.mark.parametrize("discard", ["git checkout -- a.txt", "git restore a.txt"])
def test_discard_without_a_peer_in_that_checkout_passes(peer_repos, discard):
    sb = peer_repos
    shared = sb["shared"]
    for target in (sb["clone"], sb["linked"]):
        assert _exit_in(sb, discard, target) == 0
        assert _exit_in(sb, f"cd {target} && {discard}", shared) == 0
        assert _exit_in(sb, discard.replace("git ", f"git -C {target} ", 1), shared) == 0
    # The target does not exist yet, or cannot be read: never judge the session's repo instead.
    assert _exit_in(sb, f"git clone -q {shared} new && cd new && {discard}", shared) == 0
    assert _exit_in(sb, f'cd "$(mktemp -d)" && {discard}', shared) == 0


@pytest.mark.parametrize("command", [
    "git restore --staged a.txt",
    "git restore -S a.txt",
    "git restore --staged add.py",  # `add` sends the raw command to the guard as well
    "git restore --staged a.txt && git commit -m x -- a.txt",
    "git checkout main",
    "git checkout -b topic",
    "git checkout --detach",
    "echo 'git checkout -- a.txt'",
    "git log --grep 'cd x && git restore a.txt'",
])
def test_commands_that_discard_nothing_pass_beside_a_peer(peer_repos, command):
    assert _exit_in(peer_repos, command, peer_repos["shared"]) == 0


@pytest.fixture
def peer_has_staged(peer_repos):
    """The peer in `shared` has staged a file and not committed it yet."""
    shared, env = peer_repos["shared"], peer_repos["env"]
    for name in ("peer.txt", "mine.txt"):
        Path(shared, name).write_text(name)
    subprocess.run(["git", "add", "peer.txt"], cwd=shared, env=env, check=True)
    return peer_repos


@pytest.mark.parametrize("command", [
    "git commit -m x",
    "cd {r} && git commit -m x",
    "cd {r}; git commit -qm x",
    "git -C {r} commit -m x",
    "git -C {r} status\ngit -C {r} commit -m x",
    "cd {r} && GIT_EDITOR=true git commit -m x",
    "cd {r} && git add mine.txt && git commit -m x",
    "cd {r} && git commit -F - <<'E'\nsubject\nE",
    "cd {r} && git commit -m 'why --amend is banned'",
    "cd {r} && git commit -m \"$(cat msg)\"",
    "bash -c 'cd {r} && git commit -m x'",
    "cd {r} && git add mine.txt && git commit -am x",
])
def test_a_commit_that_would_take_a_peers_staged_file_blocks(peer_has_staged, command):
    """641 of 706 real commits were in a form the guard did not read (2026-12-23)."""
    shared = peer_has_staged["shared"]
    assert _exit_in(peer_has_staged, command.format(r=shared), shared) == 2


@pytest.mark.parametrize("command", [
    "cd {r} && git add mine.txt && git commit -m x -- mine.txt",
    "cd {r} && git commit -m 'subject\n\nbody; git commit -m y' -- mine.txt",
    "cd {r} && git commit -m x --only mine.txt",
    "cd {r} && git commit --dry-run",
    "cd {r} && echo 'git commit -m x'",
    "cd {r} && stage-anchor --seal && git commit -m x",
    "cd {c} && git commit -m x",
    "cd {l} && git commit -m x",
    "cd \"$(mktemp -d)\" && git init -q && git commit -m x",
])
def test_a_scoped_or_unshared_commit_passes_beside_a_peer(peer_has_staged, command):
    sb = peer_has_staged
    command = command.format(r=sb["shared"], c=sb["clone"], l=sb["linked"])
    assert _exit_in(sb, command, sb["shared"]) == 0


def test_a_commit_of_files_the_same_command_staged_passes_while_the_index_is_empty(peer_repos):
    sb, shared = peer_repos, peer_repos["shared"]
    Path(shared, "mine.txt").write_text("mine")
    assert _exit_in(sb, f"cd {shared} && git add mine.txt && git commit -m x", shared) == 0
    assert _exit_in(sb, f"cd {shared} && git add mine.txt && git commit -am x", shared) == 2


def test_a_partial_staging_blocks_after_cd_unless_the_command_stages_the_file(peer_repos):
    sb, clone = peer_repos, peer_repos["clone"]
    Path(clone, "a.txt").write_text("staged\n")
    subprocess.run(["git", "add", "a.txt"], cwd=clone, env=sb["env"], check=True)
    Path(clone, "a.txt").write_text("staged\nunstaged\n")
    assert _exit_in(sb, f"cd {clone} && git commit -m x -- a.txt", clone) == 2
    assert _exit_in(sb, f"cd {clone} && git add a.txt && git commit -m x -- a.txt", clone) == 0


# ---------------------------------------------------------------------------
# Snapshot before a discard (destructive-git-ref)
# ---------------------------------------------------------------------------


@pytest.fixture
def two_dirty_repos(sandbox, tmp_path):
    fake = tmp_path / "no-peers.sh"
    fake.write_text("#!/bin/sh\necho 0\n")
    fake.chmod(0o755)
    env = {**sandbox["env"], "PEER_SESSION_COUNT_BIN": str(fake)}
    repos = {}
    for name in ("session", "target repo"):
        repo = _seeded_repo(tmp_path / name, env)
        (repo / "a.txt").write_text(f"{name} dirty\n")
        repos[name] = str(repo)
    return {**sandbox, "env": env, "session": repos["session"], "target": repos["target repo"]}


def _snapshots(repo):
    """Content of a.txt in every backup ref of `repo`."""
    refs = subprocess.run(
        ["git", "-C", repo, "for-each-ref", "--format=%(refname)", "refs/backup"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    return [
        subprocess.run(["git", "-C", repo, "show", f"{ref}:a.txt"],
                       capture_output=True, text=True, check=True).stdout
        for ref in refs
    ]


def _context(sb, command):
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": sb["session"]}
    out = run_dispatcher(envelope, sb["env"], sb["session"])
    assert out["exit_code"] == 0, out
    return out.get("additionalContext") or ""


@pytest.mark.parametrize("command", [
    "cd '{t}' && git reset --hard HEAD",
    "git -C '{t}' reset --hard HEAD",
    "cd '{t}' && echo " + "x" * 600 + " && git reset --hard HEAD",
    "cd '{t}' && git reset -q --hard",
    "cd '{t}' && git restore a.txt",
    "git -C '{t}' checkout -- a.txt",
    "git -C '{t}' checkout HEAD -- a.txt",
    "git -C '{t}' checkout --detach --force",
    "bash -c 'cd \"{t}\" && git reset --hard HEAD'",
    "cd '{t}' && bash -euo pipefail -c 'git checkout -- a.txt'",
])
def test_snapshot_saves_the_repository_being_discarded(two_dirty_repos, command):
    sb = two_dirty_repos
    text = _context(sb, command.format(t=sb["target"]))
    assert _snapshots(sb["target"]) == ["target repo dirty\n"]
    assert _snapshots(sb["session"]) == []
    assert f"working tree of {os.path.realpath(sb['target'])} snapshotted" in text


def test_snapshot_still_covers_the_session_repository(two_dirty_repos):
    sb = two_dirty_repos
    assert "SAFETY" in _context(sb, "git reset --hard HEAD")
    assert _snapshots(sb["session"]) == ["session dirty\n"]
    assert _snapshots(sb["target"]) == []


def test_unresolved_target_is_not_reported_as_saved(two_dirty_repos):
    sb = two_dirty_repos
    text = _context(sb, 'cd "$(pick-a-dir)" && git reset --hard HEAD')
    assert "SAFETY" not in text and "NO SNAPSHOT" in text
    assert _snapshots(sb["session"]) == []


@pytest.mark.parametrize("command", [
    "git restore --staged a.txt",
    "git reset HEAD a.txt",
    "git checkout -b topic",
    "git log --grep 'cd x && git reset --hard'",
    "git checkout --detach",
    'git -C "$UNSET_DIR" checkout --detach',
    "cd /nonexistent-dir && git reset --hard",
])
def test_nothing_is_saved_when_nothing_here_is_discarded(two_dirty_repos, command):
    sb = two_dirty_repos
    assert "SNAPSHOT" not in _context(sb, command).upper()
    assert _snapshots(sb["session"]) == []
# ---------------------------------------------------------------------------
# Untracked files a pathspec commit leaves out (commit-check)
# ---------------------------------------------------------------------------


@pytest.fixture
def lane_repo(two_dirty_repos):
    lane = os.path.join(two_dirty_repos["target"], "lane")
    os.mkdir(lane)
    for name in ("kept.md", "new.md"):
        with open(os.path.join(lane, name), "w") as f:
            f.write(name)
    subprocess.run(
        ["git", "-C", two_dirty_repos["target"], "add", "lane/kept.md"], check=True
    )
    return two_dirty_repos


@pytest.mark.parametrize(
    "command",
    [
        "cd '{t}' && git commit -m '[x] Add the lane' -- lane",
        "git -C '{t}' commit -m '[x] Add the lane' -- lane",
        "git -C '{t}' commit -m 'no scope, no body' -- lane",
    ],
)
def test_untracked_warning_reaches_the_model_alone(lane_repo, command):
    text = _context(lane_repo, command.format(t=lane_repo["target"]))
    assert text.startswith("1 untracked file(s)") and "lane/new.md" in text
    assert "scope" not in text and "NOBODY" not in text and "Suggest" not in text


@pytest.mark.parametrize(
    "command",
    [
        "git -C '{t}' commit -m 'no scope, no body' -- a.txt",
        "cd '{t}' && git commit -m 'no scope, no body' -- a.txt",
        "cd '{t}' && git add lane/new.md && git commit -m 'x' -- lane",
        "git -C '{t}' add lane && git -C '{t}' commit -m 'x' -- lane",
        "git -C '{t}' log --grep commit -- lane",
        "git -C '{t}' log --grep 'git commit Co-Authored-By: Claude'",
    ],
)
def test_commit_check_stays_silent_otherwise(lane_repo, command):
    assert _context(lane_repo, command.format(t=lane_repo["target"])) == ""


# ---------------------------------------------------------------------------
# git-add-all-guard: shell forms and quoted text
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", [
    "time git add -A",
    "if true; then git add -A; fi",
    "(git add -A)",
    "git add ./",
    "git add :/",
    "for d in a b; do git -C $d add --all; done",
    "cd sub && git add .",
    "bash -c 'set -e; git add -A'",
    "zsh -lc \"sh -c 'git add .'\"",
])
def test_git_add_sweep_blocks_in_every_shell_form(sandbox, command):
    out = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": command}}, sandbox["env"], sandbox["cwd"]
    )
    assert out["exit_code"] == 2 and "git add -A" in out["block_msg"]


@pytest.mark.parametrize("command", [
    "git commit -m 'never; git add -A' -- a.txt",
    "git commit -m 'why\n\ngit add -A\nsweeps' -- a.txt",
    "echo 'then git add -A'",
    "git add ./a.txt",
    "git add -u",
    "git add -- $(git diff --name-only)",
    "(git add a.txt)",
    "bash run.sh -c 'git add -A'",
    "bash -c 'echo \"git add -A\"'",
])
def test_git_add_guard_ignores_text_and_explicit_paths(sandbox, command):
    out = run_dispatcher(
        {"tool_name": "Bash", "tool_input": {"command": command}}, sandbox["env"], sandbox["cwd"]
    )
    assert out["exit_code"] == 0, out
