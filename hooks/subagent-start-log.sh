#!/usr/bin/env bash
# subagent-start-log.sh — Log every subagent spawn to ~/.claude/subagent-log.jsonl
# SubagentStart command hook. No blocking, no output (exit 0 always).
#
# Readers of the log: researcher-postmortem.py and subagent-epistemic-gate.sh.
# The overview INDEX injection for Explore/general-purpose subagents was removed 2026-12-09:
# only three repos had INDEX blocks and subagents read the codebase themselves.
# Regression test: test_subagent_start_log.py.

trap 'exit 0' ERR

python3 -c '
import sys, json, time, os
try:
    d = json.load(sys.stdin)
    cwd = d.get("cwd", "")
    entry = json.dumps({
        "event": "subagent_start",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "agent_type": d.get("agent_type", "unknown"),
        "agent_id": d.get("agent_id", ""),
        "session_id": d.get("session_id", ""),
        "project": os.path.basename(cwd) if cwd else "",
        "cwd": cwd,
    })
    with open(os.path.expanduser("~/.claude/subagent-log.jsonl"), "a") as f:
        f.write(entry + "\n")
except Exception:
    pass
' 2>/dev/null

exit 0
