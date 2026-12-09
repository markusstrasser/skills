#!/usr/bin/env python3
"""Operator-approved log-only switch for behavioral hooks.

State: ~/.claude/hook-log-only.json (override: HOOK_LOG_ONLY_FILE), a map
{"<hook-name>": "<ISO-8601 UTC expiry>"}. Expired entries are ignored; any
read/parse error reads as empty, so hooks act normally. Windows cap at 14 days.

Who honors it: the Bash dispatcher's rewrite/advise gates (pretool-bash-dispatch.py
MANIFEST; a gate result that BLOCKS always runs), and standalone hooks that declare a
module-level `LOG_ONLY_NAME = "<name>"` and call `suppress(name, detail)` at the point
where they would emit their effect. `set` refuses any other name (known_names()), so a
switch can never claim to silence a hook that does not read it. A hook whose effect is
a safety boundary must not opt in.

Hook dirs scanned for LOG_ONLY_NAME: this directory and ~/Projects/agent-infra/scripts/hooks
(override: HOOK_LOG_ONLY_DIRS, os.pathsep-separated). Missing dirs are skipped.

CLI: set <name> [--days N] | clear <name> | list | check <name>
(check exits 0 when log-only, 1 otherwise, for shell hooks).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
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


HERE = Path(__file__).resolve().parent
_DECL_RE = re.compile(r'^LOG_ONLY_NAME = "([a-z0-9-]+)"', re.M)


def _hook_dirs() -> list[Path]:
    env = os.environ.get("HOOK_LOG_ONLY_DIRS")
    if env:
        return [Path(d) for d in env.split(os.pathsep) if d]
    return [HERE, Path.home() / "Projects" / "agent-infra" / "scripts" / "hooks"]


def _manifest_names() -> set[str]:
    path = HERE / "pretool-bash-dispatch.py"
    spec = importlib.util.spec_from_file_location("_hlo_bash_dispatch", path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return {str(g["name"]) for g in mod.MANIFEST}


def known_names() -> set[str]:
    """Names that actually read this switch: dispatcher gates + LOG_ONLY_NAME declarers."""
    names = _manifest_names()
    for d in _hook_dirs():
        if not d.is_dir():
            continue
        for f in d.glob("*.py"):
            try:
                names.update(_DECL_RE.findall(f.read_text(errors="replace")))
            except OSError:
                continue
    return names


def suppress(name: str, detail: str = "") -> bool:
    """True when `name` is log-only: logs a `log-only` trigger row. Any error -> False."""
    try:
        if not is_log_only(name):
            return False
        helper = HERE / "hook-trigger-log.sh"
        if helper.is_file():
            try:
                subprocess.run([str(helper), name, "log-only", detail[:120]],
                               timeout=1.0, capture_output=True, check=False)
            except (OSError, subprocess.SubprocessError):
                pass
        return True
    except Exception:  # noqa: BLE001 — fail open: the hook acts normally
        return False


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
        valid = known_names()
        if a.name not in valid:
            print(f"unknown hook {a.name!r}: it does not read the log-only switch. Valid names:",
                  file=sys.stderr)
            print("\n".join(sorted(valid)), file=sys.stderr)
            return 2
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
