#!/usr/bin/env python3
"""Shared atomic quota-state cache (`~/.claude/cache/quota-state.json`).

Tracks active provider/seat rate-limit (429) and plan-exhaustion (exit 6)
windows with auto-expiring `resets_at` timestamps and transport-only fallback
hints (never silently downgrading model quality).

Schema (top-level JSON object):
    {
      "<seat_or_provider>": {
        "status": "exhausted" | "rate_limited",
        "reason": "<compact single-line reason>",
        "updated_at": "<ISO-8601 UTC>",
        "resets_at": "<ISO-8601 UTC or null>",
        "fallback_hint": "<transport fallback hint>"
      }
    }

Stdlib-only, fail-open on unwritable cache paths, atomic via fcntl + temp rename.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc

DEFAULT_RATE_LIMIT_TTL_S = 15 * 60       # 15m fallback TTL if no reset time parsed
DEFAULT_EXHAUSTED_TTL_S = 2 * 60 * 60    # 2h fallback TTL if no reset time parsed
MAX_RESET_HORIZON_S = 8 * 86400          # 8d cap (weekly limits + tz margin)
MAX_REASON_CHARS = 180
MAX_HINT_CHARS = 120

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_TZ_ABBREV = {
    "UTC": UTC,
    "GMT": UTC,
    "Z": UTC,
    "PST": timezone(timedelta(hours=-8)),
    "PDT": timezone(timedelta(hours=-7)),
    "MST": timezone(timedelta(hours=-7)),
    "MDT": timezone(timedelta(hours=-6)),
    "CST": timezone(timedelta(hours=-6)),
    "CDT": timezone(timedelta(hours=-5)),
    "EST": timezone(timedelta(hours=-5)),
    "EDT": timezone(timedelta(hours=-4)),
}

_ISO_TS_RE = re.compile(
    r"\b(?:resets?(?:[_ ]?(?:at|on))?|try\s+again(?:\s+(?:at|after))?|retry(?:\s+(?:at|after))?|"
    r"available(?:\s+(?:at|after))?|until|cooldown\s+until)\s*[:=]?\s*"
    r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\b",
    re.IGNORECASE,
)
_REL_DURATION_RE = re.compile(
    r"\b(?:retry(?:\s+after|\s+in)?|try\s+again\s+in|resets?\s+in|after|in)\s+"
    r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b",
    re.IGNORECASE,
)
_MONTH_DAY_TIME_RE = re.compile(
    r"\b(?:resets?|try\s+again|available|until)\s+(?:on\s+|at\s+)?"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(?:at\s+)?"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(?([A-Za-z_/+0-9-]+)\)?)?",
    re.IGNORECASE,
)
_CLOCK_TIME_RE = re.compile(
    r"\b(?:resets?(?:\s+at)?|try\s+again(?:\s+at)?|until)\s+"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(?([A-Za-z_/+0-9-]+)\)?)?",
    re.IGNORECASE,
)


def default_quota_state_path() -> Path:
    """Resolve canonical quota-state.json path (honors test/env overrides)."""
    explicit = os.environ.get("QUOTA_STATE_PATH") or os.environ.get("LLMX_QUOTA_STATE_PATH")
    if explicit:
        return Path(explicit)
    cache_dir = Path(os.environ.get("CLAUDE_CACHE_DIR", Path.home() / ".claude" / "cache"))
    return cache_dir / "quota-state.json"


def _now_dt(now: datetime | float | None = None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if isinstance(now, (int, float)):
        return datetime.fromtimestamp(float(now), tz=UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_timestamp(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _resolve_tz(token: str | None, fallback_tz: Any) -> Any:
    if not token:
        return fallback_tz
    cleaned = token.strip().strip("()")
    if not cleaned:
        return fallback_tz
    up = cleaned.upper()
    if up in _TZ_ABBREV:
        return _TZ_ABBREV[up]
    if "/" in cleaned and not cleaned.startswith("/") and ".." not in cleaned and "\\" not in cleaned:
        try:
            return ZoneInfo(cleaned)
        except (ZoneInfoNotFoundError, ValueError, OSError, OverflowError):
            return fallback_tz
    return fallback_tz


def _clamp_reset(dt: datetime | None, now_utc: datetime) -> str | None:
    if dt is None:
        return None
    try:
        dt_utc = dt.astimezone(UTC)
    except (ValueError, OSError, OverflowError):
        return None
    if now_utc < dt_utc <= now_utc + timedelta(seconds=MAX_RESET_HORIZON_S):
        return _iso_utc(dt_utc)
    return None


def _to_24h(hour: int, ampm: str | None) -> int | None:
    if ampm:
        ap = ampm.lower()
        if not (1 <= hour <= 12):
            return None
        if ap == "am":
            return 0 if hour == 12 else hour
        return 12 if hour == 12 else hour + 12
    if 0 <= hour <= 23:
        return hour
    return None


def parse_reset_timestamp(
    text: str,
    *,
    now: datetime | float | None = None,
    local_tz: Any | None = None,
) -> str | None:
    """Extract a reset timestamp from provider error text and return ISO-8601 UTC."""
    if not text:
        return None
    now_utc = _now_dt(now)
    tz_default = local_tz if local_tz is not None else datetime.now().astimezone().tzinfo or UTC

    for m_iso in _ISO_TS_RE.finditer(text):
        clamped = _clamp_reset(parse_iso_timestamp(m_iso.group(1)), now_utc)
        if clamped is not None:
            return clamped

    m_rel = _REL_DURATION_RE.search(text)
    if m_rel:
        try:
            val = float(m_rel.group(1))
            unit = m_rel.group(2).lower()
            if unit.startswith("s"):
                delta = timedelta(seconds=val)
            elif unit.startswith("m"):
                delta = timedelta(minutes=val)
            else:
                delta = timedelta(hours=val)
            clamped = _clamp_reset(now_utc + delta, now_utc)
            if clamped is not None:
                return clamped
        except (ValueError, OverflowError):
            pass

    m_md = _MONTH_DAY_TIME_RE.search(text)
    if m_md:
        month = _MONTHS.get(m_md.group(1).lower())
        day = int(m_md.group(2))
        hour_raw = int(m_md.group(3))
        minute_str = m_md.group(4)
        ampm = m_md.group(5)
        tz_tok = m_md.group(6)
        if minute_str is not None or ampm is not None:
            minute = int(minute_str or 0)
            hour = _to_24h(hour_raw, ampm)
            if month and hour is not None and 0 <= minute <= 59:
                tz = _resolve_tz(tz_tok, tz_default)
                ref = now_utc.astimezone(tz)
                for year in (ref.year, ref.year + 1):
                    try:
                        cand = datetime(year, month, day, hour, minute, tzinfo=tz)
                    except (ValueError, OverflowError):
                        continue
                    clamped = _clamp_reset(cand, now_utc)
                    if clamped is not None:
                        return clamped

    m_clk = _CLOCK_TIME_RE.search(text)
    if m_clk:
        hour_raw = int(m_clk.group(1))
        minute_str = m_clk.group(2)
        ampm = m_clk.group(3)
        tz_tok = m_clk.group(4)
        # Require either ":MM" or "am/pm" so bare numbers like "resets 5" don't false-match.
        if minute_str is not None or ampm is not None:
            minute = int(minute_str or 0)
            hour = _to_24h(hour_raw, ampm)
            if hour is not None and 0 <= minute <= 59:
                tz = _resolve_tz(tz_tok, tz_default)
                ref = now_utc.astimezone(tz)
                cand = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if cand <= ref:
                    cand = cand + timedelta(days=1)
                clamped = _clamp_reset(cand, now_utc)
                if clamped is not None:
                    return clamped

    return None


def normalize_seat_key(provider: str = "", model: str = "", seat: str = "") -> str:
    """Canonical seat key (`provider/model` or `provider`)."""
    if seat.strip():
        return seat.strip()
    prov = (provider or "").strip().lower()
    mod = (model or "").strip().lower()
    if prov and mod and mod != prov:
        return f"{prov}/{mod}"
    return prov or mod or "unknown"


def suggest_fallback_hint(
    seat: str,
    *,
    provider: str = "",
    model: str = "",
    detail: str = "",
) -> str:
    """Return a transport-only fallback hint (NEVER suggests downgrading model quality)."""
    low_prov = f"{provider} {seat.split('/', 1)[0]}".lower()
    low_seat = f"{seat} {provider} {model}".lower()
    low_detail = (detail or "").lower()
    if "agy" in low_prov or "agy" in low_seat:
        if "claude" in low_seat or "opus" in low_seat or "fable" in low_seat or "sonnet" in low_seat:
            return "agy Claude 429; route via llmx claude-cli sub"
        return "agy consumer quota exhausted; wait for reset (no silent API billing)"
    if "claude-cli" in low_prov or "claude-cli" in low_seat:
        return "Claude sub limit hit; wait for reset"
    if "codex" in low_prov or "codex" in low_seat:
        return "Codex sub limit hit; wait for reset"
    if any(tok in low_prov for tok in ("openrouter", "anthropic-direct", "openai", "google", "api")):
        if "spending cap" in low_detail or "spend cap" in low_detail or "billing" in low_detail:
            return "metered API cap/billing exhausted; stay on $0 subscription CLI"
        return "metered API limit hit; prefer $0 subscription CLI route"
    if "claude" in low_seat and "api" not in low_seat and "direct" not in low_seat:
        return "Claude sub limit hit; wait for reset"
    if any(tok in low_seat for tok in ("openai", "google", "anthropic-direct", "openrouter", "api")):
        if "spending cap" in low_detail or "spend cap" in low_detail or "billing" in low_detail:
            return "metered API cap/billing exhausted; stay on $0 subscription CLI"
        return "metered API limit hit; prefer $0 subscription CLI route"
    return "wait for reset or check /model-guide"


def _effective_expiry(entry: dict[str, Any]) -> datetime | None:
    resets = parse_iso_timestamp(entry.get("resets_at"))
    if resets is not None:
        return resets
    updated = parse_iso_timestamp(entry.get("updated_at"))
    if updated is None:
        return None
    status = str(entry.get("status") or "").lower()
    ttl_s = DEFAULT_RATE_LIMIT_TTL_S if status == "rate_limited" else DEFAULT_EXHAUSTED_TTL_S
    return updated + timedelta(seconds=ttl_s)


def is_entry_active(entry: dict[str, Any], *, now: datetime | float | None = None) -> bool:
    """Return True iff the quota entry has not yet expired."""
    if not isinstance(entry, dict):
        return False
    now_utc = _now_dt(now)
    resets = parse_iso_timestamp(entry.get("resets_at"))
    if resets is not None:
        return now_utc < resets
    updated = parse_iso_timestamp(entry.get("updated_at"))
    if updated is None:
        return False
    status = str(entry.get("status") or "").lower()
    ttl_s = DEFAULT_RATE_LIMIT_TTL_S if status == "rate_limited" else DEFAULT_EXHAUSTED_TTL_S
    return now_utc < (updated + timedelta(seconds=ttl_s))


def _load_raw(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    # Support both canonical top-level {seat: {...}} and legacy wrapped {"seats": {...}}
    source = data.get("seats") if (isinstance(data.get("seats"), dict) and "status" not in data.get("seats", {})) else data
    out: dict[str, dict[str, Any]] = {}
    for k, v in source.items():
        if isinstance(k, str) and isinstance(v, dict) and "status" in v:
            out[k] = v
    return out


def read_active_quota_state(
    path: Path | str | None = None,
    *,
    now: datetime | float | None = None,
) -> dict[str, dict[str, Any]]:
    """Read non-expired quota-state entries (fail-open -> {} on errors)."""
    target = Path(path) if path is not None else default_quota_state_path()
    now_utc = _now_dt(now)
    raw = _load_raw(target)
    return {k: v for k, v in raw.items() if is_entry_active(v, now=now_utc)}


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def record_quota_event(
    seat: str = "",
    *,
    status: str = "exhausted",
    reason: str = "",
    resets_at: str | None = None,
    fallback_hint: str | None = None,
    provider: str = "",
    model: str = "",
    path: Path | str | None = None,
    now: datetime | float | None = None,
) -> dict[str, Any] | None:
    """Atomically record a seat exhaustion/rate-limit event, pruning expired entries.

    Fail-open: returns None if the cache file/directory cannot be written.
    """
    target = Path(path) if path is not None else default_quota_state_path()
    now_utc = _now_dt(now)
    seat_key = normalize_seat_key(provider=provider, model=model, seat=seat)
    norm_status = "rate_limited" if status == "rate_limited" else "exhausted"
    clean_reason = " ".join((reason or "").split())[:MAX_REASON_CHARS]
    resolved_reset = parse_iso_timestamp(resets_at) if resets_at else None
    reset_iso = (
        _iso_utc(resolved_reset)
        if resolved_reset is not None
        else parse_reset_timestamp(reason or "", now=now_utc)
    )
    hint = (
        " ".join(fallback_hint.split())[:MAX_HINT_CHARS]
        if fallback_hint is not None
        else suggest_fallback_hint(seat_key, provider=provider, model=model, detail=clean_reason)
    )
    entry: dict[str, Any] = {
        "status": norm_status,
        "reason": clean_reason or norm_status,
        "updated_at": _iso_utc(now_utc),
        "resets_at": reset_iso,
        "fallback_hint": hint,
    }
    lock_path = target.with_name(f"{target.name}.lock")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+", encoding="utf-8") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                current = _load_raw(target)
                active = {k: v for k, v in current.items() if is_entry_active(v, now=now_utc)}
                existing = active.get(seat_key)
                if existing is not None:
                    ex_status = str(existing.get("status") or "").lower()
                    ex_exp = _effective_expiry(existing)
                    new_exp = _effective_expiry(entry)
                    # Never let a transient 429 downgrade an active exhausted entry with a shorter/missing reset.
                    if ex_status == "exhausted" and norm_status == "rate_limited":
                        if entry["resets_at"] is None or (ex_exp is not None and (new_exp is None or new_exp <= ex_exp)):
                            return existing
                    # Preserve a known later reset timestamp when an incoming same-status event lacks one.
                    if ex_status == norm_status and entry["resets_at"] is None and existing.get("resets_at"):
                        if ex_exp is not None and (new_exp is None or ex_exp > new_exp):
                            entry["resets_at"] = existing["resets_at"]
                active[seat_key] = entry
                _atomic_write_json(target, active)
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        return entry
    except OSError:
        return None


def clear_quota_event(
    seat: str,
    *,
    path: Path | str | None = None,
    now: datetime | float | None = None,
) -> bool:
    """Remove a seat (or '*' / 'all' for all entries). Returns True if removed."""
    target = Path(path) if path is not None else default_quota_state_path()
    if not target.exists():
        return False
    now_utc = _now_dt(now)
    lock_path = target.with_name(f"{target.name}.lock")
    try:
        with lock_path.open("a+", encoding="utf-8") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                current = _load_raw(target)
                if seat in ("*", "all"):
                    if not current:
                        return False
                    _atomic_write_json(target, {})
                    return True
                active = {k: v for k, v in current.items() if is_entry_active(v, now=now_utc)}
                removed = seat in current
                active.pop(seat, None)
                if removed or len(active) != len(current):
                    _atomic_write_json(target, active)
                return removed
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        return False


def format_active_quota_line(
    path: Path | str | None = None,
    *,
    now: datetime | float | None = None,
    max_items: int = 3,
) -> str:
    """Return 1 compact summary line for active exhausted/rate-limited seats, or '' when healthy."""
    active = read_active_quota_state(path, now=now)
    if not active:
        return ""
    now_utc = _now_dt(now)
    items: list[str] = []
    # Prioritize exhausted over transient rate_limited, then most recently updated.
    ordered = sorted(
        active.items(),
        key=lambda kv: (0 if kv[1].get("status") == "exhausted" else 1, kv[0]),
    )
    for seat, info in ordered[:max_items]:
        st = str(info.get("status") or "exhausted")
        resets_dt = parse_iso_timestamp(info.get("resets_at"))
        parts: list[str] = []
        if resets_dt is not None:
            rem_min = max(1, int((resets_dt - now_utc).total_seconds() // 60))
            parts.append(f"resets {resets_dt.strftime('%H:%MZ')} (~{rem_min}m)")
        hint = str(info.get("fallback_hint") or "").strip()
        if hint:
            parts.append(hint)
        detail = f" ({'; '.join(parts)})" if parts else ""
        items.append(f"{seat}={st}{detail}")
    extra = len(ordered) - len(items)
    suffix = f" (+{extra} more)" if extra > 0 else ""
    return "Quota active: " + " | ".join(items) + suffix


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect or update ~/.claude/cache/quota-state.json")
    ap.add_argument("--path", default="", help="Override quota-state.json path.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output.")
    ap.add_argument("--record", default="", metavar="SEAT", help="Record an event for SEAT.")
    ap.add_argument("--status", choices=("exhausted", "rate_limited"), default="exhausted")
    ap.add_argument("--reason", default="", help="Reason text (also parsed for reset time).")
    ap.add_argument("--resets-at", default="", help="Explicit ISO-8601 reset timestamp.")
    ap.add_argument("--fallback-hint", default=None, help="Explicit transport fallback hint.")
    ap.add_argument("--clear", default="", metavar="SEAT", help="Clear SEAT (or 'all').")
    args = ap.parse_args(argv)

    target = Path(args.path) if args.path else default_quota_state_path()

    if args.record:
        entry = record_quota_event(
            args.record,
            status=args.status,
            reason=args.reason,
            resets_at=args.resets_at or None,
            fallback_hint=args.fallback_hint,
            path=target,
        )
        if entry is None:
            print(f"[DEGRADED] could not write quota state to {target}", file=sys.stderr)
            return 1
        print(json.dumps({args.record: entry}, indent=2) if args.json else f"recorded {args.record}: {entry['status']}")
        return 0

    if args.clear:
        removed = clear_quota_event(args.clear, path=target)
        if args.json:
            print(json.dumps({"cleared": args.clear, "removed": removed}))
        else:
            print(f"{'cleared' if removed else 'not present'}: {args.clear}")
        return 0

    active = read_active_quota_state(target)
    if args.json:
        print(json.dumps(active, indent=2, sort_keys=True))
    else:
        line = format_active_quota_line(target)
        print(line if line else "All seats healthy (no active quota blocks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
