#!/usr/bin/env bash
# pretool-git-stash-guard.sh — PreToolUse(Bash) hook.
# Gov-ID: hook:git-stash-guard
# goal: a bare `git stash` in a checkout shared with a live peer sweeps the
#       PEER's uncommitted work, and a bare `git stash pop` / `git stash apply`
#       (without an explicit `stash@{N}` ref) can apply a peer's entry from
#       ANOTHER worktree even when no peer shares this cwd (`refs/stash` is
#       shared across all linked worktrees). ~/.claude/CLAUDE.md <git_rules>
#       bans bare `git stash` and bare `git stash pop` / `apply`, allowing
#       `git stash list/show`, path-limited `git stash push -- <paths>`, and
#       explicit-ref `git stash pop/apply stash@{N}`.
# verifier: skills/hooks/test_pretool_git_stash_guard.py + test_bash_dispatch.py
# blast_radius: shared
#
# Blocking contract: exit 2 with a message on stderr re-prompts the model.
# Exit 0 (silent) = allow (safe read-only list/show, path-limited push -- <paths>,
# or explicit-ref pop/apply stash@{N}).
# Bare `git stash pop` / `git stash apply` ALWAYS blocks (exit 2), regardless of
# peer count in this checkout, because refs/stash is shared across all worktrees.
# Other unsafe stash forms (bare `git stash`, `push` without `-- <paths>`,
# `drop`/`clear`) remain peer-gated (block with peer >= 1, advisory when solo).
#
# NOTE: no `trap 'exit 0' ERR` here — it would swallow Python's exit 2.

INPUT=$(cat)

VERDICT=$(python3 - "$INPUT" <<'PY'
import sys, json, re, shlex

try:
    data = json.loads(sys.argv[1])
except Exception:
    sys.exit(0)

cmd = (data.get("tool_input", {}) or {}).get("command", "")
if not cmd or "stash" not in cmd:
    sys.exit(0)

segments = re.split(r"&&|\|\||;|\||\n", cmd)


def stash_call(seg: str):
    """Return (is_git_stash, subcommand_args) for a segment, or (False, None)."""
    seg = seg.strip()
    try:
        parts = shlex.split(seg)
    except ValueError:
        if re.match(r"(?:[A-Za-z_]\w*=\S+\s+)*git\s+(-\S+\s+)*stash\b", seg):
            return True, None
        return False, None
    i = 0
    while i < len(parts) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", parts[i]):
        i += 1
    if i >= len(parts) or parts[i] != "git":
        return False, None
    j = i + 1
    while j < len(parts) and parts[j].startswith("-"):
        j += 2 if parts[j] in ("-C", "-c") else 1
    if j >= len(parts) or parts[j] != "stash":
        return False, None
    return True, parts[j + 1:]


_READONLY_STASH_SUBCMDS = {"list", "show"}
_STASH_REF_RE = re.compile(r"^(?:refs/)?stash@\{\d+\}$")


def classify_stash(args) -> str:
    """Classify a `git stash` invocation as:
      - 'safe': list/show, path-limited push/save -- <paths>, or pop/apply with explicit stash@{N} ref.
      - 'always_block_pop_apply': bare pop/apply without explicit stash@{N} ref (shared across worktrees!).
      - 'peer_gated': bare `git stash`, unscoped push/save, drop/clear/branch/create/store, or unparseable.
    """
    if args is None or not args:
        return "peer_gated"
    sub = args[0]
    if sub in _READONLY_STASH_SUBCMDS:
        return "safe"
    if sub in ("push", "save"):
        if "--" in args[1:]:
            dd = args.index("--", 1)
            if any(tok.strip() for tok in args[dd + 1:]):
                return "safe"
        return "peer_gated"
    if sub in ("pop", "apply"):
        rest = args[1:]
        positionals = [tok for tok in rest if not tok.startswith("-")]
        if any(_STASH_REF_RE.fullmatch(tok) for tok in positionals):
            return "safe"
        return "always_block_pop_apply"
    return "peer_gated"


verdict = "SAFE"
for seg in segments:
    hit, args = stash_call(seg)
    if not hit:
        continue
    cls = classify_stash(args)
    if cls == "always_block_pop_apply":
        verdict = "BARE_POP_APPLY"
        break
    if cls == "peer_gated":
        verdict = "PEER_GATED"

if verdict != "SAFE":
    print(verdict)
sys.exit(0)
PY
)
rc=$?

if [ "$rc" -ne 0 ] || [ -z "$VERDICT" ]; then
    exit 0
fi

if [ "$VERDICT" = "BARE_POP_APPLY" ]; then
    ~/Projects/skills/hooks/hook-trigger-log.sh "git-stash-guard" "block" \
        "bare_pop_apply cmd=$(printf '%s' "$INPUT" | python3 -c 'import sys,json
try:
    print(((json.load(sys.stdin).get("tool_input",{}) or {}).get("command") or "")[:80])
except Exception:
    print("")' 2>/dev/null)" 2>/dev/null || true

    cat >&2 <<MSG
BLOCK: bare \`git stash pop\` / \`git stash apply\` without an explicit \`stash@{N}\`
ref is banned (global <git_rules>) — \`refs/stash\` is shared across ALL linked
worktrees of a repository, so a bare pop/apply silently pops or conflicts with a
peer worktree's stash entry even when no peer shares your current directory.

Use this exact safe sequence instead:
  1. Inspect entries first: \`git stash list\` (and \`git stash show -p stash@{N}\`)
  2. Pop/apply by explicit ref: \`git stash pop stash@{N}\` or \`git stash apply stash@{N}\`
MSG
    exit 2
fi

# Rare path only: a peer-gated `git stash` subcommand was seen.
HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PEER_SESSION_COUNT_BIN="${PEER_SESSION_COUNT_BIN:-$HOOK_DIR/peer-session-count.sh}"
CWD=$(printf '%s' "$INPUT" | python3 -c 'import sys,json
try:
    d=json.load(sys.stdin)
    print((d.get("tool_input",{}) or {}).get("workdir") or d.get("cwd") or "")
except Exception:
    print("")' 2>/dev/null)
[ -z "$CWD" ] && CWD="$PWD"
PEER_COUNT=$("$PEER_SESSION_COUNT_BIN" "$CWD" 2>/dev/null || echo 0)
[[ "$PEER_COUNT" =~ ^[0-9]+$ ]] || PEER_COUNT=0

if [ "$PEER_COUNT" -lt 1 ]; then
    python3 -c 'import json; print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "git-stash-guard: bare `git stash` is tree-wide and cannot be path-limited by default (no peer detected right now, so this is allowed) — prefer `git stash push -- <paths>` (and pop by ref `git stash pop stash@{N}`) so it stays safe across peers and worktrees (global <git_rules>)."}}))'
    exit 0
fi

~/Projects/skills/hooks/hook-trigger-log.sh "git-stash-guard" "block" \
    "peers=$PEER_COUNT cmd=$(printf '%s' "$INPUT" | python3 -c 'import sys,json
try:
    print(((json.load(sys.stdin).get("tool_input",{}) or {}).get("command") or "")[:80])
except Exception:
    print("")' 2>/dev/null)" 2>/dev/null || true

cat >&2 <<MSG
BLOCK: bare \`git stash\` (or unscoped push/drop/clear) is banned in a checkout
with $PEER_COUNT live peer Claude session(s) sharing it (global <git_rules>).
\`git stash\` is tree-wide and silently rips a peer's in-flight edits out from
under a live session.

Safe alternatives:
  - \`git stash push -- <your-paths>\`   (path-limited to files you own — ALWAYS allowed)
  - \`git stash pop stash@{N}\`          (explicit ref after \`git stash list\` — ALWAYS allowed)
  - a git worktree for the A/B you're trying to do
  - \`git show HEAD:<file>\`             (read the committed version without touching the tree)

If you already ran a bare stash: do NOT resolve a peer's conflict yourself —
\`git checkout HEAD -- <file>\` to clear it, leave their stash entry intact,
save \`git stash show -p\` to a patch outside git, and tell the operator.
MSG
exit 2
