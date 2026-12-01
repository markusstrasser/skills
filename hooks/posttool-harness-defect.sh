#!/bin/bash
# PostToolUse:Bash — harness-defect nudge.
#
# Evidence: 2026-12-01 arena session bc84b2ee. One flaky connection-cap test failed three
# full-workspace landings in a row; each time ratchet printed "[DEGRADED] workspace failure
# did not reproduce; batch requeued" and the agent reran the landing instead of fixing the
# test (about 1.4 h of failed test runs, the landing queue blocked from ~16:00 to 17:40).
# The global "Slow tooling" rule existed and was skipped under momentum, and the "retry
# transient errors" rule was misapplied to our own flaky test. Operator: agents "just take
# things as given ... should improve their own environment/harness".
#
# Fires once per distinct defect line per agent when a command's output shows a requeue,
# a non-reproducing failure, a flaky retry or a test timeout. Advisory only; fails open.

trap 'exit 0' ERR
INPUT=$(cat)
case "$INPUT" in
  *"did not reproduce"*|*requeued*|*FLAKY*|*"TRY "*|*TIMEOUT*) ;;
  *) exit 0 ;;
esac
. "$(dirname "$0")/lib_hook_identity.sh" 2>/dev/null || exit 0
hook_identity "$INPUT"
STATE="/tmp/claude-harness-defect-${HOOK_OWNER:-$PPID}"
printf '%s' "$INPUT" | STATE="$STATE" python3 -c '
import hashlib, json, os, re, sys
d = json.load(sys.stdin)
cmd = (d.get("tool_input") or {}).get("command", "")
# Reading source or docs that quote these lines is not a run: skip file views (Fable 12-01: it fired on its own source).
if re.search(r"\b(cat|head|tail|sed|rg|grep|less|bat)\b[^|;&]*\.(sh|py|md|rs|toml|json)\b", cmd) and not re.search(r"\.log\b|bgrun|ratchet\.py|nextest|lane-cargo", cmd):
    sys.exit(0)
tr = d.get("tool_response")
text = tr.get("stdout", "") if isinstance(tr, dict) else (tr if isinstance(tr, str) else "")
pat = re.compile(r"did not reproduce|batch requeued|requeued after|^\s*FLAKY\b|^\s*TRY [2-9] (?:FAIL|PASS)\b|^\s*TIMEOUT \[", re.M)
hits = [l.strip() for l in text.splitlines() if pat.search(l)]
if not hits:
    sys.exit(0)
state = os.environ["STATE"]
seen = set(open(state).read().split()) if os.path.exists(state) else set()
new = [h for h in hits if hashlib.sha1(h.encode()).hexdigest()[:16] not in seen]
if not new:
    sys.exit(0)
with open(state, "a") as f:
    for h in new:
        f.write(hashlib.sha1(h.encode()).hexdigest()[:16] + "\n")
line = new[0][:200]
msg = ("Harness defect in this output: \"" + line + "\". Own the harness (global rule): a requeue, "
       "a failure that passes on rerun, a flaky retry or a test timeout is a defect in our tests or "
       "tools, not a transient. Before rerunning, record it and dispatch the fix (lane, profiler or "
       "owning-repo change), or say why it is out of scope.")
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))
'
exit 0
