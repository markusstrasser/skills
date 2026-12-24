#!/usr/bin/env bash
# pretool-destructive-git-ref.sh — Warn on destructive git ops with unstable refs
# in multi-agent sessions. ADVISORY-FIRST per advisory-first (fail open).
# Promotion to blocking (exit 2) requires baseline FP measurement.
#
# Triggered: PreToolUse:Bash globally (~/.claude/settings.json)
# Snapshots: the working tree a reset --hard, checkout -- or restore is about to discard.
# Detects: git revert/reset --hard/checkout -- with HEAD or branch-tip arg,
#   when 2+ claude processes are running.
# Rationale: HEAD is not stable under concurrency. See improvement-log
#   2026-04-11 entry "BLIND DESTRUCTIVE GIT REF IN MULTI-AGENT SESSION".
# Limits: regex bypassable via aliases/eval; agents do not use these.

set -uo pipefail

INPUT=$(cat)
COMMAND=$(printf '%s' "$INPUT" | jq -r '(.tool_input.command // "") | .[0:500]' 2>/dev/null || echo "")
[ -z "$COMMAND" ] && exit 0

# Recoverable snapshot before working-tree-destroying ops (steal: Cursor split-to-prs).
# reset --hard / checkout -- / restore destroy uncommitted changes that reflog does NOT
# capture, so a one-off `git stash create` snapshot is the only net for that data-loss case.
# Always-on (not agent-gated): the snapshot is cheap and side-effect-free; fail open.
#
# pretool-bash-dispatch.py resolves which directories the command discards in (cd, -C,
# subshells) and passes them as .snapshot = {dirs: [...], unresolved: bool}. Run directly,
# without that field, only a command that starts with the git call is snapshotted.
snapshot() {
    local root snap ref
    root=$(git -C "$1" rev-parse --show-toplevel 2>/dev/null) || return 0
    snap=$(git -C "$root" stash create "pre-destructive" 2>/dev/null) || return 0
    [ -n "$snap" ] || return 0
    # The hash keeps two snapshots in one second apart: linked worktrees share refs.
    ref="refs/backup/predestruct-$(date +%s)-${snap:0:12}"
    git -C "$root" update-ref "$ref" "$snap" 2>/dev/null || return 0
    echo "SAFETY: working tree of $root snapshotted -> $ref (recover: git -C $(printf '%q' "$root") stash apply $snap)" >&2
    ~/Projects/skills/hooks/hook-trigger-log.sh "destructive-git-ref" "snapshot" "ref=$snap" 2>/dev/null || true
}

if [ "$(printf '%s' "$INPUT" | jq -r 'has("snapshot")' 2>/dev/null)" = "true" ]; then
    while IFS= read -r DIR; do
        [ -n "$DIR" ] && snapshot "$DIR"
    done < <(printf '%s' "$INPUT" | jq -r '.snapshot.dirs[]?' 2>/dev/null)
    if [ "$(printf '%s' "$INPUT" | jq -r '.snapshot.unresolved // false' 2>/dev/null)" = "true" ]; then
        echo "NO SNAPSHOT: this command discards uncommitted changes in a directory the hook could not work out, so nothing was saved there. Use a literal path (git -C <dir> ...) to get a snapshot." >&2
    fi
elif echo "$COMMAND" | head -1 | grep -qE '^[[:space:]]*git[[:space:]]+(reset[[:space:]]+--hard|checkout[[:space:]]+--)'; then
    DIR=$(printf '%s' "$INPUT" | jq -r '.tool_input.workdir // .tool_input.cwd // .cwd // ""' 2>/dev/null)
    snapshot "${DIR:-$PWD}"
fi

# Match: git (revert|reset --hard|checkout --) ... with HEAD/HEAD~N/branch-tip arg
if echo "$COMMAND" | grep -qE '(^|[[:space:]&;|])git[[:space:]]+(revert|reset[[:space:]]+--(hard|mixed)|checkout[[:space:]]+--)[[:space:]]+(HEAD([~^][0-9]*)?|[a-z][a-z0-9_/-]*)([[:space:]]|$)'; then
    AGENT_COUNT=$(pgrep -f 'claude ' 2>/dev/null | wc -l | tr -d ' ')
    if [ "$AGENT_COUNT" -ge 2 ]; then
        echo "ADVISORY: destructive git op with unstable ref in multi-agent session ($AGENT_COUNT agents)." >&2
        echo "HEAD is not stable under concurrency — another agent may have advanced it." >&2
        echo "Recommended: git log --oneline -5  →  pass explicit commit hash." >&2
        echo "Example: git revert 82777db1  (not: git revert HEAD)" >&2
        ~/Projects/skills/hooks/hook-trigger-log.sh "destructive-git-ref" "warn" "agents=$AGENT_COUNT cmd=$(echo "$COMMAND" | head -c 80)" 2>/dev/null || true
    fi
fi
exit 0
