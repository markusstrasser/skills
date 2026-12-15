#!/usr/bin/env bash
# sessionstart-peer-session-warn.sh — Concise peer-session & stale-base warning on SessionStart.
set -uo pipefail
trap 'exit 0' ERR

INPUT="$(cat 2>/dev/null || true)"
cwd=""
my_sid=""
if [ -n "$INPUT" ]; then
  eval "$(printf '%s' "$INPUT" | python3 -c '
import json, shlex, sys
try:
    d = json.load(sys.stdin)
except Exception:
    d = {}
print("cwd=" + shlex.quote(str(d.get("cwd") or "")))
print("my_sid=" + shlex.quote(str(d.get("session_id") or "")))
' 2>/dev/null)"
fi
cwd="${cwd:-$PWD}"

if [ "${PEER_SESSION_WARN_OFF:-0}" = "1" ] || [ "${CLAUDE_HOOK_SMOKE:-0}" = "1" ]; then
  exit 0
fi

HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PEER_SESSION_COUNT_BIN="${PEER_SESSION_COUNT_BIN:-$HOOK_DIR/peer-session-count.sh}"
PEER_ACTIVE_MAX_IDLE_SEC="${PEER_ACTIVE_MAX_IDLE_SEC:-2700}"
peers="$(PEER_ACTIVE_MAX_IDLE_SEC="$PEER_ACTIVE_MAX_IDLE_SEC" "$PEER_SESSION_COUNT_BIN" "$cwd" 2>/dev/null || echo 0)"
if [ "$peers" -ge 1 ]; then
  base="$(basename "$cwd")"
  sfx="$(date +%H%M 2>/dev/null || echo 2)"
  if [ "$PEER_ACTIVE_MAX_IDLE_SEC" -gt 0 ] 2>/dev/null; then
    idle_min=$((PEER_ACTIVE_MAX_IDLE_SEC / 60))
    echo "⚠ PEER SESSION: ${peers} active peer session(s) (activity <=${idle_min}m) share ${cwd} — isolate with \`claude --worktree ${base}-wt${sfx}\` or commit explicit paths only."
  else
    echo "⚠ PEER SESSION: ${peers} active peer session(s) share ${cwd} — isolate with \`claude --worktree ${base}-wt${sfx}\` or commit explicit paths only."
  fi
  python3 "$HOOK_DIR/peer-work-visibility.py" "$cwd" "$my_sid" 2>/dev/null || true
  "$HOOK_DIR/hook-trigger-log.sh" "peer-session-warn" "warn" "peers=${peers}" 2>/dev/null || true
fi

if git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  main_ref=""
  for ref in main origin/main master origin/master; do
    if git -C "$cwd" rev-parse --verify "$ref" >/dev/null 2>&1; then
      main_ref="$ref"
      break
    fi
  done
  if [ -n "$main_ref" ]; then
    behind="$(git -C "$cwd" rev-list --count HEAD.."$main_ref" 2>/dev/null || echo 0)"
    if [ "${behind:-0}" -ge 10 ]; then
      echo "⚠ STALE BASE: ${cwd} is ${behind} commit(s) behind ${main_ref} (\`git -C \"${cwd}\" fetch origin && git -C \"${cwd}\" rebase ${main_ref}\`)."
      "$HOOK_DIR/hook-trigger-log.sh" "worktree-stale-base" "warn" "behind=${behind}" 2>/dev/null || true
    fi
  fi
fi
exit 0
