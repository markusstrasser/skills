"""Tests for pretool-repl-shell-gate.py (REPL tool -> Bash dispatcher blocking gates)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "pretool-repl-shell-gate.py"
_spec = importlib.util.spec_from_file_location("pretool_repl_shell_gate", HOOK)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)
P = gate.PLACEHOLDER


def _run(envelope, raw: str | None = None, cwd: str | None = None) -> tuple[int, dict | None]:
    home = tempfile.mkdtemp(prefix="repl-gate-home-")
    env = dict(os.environ, HOOK_TRIGGER_LOG=os.devnull, XDG_CACHE_HOME=os.path.join(home, "cache"))
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=raw if raw is not None else json.dumps(envelope),
        capture_output=True, text=True, timeout=60, env=env, cwd=cwd or home,
    )
    return proc.returncode, (json.loads(proc.stdout) if proc.stdout.strip() else None)


def _repl(code: str, cwd: str = "/tmp") -> dict:
    return {"tool_name": "REPL", "session_id": "t", "cwd": cwd, "tool_input": {"code": code, "description": "x"}}


# --- extraction ---------------------------------------------------------------

def test_extract_plain():
    assert gate.extract_shell_commands("await $`git log --oneline -3`") == ["git log --oneline -3"]


def test_extract_interpolation():
    code = "await $`git worktree add -q --detach ${lw} ${head}`"
    assert gate.extract_shell_commands(code) == [f"git worktree add -q --detach {P} {P}"]


def test_extract_nested_interpolation_with_braces_and_backticks():
    code = "await $`echo ${ {a: `x${y}`}.a } done`"
    assert gate.extract_shell_commands(code) == [f"echo {P} done"]


def test_extract_escaped_backtick():
    code = r"await $`echo \`date\` ok`"
    assert gate.extract_shell_commands(code) == ["echo `date` ok"]


def test_extract_multiple_and_chain():
    code = 'const a = await $`rg -n "x" file`.nothrow().text();\nconst b = await $`git status`.quiet();'
    assert gate.extract_shell_commands(code) == ['rg -n "x" file', "git status"]


def test_extract_ignores_comments_and_strings():
    code = "// $`git stash`\n/* $`rm -rf x` */ const s = '$`nope`'; await $`ls`"
    assert gate.extract_shell_commands(code) == ["ls"]


# --- end to end ---------------------------------------------------------------

BLOCK_CMD = "cat ~/.config/sops/age/keys.txt"


def test_blocked_command_denied():
    rc, out = _run(_repl(f"const k = await $`{BLOCK_CMD}`.text()"))
    assert rc == 0
    hso = out["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny"
    assert hso["permissionDecisionReason"].startswith(f"In REPL shell command `{BLOCK_CMD}`: ")
    assert "protected secret store" in hso["permissionDecisionReason"]


def test_benign_git_log_no_output():
    rc, out = _run(_repl("await $`git log --oneline -3`.text()"))
    assert (rc, out) == (0, None)


def test_non_repl_tool_no_output():
    rc, out = _run({"tool_name": "Bash", "tool_input": {"command": BLOCK_CMD}})
    assert (rc, out) == (0, None)


def test_malformed_json_exit_zero():
    rc, out = _run(None, raw="{not json")
    assert (rc, out) == (0, None)


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _uv_worktree(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    (main / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0"\nrequires-python = ">=3.11"\n')
    (main / "uv.lock").write_text("version = 1\n")
    _git("init", "-q", cwd=main)
    _git("add", "pyproject.toml", "uv.lock", cwd=main)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init", cwd=main)
    wt = tmp_path / "wt"
    _git("worktree", "add", "-q", "--detach", str(wt), cwd=main)
    (main / ".venv").mkdir()
    return str(wt.resolve())


def test_uv_in_worktree_advises_not_denies(tmp_path):
    wt = _uv_worktree(tmp_path)
    rc, out = _run(_repl("await $`uv run pytest -q`", cwd=wt), cwd=wt)
    assert rc == 0 and out is not None
    hso = out["hookSpecificOutput"]
    assert "permissionDecision" not in hso
    assert "uv-worktree-venv-guard" in hso["additionalContext"]


def test_log_only_gate_gives_no_rewrite_note(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    switch = tmp_path / "log-only.json"
    until = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    switch.write_text(json.dumps({"uv-worktree-venv-guard": until}))
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(switch))
    wt = _uv_worktree(tmp_path)
    rc, out = _run(_repl("await $`uv run pytest -q`", cwd=wt), cwd=wt)
    assert rc == 0
    assert out is None or "uv-worktree-venv-guard" not in out["hookSpecificOutput"].get("additionalContext", "")
