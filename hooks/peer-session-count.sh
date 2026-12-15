#!/usr/bin/env bash
# peer-session-count.sh — print the number of INDEPENDENT agent sessions
# (`claude`, `codex`, or `agy`) whose cwd is the given checkout, EXCLUDING:
#   1. this session's own process tree (verified ancestors and descendants of
#      this session's `claude`/`codex`/`agy` parent — subagents, `claude -p`,
#      `codex exec` dispatches, hung children are DESCENDANTS, never peers;
#      2026-06-18), AND
#   2. optionally, when `PEER_ACTIVE_MAX_IDLE_SEC > 0` (default `0` = disabled),
#      stale / long-idle tabs whose last observed activity mtime is older than
#      `PEER_ACTIVE_MAX_IDLE_SEC`. Mutation guards (`pretool-git-stash-guard.sh`,
#      `pretool-bash-dispatch.py`, `pretool-multiagent-commit-guard.sh`,
#      `pretool_git_history_guard.py`, `stop-uncommitted-warn.sh`) use the
#      default `0` so idle peers holding dirty files remain protected;
#      `sessionstart-peer-session-warn.sh` explicitly passes `2700` (45 min) to
#      suppress noisy idle-tab advisories (improvement-log.md:4572).
#
# Activity mtime signals checked per candidate PID (taking the freshest):
#   - `${PEER_CLAUDE_DIR:-$HOME/.claude}/sessions/<pid>.json` (`updatedAt` + file mtime)
#   - `${PEER_CLAUDE_DIR:-$HOME/.claude}/projects/<slug>/<sessionId>.jsonl` (transcript mtime)
#   - `${PEER_STATE_DIR:-${CLAUDE_HOOK_STATE_DIR:-/tmp}}/claude-tab-tool-<pid>` (tool-call mtime)
#   - Fallback when no per-PID activity file exists: process elapsed age (`ps -o etime=`)
#     <= max_idle_sec, OR (for Codex processes) a Codex rollout under
#     `${PEER_CODEX_DIR:-$HOME/.codex}/sessions/` modified within max_idle_sec whose cwd matches.
#
# THE single source for "do active peers share this checkout?" (epistemic-principle #9).
# Usage:  peer-session-count.sh [<cwd>]   (cwd arg; else reads {"cwd":...} on stdin; else $PWD)
# Output: a single integer on stdout. Fail-open -> 0 on any error (advisory; never wedge).
set -uo pipefail

cwd="${1:-}"
if [ -z "$cwd" ]; then
  cwd="$(python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("cwd","") or "")
except Exception: print("")' 2>/dev/null || true)"
fi
[ -z "$cwd" ] && cwd="$(pwd -P 2>/dev/null || true)"
[ -z "$cwd" ] && { echo 0; exit 0; }
cwd="$(cd "$cwd" 2>/dev/null && pwd -P || printf '%s' "$cwd")"  # canonicalize (/tmp vs /private/tmp)

if [ -n "${PEER_CANDIDATE_PIDS:-}" ]; then
  cand="$(printf '%s\n' "$PEER_CANDIDATE_PIDS" | tr ', ' '\n' | awk 'NF')"
  my_agent=""
  my_ancestors=" "
else
  # Codex's native binary is named `codex` (npm launcher is node); Antigravity CLI is `agy`.
  pids="$( { pgrep -x claude; pgrep -x codex; pgrep -x agy; } 2>/dev/null | paste -sd, - || true)"
  [ -z "$pids" ] && { echo 0; exit 0; }

  # Walk up from THIS helper's PID: record all verified ancestor PIDs (so no
  # ancestor is ever counted as a peer of itself) and locate our own agent
  # process (`claude`, `codex`, or `agy`) so its descendants are excluded as ours.
  my_agent=""; my_ancestors=" "; p=$$
  while [ "${p:-0}" -gt 1 ]; do
    my_ancestors="${my_ancestors}${p} "
    if [ -z "$my_agent" ]; then
      case "$(ps -o comm= -p "$p" 2>/dev/null | tr -d ' ')" in
        *claude*|codex|*/codex|agy|*/agy) my_agent="$p" ;;
      esac
    fi
    next_p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')"
    [ -z "$next_p" ] || [ "$next_p" = "$p" ] && break
    p="$next_p"
  done

  # claude/codex/agy PIDs whose cwd == this checkout.
  cand="$(lsof -a -d cwd -Fpn -p "$pids" 2>/dev/null \
          | awk -v c="$cwd" '/^p/{pid=substr($0,2)} /^n/{if(substr($0,2)==c)print pid}')"
fi

[ -z "$cand" ] && { echo 0; exit 0; }

_is_mine() {  # true if $1 is a verified ancestor of this helper or descends from my_agent
  case "$my_ancestors" in *" $1 "*) return 0 ;; esac
  [ -z "$my_agent" ] && return 1
  local q="$1"
  local next_q
  while [ "${q:-0}" -gt 1 ]; do
    [ "$q" = "$my_agent" ] && return 0
    next_q="$(ps -o ppid= -p "$q" 2>/dev/null | tr -d ' ')"
    [ -z "$next_q" ] || [ "$next_q" = "$q" ] && break
    q="$next_q"
  done
  return 1
}

other_pids=()
for pid in $cand; do
  _is_mine "$pid" || other_pids+=("$pid")
done

if [ "${#other_pids[@]}" -eq 0 ]; then
  echo 0
  exit 0
fi

max_idle="${PEER_ACTIVE_MAX_IDLE_SEC:-0}"
if ! [[ "$max_idle" =~ ^[0-9]+$ ]] || [ "$max_idle" -eq 0 ]; then
  echo "${#other_pids[@]}"
  exit 0
fi

python3 - "$cwd" "$max_idle" "${other_pids[@]}" <<'PY' 2>/dev/null || echo "${#other_pids[@]}"
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

cwd = sys.argv[1]
max_idle = int(sys.argv[2])
pids = [p for p in sys.argv[3:] if p.isdigit()]

now = float(os.environ.get("PEER_NOW_EPOCH") or time.time())
claude_dir = Path(os.environ.get("PEER_CLAUDE_DIR") or (Path.home() / ".claude"))
codex_dir = Path(os.environ.get("PEER_CODEX_DIR") or (Path.home() / ".codex"))
state_dir = Path(os.environ.get("PEER_STATE_DIR") or os.environ.get("CLAUDE_HOOK_STATE_DIR") or "/tmp")

slug = re.sub(r"[^A-Za-z0-9-]", "-", cwd)
proj_dir = claude_dir / "projects" / slug


def _parse_etime_sec(raw: str) -> float | None:
    s = raw.strip()
    if not s:
        return None
    days = 0
    if "-" in s:
        d_part, s = s.split("-", 1)
        try:
            days = int(d_part)
        except ValueError:
            return None
    parts = s.split(":")
    try:
        nums = [int(x) for x in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        mins, secs = nums
        hours = 0
    elif len(nums) == 3:
        hours, mins, secs = nums
    else:
        return None
    return float(days * 86400 + hours * 3600 + mins * 60 + secs)


def _proc_etime_sec(pid: str) -> float | None:
    override = os.environ.get(f"PEER_PROC_ETIME_SEC_{pid}")
    if override is not None:
        try:
            return float(override)
        except ValueError:
            return None
    try:
        out = subprocess.check_output(["ps", "-o", "etime=", "-p", pid], text=True, timeout=2)
        return _parse_etime_sec(out)
    except Exception:
        return None


def _proc_comm(pid: str) -> str:
    override = os.environ.get(f"PEER_PROC_COMM_{pid}")
    if override is not None:
        return override.lower()
    try:
        out = subprocess.check_output(["ps", "-o", "comm=", "-p", pid], text=True, timeout=2)
        return os.path.basename(out.strip()).lower()
    except Exception:
        return ""


def _has_active_codex_rollout(target_cwd: str) -> bool:
    sessions_root = codex_dir / "sessions"
    if not sessions_root.is_dir():
        return False
    dt_now = datetime.fromtimestamp(now)
    for delta_days in (0, 1):
        d = dt_now - timedelta(days=delta_days)
        day_dir = sessions_root / f"{d.year:04d}" / f"{d.month:02d}" / f"{d.day:02d}"
        if not day_dir.is_dir():
            continue
        try:
            entries = list(day_dir.glob("rollout-*.jsonl"))
        except OSError:
            continue
        for fp in entries:
            try:
                st = fp.stat()
                if (now - st.st_mtime) > max_idle:
                    continue
                with fp.open("r", encoding="utf-8", errors="replace") as fh:
                    first = fh.readline(8192)
                obj = json.loads(first)
                payload = obj.get("payload") if isinstance(obj, dict) else None
                rcwd = payload.get("cwd") if isinstance(payload, dict) else ""
                if rcwd and os.path.realpath(rcwd) == os.path.realpath(target_cwd):
                    return True
            except Exception:
                continue
    return False


_codex_active_cache: bool | None = None


def _is_active(pid: str) -> bool:
    global _codex_active_cache
    timestamps: list[float] = []

    # 1. Claude Code per-PID session metadata + its transcript mtime.
    sess_file = claude_dir / "sessions" / f"{pid}.json"
    if sess_file.is_file():
        try:
            timestamps.append(sess_file.stat().st_mtime)
            meta = json.loads(sess_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(meta, dict):
                upd = meta.get("updatedAt")
                if isinstance(upd, (int, float)) and upd > 0:
                    timestamps.append(upd / 1000.0 if upd > 1e11 else float(upd))
                sid = str(meta.get("sessionId") or "").strip()
                if sid:
                    tr = proj_dir / f"{sid}.jsonl"
                    if tr.is_file():
                        timestamps.append(tr.stat().st_mtime)
        except OSError:
            pass
        except ValueError:
            pass

    # 2. PreToolUse tab-tool marker (written on every tool call by universal-dispatch).
    tab_file = state_dir / f"claude-tab-tool-{pid}"
    if tab_file.is_file():
        try:
            timestamps.append(tab_file.stat().st_mtime)
        except OSError:
            pass

    if timestamps:
        return (now - max(timestamps)) <= max_idle

    # 3. Fallback when no per-PID activity file exists yet.
    etime = _proc_etime_sec(pid)
    if etime is not None and etime <= max_idle:
        return True  # freshly started tab before its first tool call

    if "codex" in _proc_comm(pid):
        if _codex_active_cache is None:
            _codex_active_cache = _has_active_codex_rollout(cwd)
        if _codex_active_cache:
            return True

    # Long-running process (> max_idle) with zero recent per-PID session/tool activity = idle tab.
    return False if etime is not None else True


active = sum(1 for pid in pids if _is_active(pid))
print(active)
PY
exit 0
