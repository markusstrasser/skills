#!/usr/bin/env python3
"""Reap stale per-session/per-PPID tracker files from the hook state dir.

WHY THIS EXISTS
---------------
Hooks across every repo write one tracker per (session, PPID) into ``/tmp``:
``claude-bash-snapshot-*``, ``claude-write-intent-*``, ``claude-head-snapshot-*``,
``claude-toolcount-*``, ``claude-cost-check-*``, ``claude-tab-error-*``,
``claude-non-agent-*``, ``claude-session-touched-*``. Nothing ever reaped them, and
subagents multiply them (each gets its own PPID).

Measured 2026-07-13: **312,368** such files had accumulated. genomics'
``staged_ownership_guard.py`` runs ``glob.glob()`` over that directory FOUR times per
commit, so every commit paid ~5.6s scanning 312k dirents. After reaping 307k files the
same glob went 1.407s -> 0.008s. The leak is the cost; this module stops it recurring.

SAFETY CONTRACT (do not weaken)
-------------------------------
A tracker grants a session ownership of files it edited. Deleting a *live* session's
tracker would make its own files look "foreign" to the commit guard and block it. So:

1. Never delete a file whose owning PID is still alive.
2. Never delete anything younger than ``MIN_AGE_S`` (60 min). The consuming guard only
   trusts trackers inside a 30-minute window (``RECENT_PPID_GRACE_SECONDS``), so a 60-min
   floor is 2x that: nothing we delete could have changed an ownership decision.
3. Unknown/undecidable PID state => treat as ALIVE and keep. Fail safe, never destructive.
   A digit run that cannot be a PID (a UUID whose last group is all digits, e.g.
   ``claude-postcompact-<uuid>``) is not an owner: keep the file, never abort the scan.
   On 2026-11-25 such a name reached ``os.kill``, raised OverflowError, and
   ``maybe_reap`` swallowed it, so every scan died partway and ~99k PID trackers piled up.

Two families carry no PID and get their own rules:

4. Per-tool-call snapshots (``claude-bash-snapshot-<session>-<toolu_|call_|repl_|exec->…``,
   written by genomics' pretool-bash-snapshot.sh) are read only by the PostToolUse hook of
   the same call. No tool call outlives 2 h (the longest shell timeout is 7,200,000 ms), so
   one older than ``SNAPSHOT_MAX_AGE_S`` has no reader left. Age alone decides.
5. Session-start files (``session-baseline-*``, ``session-base-sha-*``, ``session-harness*``,
   written by ~/.claude/hooks/session-phases) carry the session-start mtime, so age alone
   would delete a live multi-day session's baseline. They are reaped only when older than
   ``SESSION_MAX_AGE_S`` AND no Claude or Codex transcript for that session id changed in
   that window. If the transcript scan fails or finds no live transcript at all, none
   are reaped (rule 3). Their readers
   (stop-uncommitted-warn.sh, stop-research-gate.sh, sessionend-log.sh) treat a missing file
   as "no baseline" and fall back safely.

Throttled: at most one scan per ``THROTTLE_S`` (stamp file), so the per-tool-call cost is
a single ``stat()``. Fail-open: any error is swallowed; a reaper must never break a tool call.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time

THROTTLE_S = 600  # scan at most once every 10 minutes
MIN_AGE_S = 3600  # never touch anything younger than 60 min (2x the guard's 30-min window)
STAMP_NAME = ".claude-tracker-reap-stamp"
# 1-7 digits: macOS caps PIDs at 99999, Linux at 4194304. A longer run is a UUID tail.
PID_SUFFIX = re.compile(r"-(\d{1,7})(?:\.txt)?$")
SNAPSHOT_MAX_AGE_S = 2 * 3600
SESSION_MAX_AGE_S = 24 * 3600
TOOL_CALL_SNAPSHOT = re.compile(r"^claude-bash-snapshot-.+-(?:toolu_|call_|repl_|exec-)[A-Za-z0-9_-]+\.txt$")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
SESSION_FILE = re.compile(rf"^session-(?:baseline|base-sha|harness)-(?:.*-)?({_UUID})\.txt$")
TRANSCRIPT_ID = re.compile(rf"({_UUID})\.jsonl$")
TRANSCRIPT_ROOTS = (
    os.path.expanduser("~/.claude/projects"),  # <project>/<session>.jsonl
    os.path.expanduser("~/.codex/sessions"),  # YYYY/MM/DD/rollout-<ts>-<session>.jsonl
)


def _pid_alive(pid: int) -> bool:
    """True if ``pid`` exists. Conservative: anything undecidable counts as alive."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    except OSError:
        return True  # undecidable -> never delete
    except (OverflowError, ValueError):
        return True  # not a PID at all -> never delete
    return True


def _live_sessions(now: float, roots=TRANSCRIPT_ROOTS, window_s: int = SESSION_MAX_AGE_S):
    """Session ids whose transcript changed within ``window_s``; None if undecidable.

    An unreadable tree, or no live transcript at all, is undecidable: the session running
    this hook always has one, so an empty set means the scan saw nothing it should have.
    Claude transcripts sit one level down (<project>/<session>.jsonl), so the walk does not
    descend into session dirs (tool results, subagents).
    """
    live: set[str] = set()

    def fail(error: OSError) -> None:
        raise error

    try:
        for root in roots:
            if not os.path.isdir(root):
                continue
            shallow = root.rstrip("/").endswith("/.claude/projects")
            for dirpath, dirs, files in os.walk(root, onerror=fail):
                if shallow and dirpath != root:
                    dirs[:] = []
                for name in files:
                    match = TRANSCRIPT_ID.search(name)
                    if match is None:
                        continue
                    try:
                        if now - os.path.getmtime(os.path.join(dirpath, name)) < window_s:
                            live.add(match.group(1))
                    except OSError:
                        continue
    except OSError:
        return None
    return live or None


def _throttled(state_dir: str, now: float) -> bool:
    """True if a reap ran within THROTTLE_S. Claims the stamp when it returns False."""
    stamp = os.path.join(state_dir, STAMP_NAME)
    try:
        if now - os.path.getmtime(stamp) < THROTTLE_S:
            return True
    except OSError:
        pass  # no stamp yet -> first run
    # Claim the window BEFORE scanning so concurrent hooks don't all scan.
    try:
        with open(stamp, "w") as handle:
            handle.write(str(int(now)))
    except OSError:
        return True  # can't claim -> don't scan
    return False


def _family(name: str, age: float, live_sessions) -> str | None:
    """The family to reap ``name`` under, or None to keep it."""
    if name.startswith("claude-"):
        if TOOL_CALL_SNAPSHOT.match(name):
            return "tool-call-snapshot" if age >= SNAPSHOT_MAX_AGE_S else None  # rule 4
        match = PID_SUFFIX.search(name)
        if match is None or _pid_alive(int(match.group(1))):
            return None  # rules 1 and 3
        return "dead-pid-tracker"
    if name.startswith("session-"):
        match = SESSION_FILE.match(name)
        if match is None or live_sessions is None or age < SESSION_MAX_AGE_S:
            return None
        return None if match.group(1) in live_sessions else "session-start"  # rule 5
    return None


def reap(
    state_dir: str = "/tmp",
    *,
    min_age_s: int = MIN_AGE_S,
    dry_run: bool = False,
    counts: dict[str, int] | None = None,
    transcript_roots=TRANSCRIPT_ROOTS,
) -> int:
    """Unlink stale trackers (rules 1-5). Returns the count; ``counts`` gets it per family."""
    now = time.time()
    removed = 0
    live_sessions = None
    try:
        entries = os.scandir(state_dir)
    except OSError:
        return 0
    with entries:
        for entry in entries:
            name = entry.name
            if not name.startswith(("claude-", "session-")):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                age = now - entry.stat(follow_symlinks=False).st_mtime
                if age < min_age_s:
                    continue  # rule 2: too young to touch
                if name.startswith("session-") and live_sessions is None:
                    live_sessions = _live_sessions(now, transcript_roots)
                family = _family(name, age, live_sessions)
                if family is None:
                    continue
                if not dry_run:
                    os.unlink(entry.path)
            except (OSError, OverflowError, ValueError):
                continue  # one bad entry must never end the scan
            removed += 1
            if counts is not None:
                counts[family] = counts.get(family, 0) + 1
    return removed


def maybe_reap(state_dir: str = "/tmp") -> int:
    """Throttled reap for hook call sites. Never raises."""
    try:
        if _throttled(state_dir, time.time()):
            return 0
        return reap(state_dir)
    except Exception:
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", default=os.environ.get("CLAUDE_HOOK_STATE_DIR", "/tmp"))
    parser.add_argument("--apply", action="store_true", help="actually unlink (default: dry-run)")
    args = parser.parse_args(argv)

    counts: dict[str, int] = {}
    count = reap(args.state_dir, dry_run=not args.apply, counts=counts)
    verb = "unlinked" if args.apply else "would unlink (dry-run)"
    print(f"reap-stale-trackers: {verb} {count} stale file(s) in {args.state_dir}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
