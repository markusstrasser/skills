#!/usr/bin/env bash
# SessionStart: silently drain RSI close-queue in background (no context nudge).
set +e
REPO="$HOME/Projects/agent-infra"
SCRIPT="$REPO/scripts/reflect_session_close.py"
[ -f "$SCRIPT" ] || exit 0

if [ "${CODEX_HOOK_COMPAT_SMOKE:-0}" = "1" ] || [ "${CLAUDE_HOOK_SMOKE:-0}" = "1" ] || [ "${LANE_WORKER:-0}" = "1" ]; then
  exit 0
fi

( python3 "$SCRIPT" --drain --limit 5 >/dev/null 2>&1 ) &
exit 0
