"""Tests for the lean pretool-universal-dispatch.py (tab title, llmx-subscription-flag, reaper)."""

import json
import os
import subprocess
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
DISPATCH = HOOKS_DIR / "pretool-universal-dispatch.py"
ORIGINAL_TRACKER = Path("/Users/alien/.claude/hooks/tool-tracker.sh")


def run_dispatch(envelope, env_extra=None, tmp_dir=None, home_dir=None, state_dir=None):
    env = os.environ.copy()
    if tmp_dir:
        env["TMPDIR"] = str(tmp_dir)
    if home_dir:
        env["HOME"] = str(home_dir)
        env.pop("HOOK_TRIGGER_LOG", None)
    if state_dir:
        env["CLAUDE_HOOK_STATE_DIR"] = str(state_dir)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(DISPATCH)],
        input=json.dumps(envelope),
        capture_output=True,
        text=True,
        env=env,
        cwd=str(tmp_dir) if tmp_dir else None,
    )


def advice(proc) -> str:
    out = proc.stdout.strip()
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def _isolated(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude").mkdir()
    state = tmp_path / "state"
    state.mkdir()
    return home, state


def _read_trigger_log(home):
    log_path = Path(home) / ".claude" / "hook-triggers.jsonl"
    if not log_path.is_file():
        return []
    rows = []
    with open(log_path, "rb") as f:
        for raw in f:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                rows.append(json.loads(line))
    return rows


def test_fresh_read_exits_zero_and_writes_tab_file_only(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Read", "tool_input": {"file_path": "/tmp/some/fresh_file.py"}}
    proc = run_dispatch(envelope, home_dir=home, state_dir=state)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == ""
    tab_files = list(state.glob("claude-tab-tool-*"))
    assert len(tab_files) == 1
    assert tab_files[0].read_text() == "Read fresh_file.py"
    assert list(state.glob("claude-reads-*")) == []


def test_repeated_reads_never_block_or_warn(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Read", "tool_input": {"file_path": "/tmp/dup_target_test_file.py"}}
    for _ in range(5):
        proc = run_dispatch(envelope, home_dir=home, state_dir=state)
        assert proc.returncode == 0
        assert proc.stdout.strip() == ""
        assert proc.stderr == ""


def test_llmx_without_subscription_warns_once_then_dedups(tmp_path):
    home, state = _isolated(tmp_path)
    session = "test-session-subflag"
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat -m gpt-6.2-sol -e xhigh 'hi'"}}
    p1 = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": session}, home_dir=home, state_dir=state)
    p2 = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": session}, home_dir=home, state_dir=state)
    assert p1.returncode == 0 and p2.returncode == 0
    assert "BILLS per-token" in advice(p1) and "gpt-6.2-sol" in advice(p1)
    assert advice(p2).strip() == ""


def test_llmx_with_subscription_flag_silent(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat --subscription -m gpt-6.2-sol -e xhigh 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-subflag-safe"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    assert advice(proc) == ""


def test_llmx_model_not_in_subscription_allowlist_silent(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat -m gpt-5.5 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-subflag-notlisted"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    assert advice(proc) == ""


def test_llmx_explicit_provider_flag_silences_subscription_warning(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat --provider openrouter -m gpt-6.2-sol 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-subflag-provider"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    assert advice(proc) == ""


def test_llmx_without_subscription_logs_warn_fire_with_fingerprint(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat -m gpt-6.2-sol -e xhigh 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-fp-warn"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    rows = _read_trigger_log(home)
    warns = [r for r in rows if r.get("hook") == "llmx-subscription-flag" and r.get("action") == "warn"]
    assert len(warns) == 1
    assert warns[0].get("cmd_tok") == "llmx"
    assert len(warns[0].get("cmd_fp", "")) == 8
    assert "cmd" not in warns[0]
    assert "gpt-6.2-sol" in warns[0].get("detail", "")


def test_llmx_with_subscription_flag_logs_exposure_clean(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat --subscription -m gpt-6.2-sol -e xhigh 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-fp-exposure"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    rows = _read_trigger_log(home)
    exposures = [r for r in rows if r.get("hook") == "llmx-subscription-flag" and r.get("action") == "exposure-clean"]
    assert len(exposures) == 1
    assert exposures[0].get("cmd_tok") == "llmx"
    assert len(exposures[0].get("cmd_fp", "")) == 8


def test_llmx_claude_opus_no_flag_warns_billing(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "llmx chat -m claude-opus-5-5 'hi'"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-subflag-claude"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    assert "BILLS per-token" in advice(proc)


def test_regex_skill_nudges_retired(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "mcp__exa__web_search_exa", "tool_input": {"query": "arxiv paper on causal inference ticker CEO"}}
    for _ in range(3):
        proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-no-nudges"}, home_dir=home, state_dir=state)
        assert proc.returncode == 0
        assert advice(proc) == ""


def test_benign_bash_no_block_no_remind(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Bash", "tool_input": {"command": "ls -la"}}
    proc = run_dispatch(envelope, env_extra={"CLAUDE_SESSION_ID": "test-benign"}, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    assert proc.stdout.strip() == ""


def test_agent_tool_action_naming_matches_tab_convention(tmp_path):
    home, state = _isolated(tmp_path)
    envelope = {"tool_name": "Agent", "tool_input": {"description": "audit the repo for bugs"}}
    proc = run_dispatch(envelope, home_dir=home, state_dir=state)
    assert proc.returncode == 0
    tab_files = list(state.glob("claude-tab-tool-*"))
    assert tab_files[0].read_text() == "Agent: audit the repo for b"


def test_precompact_clears_every_tracker_of_its_own_process_only(tmp_path):
    home, state = _isolated(tmp_path)
    pid = os.getpid()
    own = [
        f"claude-reads-{pid}",
        f"claude-toolcount-{pid}",
        f"claude-reads-a12bfef-{pid}",
        f"claude-toolcount-a12bfef-{pid}",
    ]
    foreign = [f"claude-reads-{pid}7", f"claude-reads-a12bfef-7{pid}", f"claude-tab-tool-{pid}"]
    for name in own + foreign:
        (state / name).write_text("x")
    env = dict(os.environ, HOME=str(home), CLAUDE_HOOK_STATE_DIR=str(state))
    proc = subprocess.run(["bash", str(HOOKS_DIR / "precompact-log.sh")], input="{}", capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert sorted(p.name for p in state.iterdir()) == sorted(foreign)


def test_settings_json_is_valid_and_wires_dispatcher():
    settings_path = Path("/Users/alien/.claude/settings.json")
    data = json.loads(settings_path.read_text())
    catchall_blocks = [blk for blk in data.get("hooks", {}).get("PreToolUse", []) if "matcher" not in blk]
    assert len(catchall_blocks) >= 1, catchall_blocks
    commands = [h["command"] for blk in catchall_blocks for h in blk.get("hooks", [])]
    assert any("pretool-universal-dispatch.py" in c for c in commands), commands
    assert not any("tool-tracker.sh" in c for c in commands), commands
    assert not any("pretool-companion-remind.sh" in c for c in commands), commands
    # Keep catch-all PreToolUse lean: only universal-dispatch + circuit-breaker belong here.
    assert all(
        "pretool-universal-dispatch.py" in c or "pretool-circuit-breaker.py" in c
        for c in commands
    ), commands
