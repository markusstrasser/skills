#!/usr/bin/env python3
"""Operator-approved log-only switch for behavioral hooks.

State: ~/.claude/hook-log-only.json (override: HOOK_LOG_ONLY_FILE), a map
{"<hook-name>": "<ISO-8601 UTC expiry>"}. Expired entries are ignored; any
read/parse error reads as empty, so hooks act normally. Windows cap at 14 days.

Scope: only gates whose effect is advisory or a rewrite honor this. A gate
result that BLOCKS always runs (dispatchers enforce that, not this module).

CLI: set <name> [--days N] | clear <name> | list | check <name>
(check exits 0 when log-only, 1 otherwise, for shell hooks).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_DAYS = 14
DEFAULT_DAYS = 7


def state_path() -> Path:
    return Path(os.environ.get("HOOK_LOG_ONLY_FILE") or Path.home() / ".claude" / "hook-log-only.json")


def _read_raw() -> dict:
    try:
        data = json.loads(state_path().read_text())
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _parse(ts: object) -> datetime | None:
    if not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def active(now: datetime | None = None) -> dict[str, str]:
    """Unexpired entries: name -> ISO expiry. Never raises."""
    try:
        now = now or datetime.now(timezone.utc)
        out = {}
        for name, ts in _read_raw().items():
            dt = _parse(ts)
            # Also ignore entries beyond the cap (hand-edited files).
            if dt and now < dt <= now + timedelta(days=MAX_DAYS, minutes=5):
                out[str(name)] = ts
        return out
    except Exception:
        return {}


def is_log_only(name: str) -> bool:
    return name in active()


def _write(data: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hook_log_only")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("name")
    s.add_argument("--days", type=float, default=DEFAULT_DAYS)
    sub.add_parser("clear").add_argument("name")
    sub.add_parser("list")
    sub.add_parser("check").add_argument("name")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        return 0 if is_log_only(a.name) else 1
    if a.cmd == "list":
        for name, ts in sorted(active().items()):
            print(f"{name}\t{ts}")
        return 0
    data = active()  # drops expired entries on every write
    if a.cmd == "set":
        if not (0 < a.days <= MAX_DAYS):
            print(f"--days must be in (0, {MAX_DAYS}]", file=sys.stderr)
            return 2
        exp = datetime.now(timezone.utc) + timedelta(days=a.days)
        data[a.name] = exp.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        _write(data)
        print(f"{a.name}\tlog-only until {data[a.name]}")
        return 0
    if a.cmd == "clear":
        data.pop(a.name, None)
        _write(data)
        print(f"{a.name}\tcleared")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
