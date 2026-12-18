#!/usr/bin/env bash
# Run shared checks once before any project-specific checks. Every step
# must be installed. The step itself decides whether it applies.
#
# Chains (abort on first failure unless noted):
#   1. pre-commit-no-large-binaries.sh   — reject PDFs / large binaries
#   2. pre-commit-secrets-scan.sh        — gitleaks over staged changes ([DEGRADED] if absent)
#   3. validate-changed-hooks.sh         — staged hook scripts must parse
#   4. pre-commit-protected-paths.sh     — append-only + immutable-data enforcement
#   5. pre-commit-deid-guard.sh          — block subject name/sample-ID in research memos (opt-in)
#
# All are repo-agnostic. Steps 1-3 self-skip when nothing applies; step 4 reads
# <repo-root>/.precommit-guards.env; step 5 self-skips unless <repo-root>/.deid-guard.env
# exists (so only opt-in repos like substrate enforce it). See pre-commit-protected-paths.sh
# for why commit-time enforcement matters (Codex hook firing is unreliable). The de-id step
# specifically covers the auto-`[wip]` checkpoint, which commits via a bare `git commit`
# (no --no-verify) and so cannot be guarded by a PreToolUse-on-commit hook alone.
#
# Exit: 0 pass · 1 block.

set -euo pipefail
# Resolve through symlinks: when installed as a `.git/hooks/pre-commit` SYMLINK,
# BASH_SOURCE[0] is the symlink path whose dirname is .git/hooks/ — NOT where the
# sibling step scripts live. Canonicalizing makes HOOKS_DIR point at the real
# skills/hooks dir, so the step loop actually finds and runs them. (Without this,
# the whole chain silently no-ops under symlink install — substrate did, 2026-06-10
# → 2026-06-29.)
_src="${BASH_SOURCE[0]}"
while [ -L "$_src" ]; do
    _ld="$(cd -P "$(dirname "$_src")" && pwd)"
    _src="$(readlink "$_src")"
    case "$_src" in /*) ;; *) _src="$_ld/$_src" ;; esac
done
HOOKS_DIR="$(cd -P "$(dirname "$_src")" && pwd)"

for step in pre-commit-no-large-binaries.sh pre-commit-secrets-scan.sh validate-changed-hooks.sh pre-commit-protected-paths.sh pre-commit-deid-guard.sh; do
    "$HOOKS_DIR/$step" || exit 1
done
exit 0
