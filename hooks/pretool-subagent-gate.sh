#!/usr/bin/env bash
# pretool-subagent-gate.sh — Lean safety + hygiene gate on Agent tool calls.
# PreToolUse:Agent command hook.
#
# BLOCKING checks (exit 2):
#   0. Memory pressure (vm_stat) & RAM-derived process ceiling
#
# Advisory / mutating checks (exit 0):
#   8.  Output-path collision across concurrent dispatches
#   9.  genomics: write_json_atomic guidance
#   13. Claude Code refused filename basename (REPORT*/SUMMARY*/FINDINGS*/ANALYSIS*.md)
#   MODEL-GUARD: unset `model` defaults to `opus` (respects frontmatter `model:`)
#   BACKGROUND-GUARD: coerce string "true"/"false" run_in_background to boolean
#
# Retired 2026-11-28: MODEL SELF-REPORT prompt mutation (1,417/24d boilerplate),
# Checks 3/4/6/7/7'/10/11/12 agent-type & prompt-template micromanagement.

INPUT=$(cat)

# === Check 0: Memory pressure gate (BLOCKING) ===
CLAUDE_PROCS=$(pgrep -x claude 2>/dev/null | wc -l | tr -d ' ')

VMSTAT_CACHE="/tmp/claude-vmstat-${PPID}"
CACHE_AGE=999
if [ -f "$VMSTAT_CACHE" ]; then
    CACHE_AGE=$(( $(date +%s) - $(stat -f %m "$VMSTAT_CACHE" 2>/dev/null || echo 0) ))
fi
if [ "$CACHE_AGE" -gt 5 ]; then
    AVAIL_MB=$(vm_stat 2>/dev/null | awk '
      /page size of/ { ps = $(NF-1)+0 }
      /Pages free/      { free = $NF+0 }
      /Pages inactive/  { inactive = $NF+0 }
      /Pages purgeable/ { purgeable = $NF+0 }
      END {
        if (ps > 0) printf "%d", (free + inactive + purgeable) * ps / 1048576
        else print "-1"
      }
    ')
    echo "$AVAIL_MB" > "$VMSTAT_CACHE" 2>/dev/null
else
    AVAIL_MB=$(cat "$VMSTAT_CACHE" 2>/dev/null || echo -1)
fi

case "$AVAIL_MB" in
    ''|*[!0-9-]*) AVAIL_MB=-1 ;;
esac

MEMORY_BLOCK_MB="${SUBAGENT_MEMORY_BLOCK_MB:-1500}"
MEMORY_WARN_MB="${SUBAGENT_MEMORY_WARN_MB:-3000}"
SYSTEM_RESERVE_MB="${SUBAGENT_SYSTEM_RESERVE_MB:-2048}"
SPAWN_FLOOR_MB="${SUBAGENT_SPAWN_FLOOR_MB:-350}"

if [ "$AVAIL_MB" -gt 0 ] && [ "$AVAIL_MB" -lt "$MEMORY_BLOCK_MB" ]; then
    ~/Projects/skills/hooks/hook-trigger-log.sh "subagent-gate" "block" "memory-pressure: ${AVAIL_MB}MB avail, ${CLAUDE_PROCS} procs" 2>/dev/null || true
    echo '{"decision": "block", "reason": "MEMORY PRESSURE: '"$AVAIL_MB"'MB available (free+inactive+purgeable), '"$CLAUDE_PROCS"' claude processes. Wait for work to finish or close other apps."}'
    exit 2
fi

TOTAL_MB=$(sysctl -n hw.memsize 2>/dev/null | awk '{printf "%d", $1/1048576}')
[ -z "$TOTAL_MB" ] || [ "$TOTAL_MB" -lt 4096 ] && TOTAL_MB=16384

CLAUDE_RSS_MB=$(ps -axo rss,comm 2>/dev/null | awk '$2=="claude"{s+=$1} END {printf "%d", s/1024}')
if [ "$CLAUDE_PROCS" -gt 0 ] && [ "$CLAUDE_RSS_MB" -gt 0 ]; then
    PER_PROC_MB=$(( (CLAUDE_RSS_MB + CLAUDE_PROCS - 1) / CLAUDE_PROCS + 128 ))
    [ "$PER_PROC_MB" -lt "$SPAWN_FLOOR_MB" ] && PER_PROC_MB=$SPAWN_FLOOR_MB
else
    PER_PROC_MB=400
fi

RAM_PROC_CEILING=$(( (TOTAL_MB - SYSTEM_RESERVE_MB) / PER_PROC_MB ))
[ "$RAM_PROC_CEILING" -lt 8 ] && RAM_PROC_CEILING=8
[ "$RAM_PROC_CEILING" -gt 64 ] && RAM_PROC_CEILING=64

if [ "$CLAUDE_PROCS" -ge "$RAM_PROC_CEILING" ]; then
    ~/Projects/skills/hooks/hook-trigger-log.sh "subagent-gate" "block" "process-ceiling: ${CLAUDE_PROCS}/${RAM_PROC_CEILING} ram=${TOTAL_MB}MB per=${PER_PROC_MB}MB" 2>/dev/null || true
    echo '{"decision": "block", "reason": "PROCESS CEILING: '"$CLAUDE_PROCS"' claude processes (RAM-derived limit: '"$RAM_PROC_CEILING"' on '"$TOTAL_MB"'MB RAM, ~'"$PER_PROC_MB"'MB/proc). Likely runaway spawning — wait for agents to finish."}'
    exit 2
fi

MEM_ADVISORY=""
SPAWN_SLOTS=0
if [ "$AVAIL_MB" -gt 0 ]; then
    SPAWN_SLOTS=$(( (AVAIL_MB - MEMORY_BLOCK_MB) / PER_PROC_MB ))
    [ "$SPAWN_SLOTS" -lt 0 ] && SPAWN_SLOTS=0
fi
if [ "$AVAIL_MB" -gt 0 ] && [ "$AVAIL_MB" -lt "$MEMORY_WARN_MB" ]; then
    MEM_ADVISORY="LOW MEMORY: ${AVAIL_MB}MB available, ${CLAUDE_PROCS}/${RAM_PROC_CEILING} claude procs, ~${SPAWN_SLOTS} spawn slots. "
fi

# Advisory & mutation checks below — fail open
trap 'exit 0' ERR

eval "$(echo "$INPUT" | python3 -c '
import sys, json
try:
    d = json.load(sys.stdin)
    ti = d.get("tool_input", {}) if isinstance(d, dict) else {}
    if not isinstance(ti, dict):
        ti = {}
    desc = (ti.get("description", "") or "").replace("'\''", "'\''\\'\'''\''")
    stype = (ti.get("subagent_type", "") or "").replace("'\''", "'\''\\'\'''\''")
    model = ti.get("model")
    model_unset = "1" if (model is None or str(model) == "") else ""
    bg_string = "1" if isinstance(ti.get("run_in_background"), str) else ""
    print(f"DESC='\''{desc}'\''")
    print(f"STYPE='\''{stype}'\''")
    print(f"MODEL_UNSET='\''{model_unset}'\''")
    print(f"BG_STRING='\''{bg_string}'\''")
except Exception:
    print("DESC='\'''\''")
    print("STYPE='\'''\''")
    print("MODEL_UNSET='\'''\''")
    print("BG_STRING='\'''\''")
' 2>/dev/null)"

[ -z "$DESC" ] && exit 0

WARNINGS="${MEM_ADVISORY:-}"
CHECK_IDS=""
PROMPT=$(printf '%s' "$INPUT" | jq -r '.tool_input.prompt // ""' 2>/dev/null || true)

# Check 8: Disjoint file paths — detect 2+ agents dispatched to same output file
OUT_PATH=""
DISPATCH_LOG="/tmp/claude-agent-paths-$PPID"
if [ -n "$PROMPT" ]; then
    OUT_PATH=$(echo "$PROMPT" | grep -oiE '(write|save|output).*(to|path)[^"'\'']*["'\''"]?([~/a-zA-Z0-9_./-]+\.(md|json|txt|py))' | grep -oE '[~/a-zA-Z0-9_./-]+\.(md|json|txt|py)' | head -1 || true)
    if [ -n "$OUT_PATH" ]; then
        if [ -f "$DISPATCH_LOG" ] && grep -qF "$OUT_PATH" "$DISPATCH_LOG" 2>/dev/null; then
            CHECK_IDS="${CHECK_IDS}8,"
            WARNINGS="${WARNINGS}SUBAGENT PATH COLLISION: '$OUT_PATH' was already dispatched to another agent in this session; use unique filenames per agent. "
        fi
    fi
fi

# Check 13: Result-file basename Claude Code refuses for subagent Writes (scans prompt + linked brief)
if [ -n "$PROMPT" ]; then
    CHECK_TEXT="$PROMPT"
    BRIEFS=$(printf '%s' "$PROMPT" | grep -oE '[~/A-Za-z0-9_.-]*/[A-Za-z0-9_./-]+\.md' \
        | grep -iE '(^|/)[^/]*(brief|protocol|instructions|playbook|runbook)[^/]*\.md$' | sort -u | head -3 || true)
    for _brief in $BRIEFS; do
        _brief="${_brief/#\~/$HOME}"
        [ -f "$_brief" ] || _brief="$PWD/$_brief"
        [ -f "$_brief" ] && CHECK_TEXT="$CHECK_TEXT
$(head -c 20000 "$_brief" 2>/dev/null || true)"
    done
    BLOCKED_MD=$(printf '%s' "$CHECK_TEXT" | grep -oiE '[A-Za-z0-9_./~<>-]*\.md\b' | awk -F/ '{print $NF}' \
        | grep -iE '^(report|summary|findings|analysis)[^/]*\.md$' | head -1 || true)
    if [ -n "$BLOCKED_MD" ]; then
        CHECK_IDS="${CHECK_IDS}13,"
        WARNINGS="${WARNINGS}SUBAGENT BLOCKED FILENAME: '$BLOCKED_MD' — Claude Code refuses subagent Writes to REPORT*/SUMMARY*/FINDINGS*/ANALYSIS*.md basenames. Rename the result file (e.g. result_NN.md or <slug>.md). "
    fi
fi

# Check 9: genomics write_json_atomic guidance
if [ -n "$PROMPT" ] && echo "$(pwd)" | grep -q "genomics"; then
    if [ "$(echo "$PROMPT" | grep -c "write_json_atomic" || true)" -eq 0 ] && [ "$(echo "$PROMPT" | grep -ciE '(write|save|output).*(json|file)' || true)" -gt 0 ]; then
        CHECK_IDS="${CHECK_IDS}9,"
        WARNINGS="${WARNINGS}GENOMICS JSON: Use write_json_atomic from json_io, not json.dump(..., fh). "
    fi
fi

# MODEL-GUARD: unset `model` defaults to `opus` (unless agent def pins its own model)
if [ -n "$MODEL_UNSET" ] && [ -n "$STYPE" ]; then
    for _adef in "$PWD/.claude/agents/$STYPE.md" "$HOME/.claude/agents/$STYPE.md"; do
        [ -f "$_adef" ] || continue
        if awk 'NR == 1 && $0 != "---" { exit 1 } NR > 1 && $0 == "---" { exit 1 }
                NR > 1 && /^model:[[:space:]]*[^[:space:]]/ { found = 1; exit 0 }
                END { exit found ? 0 : 1 }' "$_adef"; then
            MODEL_UNSET=""
        fi
        break
    done
fi

# BACKGROUND-GUARD & MODEL-GUARD: evaluate permission_mode strictly in Python from stdin JSON
# (no jq dependency, exact string equality so "auto\n" != "auto", fail closed on parse error).
if [ -n "$MODEL_UNSET" ] || [ -n "$BG_STRING" ]; then
    _MUT_RC=0
    _MUT_OUT=$(printf '%s' "$INPUT" | WARN="$WARNINGS" MODEL_UNSET="$MODEL_UNSET" python3 -c '
import sys, json, os
try:
    data = json.load(sys.stdin)
    if not isinstance(data, dict):
        raise ValueError("non-object payload")
except Exception:
    print(
        "BLOCK [subagent-gate]: could not verify permission_mode from hook payload "
        "(refusing updatedInput to avoid auto-mode sibling denials).",
        file=sys.stderr,
    )
    sys.exit(2)
ti = data.get("tool_input")
if not isinstance(ti, dict):
    ti = {}
warn = (os.environ.get("WARN", "") or "").strip()
if data.get("permission_mode") == "auto":
    fixes = []
    if os.environ.get("MODEL_UNSET"):
        fixes.append("MODEL-GUARD: pass explicit model=\"opus\" (or pin `model:` in the agent definition)")
    background = ti.get("run_in_background")
    if isinstance(background, str):
        coerced = background.strip().lower() == "true"
        fixes.append(f"BACKGROUND-GUARD: pass boolean run_in_background={str(coerced).lower()} instead of string {background!r}")
    msg = (
        "BLOCK [subagent-gate]: Agent input requires explicit fixes "
        "(Claude Code auto mode rejects PreToolUse updatedInput mutations and voids parallel siblings): "
        + "; ".join(fixes)
        + "."
    )
    if warn:
        msg = f"{msg} {warn}"
    print(msg, file=sys.stderr)
    sys.exit(2)
if os.environ.get("MODEL_UNSET"):
    ti["model"] = "opus"
    warn = (warn + " MODEL-GUARD: no model set -> injected model:opus.").strip()
background = ti.get("run_in_background")
if isinstance(background, str):
    coerced = background.strip().lower() == "true"
    ti["run_in_background"] = coerced
    warn = (warn + f" BACKGROUND-GUARD: coerced string run_in_background={background!r} to boolean {str(coerced).lower()}.").strip()
out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": ti}}
if warn:
    out["hookSpecificOutput"]["additionalContext"] = warn
print(json.dumps(out))
') || _MUT_RC=$?
    if [ "$_MUT_RC" -eq 2 ]; then
        ~/Projects/skills/hooks/hook-trigger-log.sh "subagent-gate" "block" "auto-mode:${CHECK_IDS%,}${MODEL_UNSET:+model}${BG_STRING:+bgstring}" 2>/dev/null || true
        exit 2
    fi
    if [ "$_MUT_RC" -ne 0 ] || [ -z "$_MUT_OUT" ]; then
        exit 0
    fi
    [ -n "$OUT_PATH" ] && echo "$OUT_PATH" >> "$DISPATCH_LOG"
    ~/Projects/skills/hooks/hook-trigger-log.sh "subagent-gate" "inject-emit" "checks=${CHECK_IDS%,}${MODEL_UNSET:+model}${BG_STRING:+bgstring}" 2>/dev/null || true
    printf '%s\n' "$_MUT_OUT"
    exit 0
fi

[ -n "$OUT_PATH" ] && echo "$OUT_PATH" >> "$DISPATCH_LOG"
if [ -n "$WARNINGS" ]; then
    ~/Projects/skills/hooks/hook-trigger-log.sh "subagent-gate" "warn" "checks=${CHECK_IDS%,} ${WARNINGS:0:80}" 2>/dev/null || true
    SAFE_WARN=$(echo "$WARNINGS" | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read().strip()))' 2>/dev/null)
    echo "{\"hookSpecificOutput\": {\"hookEventName\": \"PreToolUse\", \"additionalContext\": ${SAFE_WARN}}}"
fi

exit 0
