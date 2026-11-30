#!/usr/bin/env bash
# prepare-commit-msg hook: auto-append Session-ID trailer to every commit.
# Stamps only the committing process's own session id. Without one it adds no trailer:
# the shared .claude/current-session-id names whichever session started last, not the
# committer (2026-11-30: an agy commit, f4d27cb909 in genomics, carried a peer Claude id).
# Skips if trailer already present, merge commits, or no process session ID.

COMMIT_MSG_FILE="$1"
COMMIT_SOURCE="$2"  # message, template, merge, squash, commit (amend)

# Skip merge commits
[ "$COMMIT_SOURCE" = "merge" ] && exit 0

# Skip if Session-ID already in message
grep -q "^Session-ID:" "$COMMIT_MSG_FILE" && exit 0

# Find session ID from the committing process only, in this order:
#   $CLAUDE_SESSION_ID             Claude's Bash tool shell (it also has the next one, same value)
#   $CLAUDE_CODE_SESSION_ID        Claude hook processes, which lack the first (probed 2026-09-21),
#                                  e.g. a Stop-hook auto-checkpoint commit
#   $CODEX_THREAD_ID               Codex
#   $ANTIGRAVITY_CONVERSATION_ID   agy (Gemini Antigravity CLI) child shells; equals the
#                                  conversation id under ~/.gemini/antigravity-cli/conversations/
# All are race-immune: they belong to this process and no peer can change them.
# .claude/current-session-id is a SINGLE file shared by every concurrent agent, so reading
# it stamps a peer's id whenever another session started after this one. No fallback.
SID=""
PROCESS_SID="${CLAUDE_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-${ANTIGRAVITY_CONVERSATION_ID:-}}}}"
if [ -n "$PROCESS_SID" ]; then
    SID=$(printf '%s' "$PROCESS_SID" | tr -d '[:space:]')
fi

# No process session ID — add no trailer rather than a borrowed one
[ -z "$SID" ] && exit 0

# Append trailer. Git trailers need a blank line separator if body exists.
# Check if file already ends with a trailer block (key: value pattern)
if tail -1 "$COMMIT_MSG_FILE" | grep -qE '^[A-Za-z][-A-Za-z]*:'; then
    # Already in trailer block — just append
    echo "Session-ID: $SID" >> "$COMMIT_MSG_FILE"
else
    # Add blank line then trailer
    echo "" >> "$COMMIT_MSG_FILE"
    echo "Session-ID: $SID" >> "$COMMIT_MSG_FILE"
fi

exit 0
