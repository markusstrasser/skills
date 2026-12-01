#!/usr/bin/env bash
# userprompt-gate-digest.sh — wrapper; logic in userprompt-gate-digest.py. Fail-open.
exec python3 "$(dirname "$0")/userprompt-gate-digest.py" 2>/dev/null || exit 0
