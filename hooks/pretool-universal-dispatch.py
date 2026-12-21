#!/usr/bin/env python3
"""pretool-universal-dispatch.py — lean PreToolUse catch-all (matcher="").

Runs on every tool call (single stdin parse, fail-open):
  1. Ghostty tab-title state + stale tracker reaper (`maybe_reap`).
  2. `llmx-subscription-flag` billing guard (warns if a subscription-eligible
     model is called via `llmx` without `--subscription`/`--lite`/`-p`).
  3. `quote_provenance` & `resume_worktree_guard` on Agent / SendMessage.

Retired 2026-11-28: 12 regex skill-nudge reminders (frontier models already
see `<skills>`), dead `dup-read` file I/O, and dead `search-burst` cleanup.
"""

import json
import os
import re
import subprocess
import sys
import time

SKILLS_HOOKS = "/Users/alien/Projects/skills/hooks"

_HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if _HOOK_DIR not in sys.path:
    sys.path.insert(0, _HOOK_DIR)
try:
    import lib_hook_identity as hook_identity
except Exception:
    sys.exit(0)

STATE_DIR = os.environ.get("CLAUDE_HOOK_STATE_DIR", "/tmp")
ADVISORIES: list[str] = []

_LLMX_SUBSCRIPTION_MODELS = {
    "claude-fable-5-2",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
    "claude-haiku-5-5",
    "claude-opus-5",
    "claude-opus-5-5",
    "claude-opus-5-6",
    "gpt-6.3-astra",
    "gpt-6.2-sol",
    "grok-4.7",
}
_LLMX_MODEL_FLAG_RE = re.compile(r"(?:^|\s)-m[=\s]+([A-Za-z0-9._-]+)")
_LLMX_HAS_SUBSCRIPTION_ROUTING_RE = re.compile(
    r"--subscription\b|--lite\b|--provider\b|(?<!\S)-p(?:\s|=|$)"
)


def load_envelope():
    raw = sys.stdin.read()
    try:
        envelope = json.loads(raw) if raw.strip() else {}
    except Exception:
        envelope = {}
    if not isinstance(envelope, dict):
        envelope = {}

    tool_name = envelope.get("tool_name") or ""
    if not tool_name or tool_name == "null":
        tool_name = os.environ.get("CLAUDE_TOOL_NAME", "unknown")

    tool_input = envelope.get("tool_input")
    if not isinstance(tool_input, dict):
        env_input = os.environ.get("CLAUDE_TOOL_INPUT", "")
        try:
            tool_input = json.loads(env_input) if env_input else {}
        except Exception:
            tool_input = {}
        if not isinstance(tool_input, dict):
            tool_input = {}

    return envelope, tool_name, tool_input


def field(tool_input, envelope, *keys):
    for key in keys:
        v = tool_input.get(key)
        if v not in (None, ""):
            return v
    for key in keys:
        v = envelope.get(key)
        if v not in (None, ""):
            return v
    return ""


def agent_scope(envelope):
    return hook_identity.agent_id(envelope)


def probe_envelope(envelope, tool_name):
    flag = f"{STATE_DIR}/claude-hook-envelope-probe"
    if not os.path.exists(flag):
        return
    record = {
        "ts": int(time.time()),
        "tool": tool_name,
        "ppid": os.getppid(),
        "keys": sorted(envelope),
        "agent_id": envelope.get("agent_id"),
        "agent_type": envelope.get("agent_type"),
        "session_id": envelope.get("session_id"),
        "transcript": os.path.basename(str(envelope.get("transcript_path") or "")),
        "env_names": sorted(k for k in os.environ if k.startswith("CLAUDE")),
    }
    with open(f"{flag}.log", "a") as f:
        f.write(json.dumps(record) + "\n")


def run_tab_and_dupread(tool_name, tool_input, ppid, scope=""):
    """Update Ghostty tab-title action string. Kept under original name for callers/tests."""
    if tool_name in ("Read", "Write", "Edit"):
        fp = tool_input.get("file_path") or ""
        target = os.path.basename(fp) if fp else ""
        action = f"{tool_name} {target}"
    elif tool_name == "Bash":
        cmd = (tool_input.get("command") or "")[:25]
        action = f"$ {cmd}"
    elif tool_name == "Grep":
        pat = (tool_input.get("pattern") or "")[:15]
        action = f"Grep {pat}"
    elif tool_name == "Glob":
        pat = (tool_input.get("pattern") or "")[:15]
        action = f"Glob {pat}"
    elif tool_name == "Agent":
        desc = (tool_input.get("description") or "")[:20]
        action = f"Agent: {desc}"
    elif tool_name.startswith("mcp__"):
        short = tool_name.replace("mcp__", "", 1).replace("__", ":")
        if short.endswith("_exa"):
            short = short[: -len("_exa")]
        short = short.replace("web_search", "search", 1)
        action = short[:15]
    else:
        action = tool_name

    try:
        with open(f"{STATE_DIR}/claude-tab-tool-{ppid}", "w") as f:
            f.write(action)
    except OSError:
        pass

    return None, False


def _log_trigger_cmd(hook: str, action: str, detail: str, cmd: str) -> None:
    try:
        subprocess.run(
            [f"{SKILLS_HOOKS}/hook-trigger-log.sh", hook, action, detail, cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass


def run_companion_remind(envelope, tool_name, tool_input):
    """High-value billing guard only: warn on subscription-eligible llmx without routing flag."""
    if tool_name != "Bash":
        return
    cmd = field(tool_input, envelope, "command")
    if not cmd or "llmx" not in cmd:
        return

    mflag = _LLMX_MODEL_FLAG_RE.search(cmd)
    if not mflag or mflag.group(1) not in _LLMX_SUBSCRIPTION_MODELS:
        return

    if not _LLMX_HAS_SUBSCRIPTION_ROUTING_RE.search(cmd):
        session_id = hook_identity.session_id(envelope) or "default"
        reminder_dir = f"{STATE_DIR}/companion-remind-{session_id}"
        os.makedirs(reminder_dir, exist_ok=True)
        marker = os.path.join(reminder_dir, "llmx-subscription-flag")
        if not os.path.isfile(marker):
            try:
                open(marker, "a").close()
            except OSError:
                pass
            ADVISORIES.append(
                f"[companion] llmx -m {mflag.group(1)} has NO --subscription/--lite/-p/--provider "
                "flag — this call routes API-direct and BILLS per-token. `--subscription` IS the "
                "$0 (llmx-routing.md); add it if this is meant to be the free lane."
            )
        _log_trigger_cmd("llmx-subscription-flag", "warn", mflag.group(1), cmd)
    else:
        _log_trigger_cmd("llmx-subscription-flag", "exposure-clean", mflag.group(1), cmd)


def main():
    try:
        envelope, tool_name, tool_input = load_envelope()
        ppid = os.getppid()

        try:
            from reap_stale_trackers import maybe_reap

            maybe_reap(STATE_DIR)
        except Exception:
            pass

        run_companion_remind(envelope, tool_name, tool_input)

        if tool_name in ("Agent", "SendMessage"):
            notes = []
            try:
                from quote_provenance import check_dispatch

                note = check_dispatch(tool_input, envelope.get("transcript_path") or "")
                if note:
                    _log_trigger_cmd("quote-provenance", "warn", tool_name, "")
                    notes.append(note)
            except Exception:
                pass
            if tool_name == "SendMessage":
                try:
                    from resume_worktree_guard import removed_worktree_note

                    note = removed_worktree_note(tool_input, envelope.get("transcript_path") or "")
                    if note:
                        _log_trigger_cmd("resume-worktree", "warn", tool_name, "")
                        notes.append(note)
                except Exception:
                    pass
            ADVISORIES.extend(notes)

        try:
            probe_envelope(envelope, tool_name)
        except Exception:
            pass

        run_tab_and_dupread(tool_name, tool_input, ppid, agent_scope(envelope))
    except Exception:
        sys.exit(0)

    if ADVISORIES:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "additionalContext": "\n\n".join(ADVISORIES),
                    }
                }
            )
        )

    sys.exit(0)


if __name__ == "__main__":
    main()
