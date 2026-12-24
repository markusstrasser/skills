"""Caller identity for hook state: lib_hook_identity.{py,sh} and the hooks that load them.

Incident, 2026-09-21: Claude Code marks a subagent's tool calls with `agent_id` in the hook
ENVELOPE. Hooks here tested CLAUDE_AGENT_ID / CLAUDE_SESSION_ID (never set for hook processes)
or keyed state on $PPID alone (shared by every in-process subagent). Seven sibling readers of
one brief were blocked as one caller; a settings guard and three subagent exemptions never
fired; "once per session" reminders were once per reboot.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

import lib_hook_identity

SESSION = "adae2b38-fa63-4fd0-b727-08c73975b287"
ENVELOPES = [
    {"session_id": SESSION},  # main loop: no agent_id at all
    {"session_id": SESSION, "agent_id": "a12bfef463b73db2f", "agent_type": "Explore"},
    {"session_id": SESSION, "agent_id": None},
    {"session_id": SESSION, "agent_id": "../../evil/a-1"},
    {"agent_id": 1234567},
    {"agent_id": "x" * 80, "session_id": "s/../../e" + "9" * 90},
    {},
]


def bash_identity(envelope, env=None):
    script = f'. "{HOOKS_DIR}/lib_hook_identity.sh"; hook_identity "$1"; ' \
             'printf "%s\\n%s\\n%s\\n%s" "$HOOK_AGENT_ID" "$HOOK_SESSION_ID" "$HOOK_OWNER" "$PPID"'
    proc = subprocess.run(["bash", "-c", script, "_", json.dumps(envelope)],
                          capture_output=True, text=True, env=env, check=True)
    agent, session, owner, ppid = proc.stdout.split("\n")
    return agent, session, owner, int(ppid)


@pytest.mark.parametrize("envelope", ENVELOPES, ids=[json.dumps(e)[:40] for e in ENVELOPES])
def test_bash_and_python_twins_agree(envelope):
    env = {"PATH": os.environ["PATH"]}  # no inherited session variables
    agent, session, owner, ppid = bash_identity(envelope, env)
    saved = {k: os.environ.pop(k, None) for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")}
    try:
        assert agent == lib_hook_identity.agent_id(envelope)
        assert session == lib_hook_identity.session_id(envelope)
        assert owner == lib_hook_identity.owner(envelope, ppid)
    finally:
        os.environ.update({k: v for k, v in saved.items() if v is not None})


def test_main_loop_has_no_agent_and_keeps_the_bare_pid():
    agent, session, owner, ppid = bash_identity({"session_id": SESSION})
    assert (agent, session, owner) == ("", SESSION, str(ppid))


def test_identity_is_filename_safe_and_pid_stays_the_suffix():
    from reap_stale_trackers import PID_SUFFIX

    agent, _, owner, ppid = bash_identity({"agent_id": "../../evil/a-1"})
    assert agent == "evila1" and owner == f"evila1-{ppid}"
    assert int(PID_SUFFIX.search(f"claude-reads-{owner}").group(1)) == ppid


def test_session_falls_back_to_the_variable_hooks_really_inherit():
    env = {"PATH": os.environ["PATH"], "CLAUDE_CODE_SESSION_ID": "from-env"}
    assert bash_identity({}, env)[1] == "from-env"


# --- the hooks that load it -------------------------------------------------


def test_no_wired_hook_reads_the_variables_claude_code_never_sets():
    """CLAUDE_AGENT_ID and CLAUDE_SESSION_ID do not exist in a hook's environment. Allowed:
    the identity libs (fallback order), the settings guard's belt-and-braces check, scripts
    that run inside the Bash tool's shell, and the un-wired parity oracles."""
    allowed = {
        "lib_hook_identity.py", "lib_hook_identity.sh",
        "pretool-subagent-settings-guard.py",
        "prepare-commit-msg-session-id.sh", "agent-zsh-safe.sh",  # Bash-tool shell, has the var
        "pretool-skill-log.sh", "posttool-skill-log.sh",  # read CLAUDE_CODE_SESSION_ID first
        "pretool-bash-dispatch.py",  # falls back to the PID, which is the scope it wants
        "agy_hook_shim.py",  # agy wrapper; sets CLAUDE_SESSION_ID for child hook compat
        "agy-session-bridge.py",  # agy bridge; reads payload session_id first
        "pretool-circuit-breaker.py",  # multi-harness (claude/agy); reads payload session_id first
        "session-state-refresh.py",  # CLI + hook; reads payload session_id before env fallback
        "codex_hook_compat.py",  # Codex hook compatibility test runner (not a wired Claude hook)
        "hooks_smoke.py",  # hook smoke test harness (sets CLAUDE_SESSION_ID in synthetic env)
        "transcript-telemetry-alarm.py",  # Stop hook; reads payload session_id first
    }
    offenders = []
    for path in sorted(HOOKS_DIR.glob("*")):
        if path.suffix not in {".py", ".sh"} or path.name in allowed or path.name.startswith("test_"):
            continue
        text = path.read_text(errors="replace")
        for token in ("CLAUDE_AGENT_ID", "CLAUDE_SESSION_ID"):
            if any(token in line and not line.lstrip().startswith("#") and "CLAUDE_CODE_" + token[7:] not in line
                   for line in text.splitlines()):
                offenders.append(f"{path.name}: {token}")
    assert offenders == [], offenders


def test_verifier_headers_name_files_that_exist():
    # Ten headers still named paths from an old layout, so a reader was sent to a missing test.
    root = HOOKS_DIR.parent
    missing = []
    for source in sorted([*HOOKS_DIR.glob("*.py"), *HOOKS_DIR.glob("*.sh")]):
        for header in re.findall(r"^# verifier:(.*)", source.read_text(), re.MULTILINE):
            for path in re.findall(r"[\w./-]+\.(?:py|sh)\b", header):
                local = path.removeprefix("skills/")
                if not (root / local).is_file() and not ("/" not in local and (HOOKS_DIR / local).is_file()):
                    missing.append(f"{source.name}: {path}")
    assert not missing
