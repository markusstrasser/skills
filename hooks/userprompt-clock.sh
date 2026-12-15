#!/usr/bin/env bash
# userprompt-clock.sh — inject current local wall-clock time (plus 1-line model-facing
# runtime meter from Claude's atomic cockpit snapshot when present) on every user turn.
# Gov-ID: hook:userprompt-clock
# goal: give frontier agents explicit time + context/cost/elapsed awareness (<25 tok,
#       zero rules) without an extra hook spawn; fails open to [clock: ...].
# verifier: skills/hooks/test_userprompt_clock.py
# blast_radius: shared
#
# UserPromptSubmit hook. Advisory/additive ONLY — emits hookSpecificOutput.additionalContext,
# never blocks, no state mutation. Reversibility: delete the hook + registration.
trap 'exit 0' ERR

INPUT=$(cat 2>/dev/null || true)
# Skip harness-injected frames (<task-notification>, <teammate-message>, <system-reminder>)
# so automated wakes do not accrue redundant clock-stamp token overhead.
case "$INPUT" in
    *'"prompt":"<task-notification>'*|*'"prompt": "<task-notification>'*|\
    *'"prompt":"<teammate-message'*|*'"prompt": "<teammate-message'*|\
    *'"prompt":"<system-reminder>'*|*'"prompt": "<system-reminder>'*)
        exit 0
        ;;
esac

NOW=$(date '+%Y-%m-%d %H:%M %Z')
COCKPIT_DIR="${CLAUDE_COCKPIT_DIR:-/tmp}"

LINE=$(INPUT_JSON="$INPUT" NOW_STR="$NOW" COCKPIT_DIR="$COCKPIT_DIR" python3 - <<'PY' 2>/dev/null
import json
import os
import re
from pathlib import Path

now = os.environ.get("NOW_STR", "")
cockpit_dir = Path(os.environ.get("COCKPIT_DIR", "/tmp"))
raw = os.environ.get("INPUT_JSON", "")
sid = ""
try:
    payload = json.loads(raw) if raw.strip() else {}
    if isinstance(payload, dict):
        sid = str(payload.get("session_id") or "")
except Exception:
    sid = ""

safe_sid = re.sub(r"[^A-Za-z0-9_.-]", "", sid)
cockpit_path = cockpit_dir / f"claude-cockpit-{safe_sid}" if safe_sid else None


def fmt_k(val: int) -> str:
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1000:
        return f"{round(val / 1000)}k"
    return str(val)


line = f"[clock: {now}]"
if cockpit_path and cockpit_path.is_file():
    try:
        data = json.loads(cockpit_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            pct = int(float(data.get("context_pct", -1)))
            cost = float(data.get("cost", -1))
            dur_ms = int(float(data.get("duration_ms", -1)))
            if pct >= 0 and cost >= 0 and dur_ms >= 0:
                ctx_tok = int(float(data.get("context_tokens", 0) or 0))
                compact_win = int(float(data.get("compact_window", 0) or 0))
                ctx_part = f"ctx {pct}%"
                if ctx_tok > 0 and compact_win > 0:
                    ctx_part += f" ({fmt_k(ctx_tok)}/{fmt_k(compact_win)})"
                mins = round(dur_ms / 60_000)
                line = f"[meter: {now} | {ctx_part} | ${cost:.2f} | {mins}m]"
    except Exception:
        pass

print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": line}}))
PY
)

if [[ -n "$LINE" ]]; then
    printf '%s\n' "$LINE"
else
    printf '{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "[clock: %s]"}}\n' "$NOW"
fi
exit 0
