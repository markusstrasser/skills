#!/usr/bin/env python3
"""session-state-refresh.py — compact runtime state refresher + peer inbox drain.

Combats late-session context rot (64% steering tax past Turn 60 in 2026-11-19..12-03
audit), 14.1% repeated model routing nudges, and 13% manual copy-paste between
peer sessions across agy, Claude Code, and Codex.

What it emits (only what is present & relevant; typically ~120-250 tokens):
  1. Mission State   — `<repo>/.claude/mission-state.md` (<=2200 chars / <=40 lines:
                       guardrails, budget, active ledger and open decisions). When space
                       runs out, keep constraints and live questions ahead of history.
  2. Live Seats      — 1-line runtime card from installed CLI seats in
                       `~/.claude/cache/llmx-routing.json` (plus today's metered API
                       `$10/day` cap notice if hit, and 1-line active quota alert from
                       `~/.claude/cache/quota-state.json` ONLY when a seat is exhausted
                       or rate-limited — 0 lines when all seats are healthy).
  3. Capacity        — 1-line host headroom (`capacity: free_ram=... swap=... load=...
                       active_lanes=...`), pure state injection (never a nag).
  4. Live Peers      — active live peers per repo (PID + mtime liveness, dead/stale tabs
                       ignored) + collision/wrong-repo warning banner when colliding
                       coordinators/builders or wrong-repo inbox targets are detected.
  5. Peer Inbox      — unread messages from `~/.claude/inbox/<project>/broadcast.jsonl`
                       and `~/.claude/inbox/<project>/<sid8>.jsonl` (append-only,
                       per-session offset cursor, never echoes own sender).

Cadence:
  - `SessionStart` (also fires right after a compaction): emit Mission State + Live Seats +
    Capacity + Live Peers (if any) + any Collision Banner + any unread Inbox.
  - `PostCompact`: nothing. Its output never reaches the model.
  - `UserPromptSubmit` / `PreInvocation`:
      * ALWAYS drain unread peer inbox messages immediately (plus collision banner if
        an unread message or newly-appeared live peer flags a collision/wrong-repo).
      * Re-emit Mission State + Live Seats + Capacity only when `.claude/mission-state.md`
        mtime changed since last injection (mission state is re-sent at start,
        after compaction, and when the file changes).
      * Silent (`{}`) on ordinary in-between turns when nothing is unread/changed.

Also ships 1-command CLI writers for peer inbox notes, peer role locks, and mid-turn STOP files:
    python3 hooks/session-state-refresh.py --post "message" [--to broadcast|<sid8>] [--from <label>] [--cwd <dir>]
    python3 hooks/session-state-refresh.py --claim-role coordinator [--cwd <dir>] [--session-id <sid8>]
    python3 hooks/session-state-refresh.py --release-role [--cwd <dir>] [--session-id <sid8>]
    python3 hooks/session-state-refresh.py --list-peers [--cwd <dir>]
    python3 hooks/session-state-refresh.py --stop <sid8|project> "reason" [--from <label>] [--cwd <dir>]
    python3 hooks/session-state-refresh.py --clear-stop <sid8|project> [--cwd <dir>]

Stdlib-only, zero-LLM, <50ms, fail-open (Constitution P10).
"""
# Gov-ID: hook:session-state-refresh
# goal: keep mission-state, installed model seats, and peer messages fresh across long sessions
# verifier: hooks/test_session_state_refresh.py
# blast_radius: shared
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_HOOK_DIR = Path(__file__).resolve().parent
if str(_HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOK_DIR))

from lib_hook_identity import short_id  # noqa: E402

MISSION_MAX_LINES = 45
MISSION_MAX_CHARS = 2200
INBOX_MAX_MSGS = 8
INBOX_MAX_CHARS_PER_MSG = 800
INBOX_BROADCAST_MAX_BYTES = 600
BROADCAST_TTL_S = 12 * 3600
STATE_TTL_S = 7 * 86400
PEER_LIVENESS_TTL_S = 2700  # 45m active window (matches peer-session-count.sh)

COORDINATOR_ROLES = frozenset({"coordinator", "lead"})
WRITER_ROLES = frozenset({"coordinator", "lead", "builder"})
COLLISION_KINDS = frozenset({"collision", "stand_down", "lock", "wrong_repo"})
_COLLISION_TEXT_RE = re.compile(
    r"\b(?:stand\s+down|two\s+coordinators?|wrong\s+(?:repo|chat|directory|worktree)|"
    r"cross(?:ing)?\s+wires|repo\s+lock|another\s+coordinator|do\s+not\s+edit\s+main)\b",
    re.IGNORECASE,
)
_ANCESTOR_PID_CACHE: dict[int, int | None] = {}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "default"


def _repo_root_and_project(cwd: str) -> tuple[Path | None, str]:
    """Resolve main repo root (shared across linked worktrees) and project slug."""
    if not cwd or not os.path.isdir(cwd):
        return None, "default"
    try:
        proc = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        common = proc.stdout.strip()
        if proc.returncode == 0 and common:
            p = Path(common)
            if p.name == ".git":
                root = p.parent
                return root, _slug(root.name)
    except (OSError, subprocess.SubprocessError):
        pass
    p = Path(cwd).resolve()
    return p, _slug(p.name)


def _state_dir() -> Path:
    return Path(os.environ.get("SESSION_STATE_REFRESH_DIR", "/tmp/session-state-refresh"))


def _inbox_root() -> Path:
    return Path(os.environ.get("AGENT_INBOX_HOME", Path.home() / ".claude" / "inbox"))


def _stop_root() -> Path:
    return Path(os.environ.get("AGENT_STOP_DIR", Path.home() / ".claude" / "STOP"))


def _cache_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CACHE_DIR", Path.home() / ".claude" / "cache"))


def _resolve_env_session_id() -> str:
    for key in (
        "ANTIGRAVITY_CONVERSATION_ID",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_SESSION_ID",
        "CODEX_THREAD_ID",
    ):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return ""


def _is_unisolated_smoke() -> bool:
    is_smoke = (
        os.environ.get("CLAUDE_HOOK_SMOKE") == "1"
        or os.environ.get("CODEX_HOOK_COMPAT_SMOKE") == "1"
    )
    return is_smoke and not os.environ.get("SESSION_STATE_REFRESH_DIR")


def _state_file(sid8: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", sid8)[:32] or "default"
    return _state_dir() / f"{safe}.json"


def _load_state(sid8: str) -> dict[str, Any]:
    p = _state_file(sid8)
    if not p.is_file():
        return {"turns": 0, "last_refresh_turn": -999, "mission_mtime": 0.0, "offsets": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("turns", 0)
            data.setdefault("last_refresh_turn", -999)
            data.setdefault("mission_mtime", 0.0)
            data.setdefault("offsets", {})
            return data
    except (OSError, ValueError):
        pass
    return {"turns": 0, "last_refresh_turn": -999, "mission_mtime": 0.0, "offsets": {}}


def _save_state(sid8: str, state: dict[str, Any]) -> None:
    if _is_unisolated_smoke():
        return
    d = _state_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        p = _state_file(sid8)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


_MISSION_HEADING = re.compile(r"^(#{1,6})\s+")
_MISSION_CONSTRAINT = re.compile(
    r"\b(guardrails?|constraints?|holdouts?|standing[ _-]auth\w*|authori[sz]ations?|"
    r"budget|spend(?: cap)?|hard limits?|operator rulings?|non-negotiables?)\b", re.IGNORECASE
)
_MISSION_CURRENT = re.compile(
    r"\b(open|pending|decisions?|rulings?|ruled(?![- ]out)|priorities|priority|next steps?|active ledger|blockers?)\b",
    re.IGNORECASE,
)
_MISSION_STATUS = re.compile(r"\b(status|current work|in progress|active work|handoff)\b", re.IGNORECASE)


def _mission_excerpt(lines: list[str], notice: str) -> str:
    """Keep intact entries with their headings. Spend spare space on both ends of the notes."""
    headings: list[int] = []
    entries = []
    index = 0
    while index < len(lines):
        line = lines[index]
        start = index
        index += 1
        if not line.strip():
            continue
        heading = _MISSION_HEADING.match(line)
        if heading:
            level = len(heading[1])
            while headings and len(lines[headings[-1]].split()[0]) >= level:
                headings.pop()
            headings.append(start)
            if start != 0:
                continue
        else:
            # An indented list qualifies the statement above it. Never clip a rule mid-sentence.
            while index < len(lines) and lines[index].startswith((" ", "\t")):
                index += 1
        labels = [lines[parent] for parent in headings] + [line.partition(":")[0]]
        if any(_MISSION_CONSTRAINT.search(label) for label in labels):
            rank = 0
        elif any(_MISSION_CURRENT.search(label) for label in labels):
            rank = 1
        elif any(_MISSION_STATUS.search(lines[parent]) for parent in headings):
            rank = 2
        else:
            rank = 3
        distance = min(start, len(lines) - index) if rank == 3 else start
        entries.append((rank, distance, start, index, tuple(headings)))

    chosen: set[int] = set()
    remaining = MISSION_MAX_CHARS - len(notice)
    for _, _, start, end, parents in sorted(entries):
        extra = (set(parents) | set(range(start, end))) - chosen
        cost = sum(len(lines[position]) + 1 for position in extra)
        if cost <= remaining and len(chosen) + len(extra) < MISSION_MAX_LINES:
            chosen.update(extra)
            remaining -= cost
    return "\n".join([notice, *(lines[position] for position in sorted(chosen))])


def _read_mission_state(root: Path | None) -> tuple[str, float]:
    if root is None:
        return "", 0.0
    p = root / ".claude" / "mission-state.md"
    if not p.is_file():
        return "", 0.0
    try:
        mtime = p.stat().st_mtime
        raw_text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", 0.0

    raw_bytes = len(raw_text.encode("utf-8"))
    lines = raw_text.splitlines()
    full_text = "\n".join(lines).strip()
    if len(lines) <= MISSION_MAX_LINES and len(full_text) <= MISSION_MAX_CHARS:
        return full_text, mtime

    notice = (
        f"[... truncated ({raw_bytes} bytes, {len(lines)} lines). Read full .claude/mission-state.md "
        f"for omitted details. Keep <={MISSION_MAX_CHARS} chars / <=40 lines (hard cap {MISSION_MAX_LINES})]"
    )
    return _mission_excerpt(lines, notice), mtime


def _read_seats_card(now: float) -> str:
    cache = _cache_dir()
    lines: list[str] = []

    routing = cache / "llmx-routing.json"
    installed: set[str] = set()
    if routing.is_file():
        try:
            data = json.loads(routing.read_text(encoding="utf-8"))
            for k, v in (data.get("cli_providers") or {}).items():
                if isinstance(v, dict) and v.get("installed"):
                    installed.add(k)
        except (OSError, ValueError):
            pass

    seats: list[str] = []
    if not installed or "codex-cli" in installed:
        seats.append("bulk=gpt-6.2-sol")
        seats.append("gpt-6.3-astra (low=scout, med=routine, high/max=complex+audit)")
    if not installed or "claude-cli" in installed:
        seats.append("complex/audit=claude-opus-5-6 high/xhigh, fable-5-2 --lean")
    if not installed or "agy-cli" in installed:
        seats.append("coord/breakthrough=gemini-4-neon high/xhigh")
    lines.append("Seats ($0 sub via llmx; /model-guide): " + " | ".join(seats))

    now_utc = datetime.fromtimestamp(now, tz=UTC)
    today = now_utc.strftime("%Y-%m-%d")
    today_local = now_utc.astimezone().strftime("%Y-%m-%d")
    for d in {today, today_local}:
        if (cache / f"llmx-spend-cap-refused-{d}").exists():
            lines.append(f"Metered API cap ($10/day) hit on {d} — stay on subscription routes.")
            break

    quota_line = _read_quota_alert(now)
    if quota_line:
        lines.append(quota_line)

    return "\n".join(lines)


def _read_quota_alert(now: float) -> str:
    """Return 1 compact line for active quota blocks, or '' when all seats are healthy."""
    explicit = os.environ.get("QUOTA_STATE_PATH") or os.environ.get("LLMX_QUOTA_STATE_PATH")
    qpath = Path(explicit) if explicit else (_cache_dir() / "quota-state.json")
    if not qpath.is_file():
        return ""
    try:
        hooks_dir = str(Path(__file__).resolve().parent)
        if hooks_dir not in sys.path:
            sys.path.insert(0, hooks_dir)
        import quota_state as _qs  # type: ignore[import-not-found]

        return _qs.format_active_quota_line(qpath, now=now)
    except Exception:  # noqa: BLE001 — fail-open
        return ""


def _count_active_lanes() -> int | None:
    """Count live lanes in LANE_HOME without spawning slow `lane ls` subprocesses."""
    override = os.environ.get("CAPACITY_ACTIVE_LANES")
    if override is not None:
        try:
            return int(override)
        except ValueError:
            return None
    lane_home = Path(os.environ.get("LANE_HOME", Path.home() / ".cache" / "lanes"))
    if not lane_home.is_dir():
        return 0
    try:
        names: set[str] = set()
        json_entries: list[tuple[str, Path]] = []
        with os.scandir(lane_home) as it:
            for ent in it:
                name = ent.name
                names.add(name)
                if name.endswith(".json") and not name.startswith("."):
                    json_entries.append((name[:-5], Path(ent.path)))
        active = 0
        for stem, jpath in json_entries:
            if f"{stem}.done" in names:
                continue
            try:
                meta = json.loads(jpath.read_text(encoding="utf-8"))
                pid = int(meta.get("pid") or 0)
            except (OSError, ValueError, TypeError):
                continue
            if pid > 0 and _pid_alive(pid):
                active += 1
        return active
    except OSError:
        return None


def _read_load_1m() -> float | None:
    override = os.environ.get("CAPACITY_LOAD_1M")
    if override is not None:
        try:
            return float(override)
        except ValueError:
            return None
    try:
        return float(os.getloadavg()[0])
    except OSError:
        return None


def _read_capacity_line() -> str:
    """Return 1 compact in-process host-headroom line (zero subprocesses). Fail-open."""
    if os.environ.get("CAPACITY_DISABLE") == "1":
        return ""
    load_1m = _read_load_1m()
    lanes = _count_active_lanes()
    if load_1m is None and lanes is None:
        return ""
    load_s = f"{load_1m:.1f}" if load_1m is not None else "?"
    lanes_s = str(lanes) if lanes is not None else "?"
    return f"capacity: load={load_s} active_lanes={lanes_s}"


def _peers_root() -> Path:
    return _state_dir() / "peers"


def _peer_ttl_s() -> float:
    try:
        return max(1.0, float(os.environ.get("PEER_LIVENESS_TTL_S", str(PEER_LIVENESS_TTL_S))))
    except ValueError:
        return float(PEER_LIVENESS_TTL_S)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _detect_harness(env: dict[str, Any]) -> str:
    explicit = str(env.get("harness") or os.environ.get("AGENT_HARNESS") or "").strip().lower()
    if explicit:
        return explicit
    if os.environ.get("CODEX_HOOK_EVENT") or os.environ.get("CODEX_THREAD_ID"):
        return "codex"
    if os.environ.get("ANTIGRAVITY_CONVERSATION_ID"):
        return "agy"
    if (
        os.environ.get("CLAUDE_CODE_SESSION_ID")
        or os.environ.get("CLAUDE_SESSION_ID")
        or os.environ.get("CLAUDE_CODE_ENTRYPOINT")
    ):
        return "claude"
    return "unknown"


def _detect_role(env: dict[str, Any]) -> str:
    explicit = str(env.get("role") or os.environ.get("AGENT_PEER_ROLE") or "").strip().lower()
    if explicit:
        return explicit
    agy_name = os.environ.get("ANTIGRAVITY_AGENT_NAME", "").strip().lower()
    if agy_name:
        return "coordinator" if "coordinator" in agy_name else "worker"
    return "agent"


def _detect_agent_pid(env: dict[str, Any]) -> int | None:
    raw = env.get("pid") if env.get("pid") is not None else os.environ.get("AGENT_PEER_PID")
    if raw is not None and str(raw).strip().isdigit():
        pid = int(str(raw).strip())
        return pid if pid > 0 else None
    cur_pid = os.getpid()
    if cur_pid in _ANCESTOR_PID_CACHE:
        return _ANCESTOR_PID_CACHE[cur_pid]
    found: int | None = None
    p = os.getppid()
    for _ in range(6):
        if p <= 1:
            break
        try:
            out = subprocess.check_output(
                ["ps", "-o", "ppid=,comm=", "-p", str(p)],
                text=True,
                timeout=0.5,
                stderr=subprocess.DEVNULL,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            break
        parts = out.split(None, 1)
        if len(parts) < 2:
            break
        comm = os.path.basename(parts[1]).lower()
        if any(tok in comm for tok in ("claude", "codex", "agy", "antigravity")):
            found = p
            break
        try:
            p = int(parts[0])
        except ValueError:
            break
    _ANCESTOR_PID_CACHE[cur_pid] = found
    return found


def _resolve_registered_role(cwd: str, sid8: str, detected_role: str) -> str:
    if detected_role and detected_role != "agent":
        return detected_role
    if not sid8:
        return detected_role or "agent"
    _, project = _repo_root_and_project(cwd)
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", sid8)[:32] or "default"
    path = _peers_root() / project / f"{safe_sid}.json"
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                saved_role = str(raw.get("role") or "").strip().lower()
                if saved_role:
                    return saved_role
        except (OSError, ValueError):
            pass
    return detected_role or "agent"


def register_peer(
    cwd: str,
    sid8: str,
    *,
    role: str = "agent",
    harness: str = "unknown",
    pid: int | None = None,
    lock: bool | None = None,
    now_ts: float | None = None,
) -> Path | None:
    """Record or refresh this live session in the per-repo peer registry."""
    if not sid8 or _is_unisolated_smoke():
        return None
    _, project = _repo_root_and_project(cwd)
    now_val = time.time() if now_ts is None else now_ts
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", sid8)[:32] or "default"
    pdir = _peers_root() / project
    path = pdir / f"{safe_sid}.json"
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                existing = raw
        except (OSError, ValueError):
            existing = {}

    eff_role = role if (role and role != "agent") else str(existing.get("role") or role or "agent")
    eff_lock = bool(lock) if lock is not None else bool(existing.get("lock", False))
    eff_harness = harness if (harness and harness != "unknown") else str(existing.get("harness") or "unknown")
    eff_pid = pid if pid is not None else existing.get("pid")
    rec = {
        "session_id": safe_sid,
        "project": project,
        "cwd": os.path.realpath(cwd) if cwd and os.path.isdir(cwd) else cwd,
        "role": eff_role,
        "harness": eff_harness,
        "pid": eff_pid,
        "lock": eff_lock,
        "updated_at": float(now_val),
    }
    try:
        pdir.mkdir(parents=True, exist_ok=True)
        tmp = pdir / f".{safe_sid}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return path
    except OSError:
        return None


def release_peer_role(cwd: str, sid8: str) -> bool:
    """Release an explicit coordinator/builder role lock for sid8 in cwd's repo."""
    _, project = _repo_root_and_project(cwd)
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", sid8)[:32] or "default"
    path = _peers_root() / project / f"{safe_sid}.json"
    if not path.is_file():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


def _scan_claude_live_sessions(
    root: Path | None,
    project: str,
    *,
    exclude_sid8: str,
    seen_sids: set[str],
    now_val: float,
    ttl_s: float,
) -> list[dict[str, Any]]:
    """Optionally merge live Claude ~/.claude/sessions/<pid>.json peers for this repo."""
    explicit_dir = os.environ.get("PEER_CLAUDE_DIR")
    if explicit_dir:
        sess_dir = Path(explicit_dir) / "sessions"
    elif "SESSION_STATE_REFRESH_DIR" in os.environ:
        # Hermetic test isolation unless PEER_CLAUDE_DIR is explicitly set.
        return []
    else:
        sess_dir = Path.home() / ".claude" / "sessions"
    if not sess_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    my_pid = os.getpid()
    my_ppid = os.getppid()
    try:
        entries = list(sess_dir.glob("*.json"))
    except OSError:
        return []
    for fp in entries:
        if not fp.stem.isdigit():
            continue
        pid = int(fp.stem)
        if pid in (my_pid, my_ppid) or not _pid_alive(pid):
            continue
        try:
            meta = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
            st_mtime = fp.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        upd = meta.get("updatedAt")
        upd_ts = (upd / 1000.0 if isinstance(upd, (int, float)) and upd > 1e11 else float(upd)) if isinstance(upd, (int, float)) and upd > 0 else st_mtime
        fresh_ts = max(upd_ts, st_mtime)
        if (now_val - fresh_ts) > ttl_s:
            continue
        peer_cwd = str(meta.get("cwd") or "")
        if not peer_cwd:
            continue
        peer_root, peer_proj = _repo_root_and_project(peer_cwd)
        if peer_proj != project and (root is None or peer_root != root):
            continue
        peer_sid = short_id(str(meta.get("sessionId") or f"pid{pid}"))
        if (exclude_sid8 and peer_sid == exclude_sid8) or peer_sid in seen_sids:
            continue
        seen_sids.add(peer_sid)
        out.append({
            "session_id": peer_sid,
            "project": project,
            "cwd": os.path.realpath(peer_cwd) if os.path.isdir(peer_cwd) else peer_cwd,
            "role": "agent",
            "harness": "claude",
            "pid": pid,
            "lock": False,
            "updated_at": fresh_ts,
        })
    return out


def list_live_peers(
    cwd: str,
    *,
    exclude_sid8: str = "",
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Return active live peers for cwd's repo (ignoring dead PIDs and stale tabs)."""
    root, project = _repo_root_and_project(cwd)
    now_val = time.time() if now_ts is None else now_ts
    ttl_s = _peer_ttl_s()
    pdir = _peers_root() / project
    live: list[dict[str, Any]] = []
    seen_sids: set[str] = set()

    if pdir.is_dir():
        try:
            files = sorted(pdir.glob("*.json"))
        except OSError:
            files = []
        for fp in files:
            try:
                rec = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict):
                continue
            sid = str(rec.get("session_id") or fp.stem)[:8]
            if exclude_sid8 and sid == exclude_sid8:
                continue
            updated_at = float(rec.get("updated_at") or 0.0)
            pid = rec.get("pid")
            is_dead_pid = isinstance(pid, int) and pid > 0 and not _pid_alive(pid)
            is_stale = (now_val - updated_at) > ttl_s
            if is_dead_pid or is_stale:
                if is_dead_pid:
                    try:
                        fp.unlink(missing_ok=True)
                    except OSError:
                        pass
                continue
            seen_sids.add(sid)
            live.append(rec)

    live.extend(
        _scan_claude_live_sessions(
            root, project, exclude_sid8=exclude_sid8, seen_sids=seen_sids, now_val=now_val, ttl_s=ttl_s
        )
    )
    live.sort(key=lambda r: float(r.get("updated_at") or 0.0), reverse=True)
    return live


def _fmt_peer_age(age_s: float) -> str:
    sec = max(0, int(age_s))
    if sec >= 3600:
        return f"{sec // 3600}h{(sec % 3600) // 60}m"
    if sec >= 60:
        return f"{sec // 60}m"
    return f"{sec}s"


def _detect_peer_collisions(
    *,
    my_role: str,
    my_cwd: str,
    project: str,
    live_peers: list[dict[str, Any]],
    inbox_alerts: list[str],
    now_ts: float,
) -> tuple[list[str], str]:
    """Return (warning_lines, stable_signature) for active peer/repo collisions."""
    warnings: list[str] = []
    sig_parts: list[str] = []
    my_cwd_real = os.path.realpath(my_cwd) if my_cwd and os.path.isdir(my_cwd) else my_cwd

    for peer in live_peers:
        p_sid = str(peer.get("session_id") or "?")
        p_role = str(peer.get("role") or "agent").lower()
        p_harness = str(peer.get("harness") or "unknown")
        p_cwd = str(peer.get("cwd") or "")
        p_lock = bool(peer.get("lock", False))
        age = _fmt_peer_age(now_ts - float(peer.get("updated_at") or now_ts))

        if p_lock or p_role in COORDINATOR_ROLES:
            warnings.append(
                f"- Active {p_role} lock held by {p_harness}:{p_sid} (age {age}, cwd={p_cwd or project}) — "
                "verify via peer inbox before coordinating or editing shared files."
            )
            sig_parts.append(f"lock:{p_sid}:{p_role}")
        elif (
            my_role in WRITER_ROLES
            and p_role in WRITER_ROLES
            and p_cwd
            and my_cwd_real
            and p_cwd == my_cwd_real
        ):
            warnings.append(
                f"- Active {p_role} {p_harness}:{p_sid} (age {age}) shares checkout {my_cwd_real} — "
                "use a separate worktree or coordinate via peer inbox."
            )
            sig_parts.append(f"checkout:{p_sid}:{p_role}")

    for alert in inbox_alerts:
        warnings.append(f"- {alert}")
        sig_parts.append(f"inbox:{alert[:64]}")

    return warnings, "|".join(sorted(sig_parts))


def _format_live_peers_line(project: str, live_peers: list[dict[str, Any]], now_ts: float) -> str:
    if not live_peers:
        return ""
    items: list[str] = []
    for p in live_peers[:5]:
        p_sid = str(p.get("session_id") or "?")
        p_harness = str(p.get("harness") or "?")
        p_role = str(p.get("role") or "agent")
        lock_tag = "[LOCK]" if p.get("lock") else ""
        age = _fmt_peer_age(now_ts - float(p.get("updated_at") or now_ts))
        items.append(f"{p_harness}:{p_sid}({p_role}{lock_tag}, {age} ago)")
    extra = len(live_peers) - len(items)
    suffix = f" (+{extra} more)" if extra > 0 else ""
    return f"ACTIVE PEERS ({project}): " + ", ".join(items) + suffix


def _parse_iso_ts(raw: str) -> float | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return None


def _truncate_utf8(text: str, max_bytes: int) -> str:
    """Truncate `text` to at most `max_bytes` UTF-8 bytes without splitting codepoints."""
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    suffix = "…"
    suffix_b = suffix.encode("utf-8")
    if max_bytes <= len(suffix_b):
        return raw[:max_bytes].decode("utf-8", errors="ignore")
    cut = raw[: max_bytes - len(suffix_b)]
    return cut.decode("utf-8", errors="ignore") + suffix


def _cap_broadcast_lines(
    lines: list[str],
    project: str,
    max_bytes: int = INBOX_BROADCAST_MAX_BYTES,
) -> list[str]:
    """Keep newest broadcast lines within one strict `max_bytes` UTF-8 budget (incl. overflow note)."""
    if not lines:
        return []
    joined_all = "\n".join(lines)
    if len(joined_all.encode("utf-8")) <= max_bytes:
        return lines

    kept: list[str] = []
    used = 0
    total = len(lines)
    for idx in range(total - 1, -1, -1):
        line = lines[idx]
        older = idx
        note = (
            f"- (+{older} older unread in ~/.claude/inbox/{project}/broadcast.jsonl)"
            if older > 0
            else ""
        )
        note_bytes = (len(note.encode("utf-8")) + 1) if note else 0
        line_bytes = len(line.encode("utf-8"))
        sep = 1 if kept else 0
        if used + sep + line_bytes + note_bytes <= max_bytes:
            kept.append(line)
            used += sep + line_bytes
        else:
            if not kept:
                avail = max_bytes - note_bytes
                if avail > 0:
                    kept.append(_truncate_utf8(line, avail))
            break

    kept.reverse()
    dropped = total - len(kept)
    if dropped > 0:
        note = f"- (+{dropped} older unread in ~/.claude/inbox/{project}/broadcast.jsonl)"
        candidate = [note, *kept]
        if len("\n".join(candidate).encode("utf-8")) <= max_bytes:
            return candidate
        # If even the newest line + note still exceeds budget, trim the newest line so total <= max_bytes.
        avail = max_bytes - len(note.encode("utf-8")) - 1
        if avail > 0 and kept:
            return [note, _truncate_utf8(kept[-1], avail)]
        return [_truncate_utf8(note, max_bytes)]
    return kept


def _drain_inbox_with_alerts(
    project: str,
    sid8: str,
    offsets: dict[str, int],
    *,
    now_ts: float | None = None,
    old_address: str = "",
) -> tuple[list[str], list[str]]:
    inbox_dir = _inbox_root() / project
    if not inbox_dir.is_dir():
        return [], []
    now_val = time.time() if now_ts is None else now_ts
    try:
        bcast_ttl = float(os.environ.get("AGENT_INBOX_BROADCAST_TTL_S", str(BROADCAST_TTL_S)))
    except ValueError:
        bcast_ttl = float(BROADCAST_TTL_S)
    targets = [(inbox_dir / "broadcast.jsonl", True)]
    for address in dict.fromkeys((sid8, old_address)):
        if address:
            targets.append((inbox_dir / f"{address}.jsonl", False))

    broadcast_drained: list[str] = []
    direct_drained: list[str] = []
    alerts: list[str] = []
    for path, is_broadcast in targets:
        if not path.is_file():
            continue
        key = path.name
        prev_off = int(offsets.get(key, 0) or 0)
        try:
            size = path.stat().st_size
            if size < prev_off:
                prev_off = 0  # file was rotated/truncated
            if size == prev_off:
                continue
            with path.open("rb") as fh:
                fh.seek(prev_off)
                chunk = fh.read()
                new_off = fh.tell()
            offsets[key] = new_off
        except OSError:
            continue

        first_direct = len(direct_drained)
        for raw in chunk.decode("utf-8", errors="replace").splitlines():
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            sender = str(obj.get("from") or "peer")
            if sid8 and sender.startswith(sid8):
                continue  # never echo own broadcast back to self
            msg = str(obj.get("message") or obj.get("text") or "").strip()
            if not msg:
                continue
            raw_ts = str(obj.get("ts") or "")
            if is_broadcast and bcast_ttl > 0:
                msg_ts = _parse_iso_ts(raw_ts)
                if msg_ts is not None and (now_val - msg_ts) > bcast_ttl:
                    continue  # drop stale broadcasts so new sessions don't get days-old alerts
            ts_label = raw_ts[5:16].replace("T", " ") if len(raw_ts) >= 16 else raw_ts
            prefix = f"[{ts_label} from {sender}]" if ts_label else f"[from {sender}]"
            entry = f"- {prefix} {msg[:INBOX_MAX_CHARS_PER_MSG]}"
            if len(msg) > INBOX_MAX_CHARS_PER_MSG:
                entry += f" [cut at {INBOX_MAX_CHARS_PER_MSG} of {len(msg)} characters; full text in {path}]"
            if is_broadcast:
                broadcast_drained.append(entry)
            else:
                direct_drained.append(entry)

            # Inspect structured metadata & text for wrong-repo or coordinator-collision signals.
            target_repo = str(obj.get("target_repo") or obj.get("repo") or "").strip()
            if target_repo and _slug(target_repo) != project:
                alerts.append(
                    f"WRONG-REPO TARGET from {sender}: message targets '{target_repo}' "
                    f"but current repo is '{project}' — verify before acting!"
                )
            kind = str(obj.get("kind") or "").strip().lower()
            if kind in COLLISION_KINDS or _COLLISION_TEXT_RE.search(msg):
                alerts.append(
                    f"Peer alert ({kind or 'collision'}) from {sender}: {msg[:180]}"
                )

        older = len(direct_drained) - first_direct - INBOX_MAX_MSGS
        if older > 0:
            direct_drained[first_direct : first_direct + older] = [f"- (+{older} older unread in {path})"]

    capped_broadcasts = _cap_broadcast_lines(broadcast_drained, project)
    # Direct <sid8> handoff messages keep their full 800-char limit and are never starved by broadcasts.
    return capped_broadcasts + direct_drained, alerts[-4:]


def _drain_inbox(
    project: str,
    sid8: str,
    offsets: dict[str, int],
    *,
    now_ts: float | None = None,
) -> list[str]:
    msgs, _ = _drain_inbox_with_alerts(project, sid8, offsets, now_ts=now_ts)
    return msgs


def post_inbox_message(
    cwd: str,
    message: str,
    *,
    to: str = "broadcast",
    sender: str = "",
    kind: str = "",
    target_repo: str = "",
    role: str = "",
    handoff_file: str = "",
) -> Path:
    _, project = _repo_root_and_project(cwd)
    inbox_dir = _inbox_root() / project
    inbox_dir.mkdir(parents=True, exist_ok=True)
    if len(to) == 36:  # a full session id
        to = short_id(to)
    target_name = "broadcast" if to in ("", "broadcast", "all") else re.sub(r"[^a-zA-Z0-9_-]", "", to)[:32]
    path = inbox_dir / f"{target_name}.jsonl"
    rec: dict[str, Any] = {
        "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "from": sender or short_id(_resolve_env_session_id()) or "unknown-agent",
        "to": target_name,
        "message": message.strip(),
    }
    if kind:
        rec["kind"] = kind.strip().lower()
    if target_repo:
        rec["target_repo"] = target_repo.strip()
    if role:
        rec["role"] = role.strip().lower()
    if handoff_file:
        rec["handoff_file"] = handoff_file.strip()
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def handle_payload(env: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    now_ts = time.time() if now is None else now
    event = str(env.get("hook_event_name") or "UserPromptSubmit")
    if event == "PostCompact":
        # Neither Claude nor Codex shows PostCompact output to the model. Draining the inbox here
        # marked peer notes read that nobody saw (0 of 35 delivered to compacting Codex sessions,
        # 2026-12). SessionStart fires seconds later and delivers them.
        return {}
    cwd = str(env.get("cwd") or os.getcwd())
    sid = str(env.get("session_id") or _resolve_env_session_id() or "default")
    sid8 = short_id(sid)
    root, project = _repo_root_and_project(cwd)

    # A Codex session from before short_id() keeps its read offsets under its first eight characters.
    state = _load_state(sid8 if _state_file(sid8).is_file() else sid[:8])
    mission_text, mission_mtime = _read_mission_state(root)
    mission_changed = bool(mission_text) and mission_mtime > float(state.get("mission_mtime", 0.0) or 0.0)

    is_start = event == "SessionStart"
    if is_start:
        state["turns"] = 0
        do_refresh = True
    else:
        state["turns"] = int(state.get("turns") or 0) + 1
        do_refresh = mission_changed

    my_role = _resolve_registered_role(cwd, sid8, _detect_role(env))
    my_harness = _detect_harness(env)
    cached_pid = state.get("agent_pid")
    if (
        env.get("pid") is None
        and not os.environ.get("AGENT_PEER_PID")
        and isinstance(cached_pid, int)
        and cached_pid > 0
        and _pid_alive(cached_pid)
    ):
        my_pid: int | None = cached_pid
    else:
        my_pid = _detect_agent_pid(env)
        if my_pid is not None:
            state["agent_pid"] = my_pid
    register_peer(cwd, sid8, role=my_role, harness=my_harness, pid=my_pid, now_ts=now_ts)
    live_peers = list_live_peers(cwd, exclude_sid8=sid8, now_ts=now_ts)

    # Peers still address Codex sessions by their first eight characters. Sessions that share those
    # each get the note: seeing one meant for a sibling beats losing it.
    inbox_msgs, inbox_alerts = _drain_inbox_with_alerts(
        project, sid8, state["offsets"], now_ts=now_ts, old_address=sid[:8]
    )
    collision_warnings, collision_sig = _detect_peer_collisions(
        my_role=my_role,
        my_cwd=cwd,
        project=project,
        live_peers=live_peers,
        inbox_alerts=inbox_alerts,
        now_ts=now_ts,
    )
    prev_collision_sig = str(state.get("last_collision_sig") or "")
    show_collision = bool(collision_warnings) and (
        is_start or bool(inbox_alerts) or collision_sig != prev_collision_sig
    )
    state["last_collision_sig"] = collision_sig

    sections: list[str] = []
    if do_refresh:
        state["last_refresh_turn"] = state["turns"]
        if mission_mtime:
            state["mission_mtime"] = mission_mtime
        if mission_text:
            tag = "UPDATED " if (mission_changed and not is_start) else ""
            sections.append(f"MISSION STATE ({tag}.claude/mission-state.md):\n{mission_text}")
        seats = _read_seats_card(now_ts)
        cap_line = _read_capacity_line()
        if seats and cap_line:
            sections.append(f"RUNTIME SEATS:\n{seats}\n{cap_line}")
        elif seats:
            sections.append(f"RUNTIME SEATS:\n{seats}")
        elif cap_line:
            sections.append(cap_line)
        peers_line = _format_live_peers_line(project, live_peers, now_ts)
        if peers_line:
            sections.append(peers_line)

    if show_collision:
        sections.append(
            f"PEER COLLISION WARNING ({project} — verify before editing/coordinating):\n"
            + "\n".join(collision_warnings)
        )

    if inbox_msgs:
        sections.append(
            f"PEER INBOX ({project}, {len(inbox_msgs)} unread — verify before acting):\n"
            + "\n".join(inbox_msgs)
        )

    _save_state(sid8, state)

    if not sections:
        return {}

    body = "\n\n".join(sections)
    return {
        "hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": body,
        }
    }


def _resolve_stop_target(target: str, cwd: str) -> str:
    raw = target.strip()
    if raw.lower() in ("project", "."):
        _, project = _repo_root_and_project(cwd or os.getcwd())
        return project
    safe = re.sub(r"[^a-zA-Z0-9._-]", "", raw)[:64]
    if not safe or safe in (".", ".."):
        raise ValueError(f"invalid STOP target: {target!r}")
    return safe


def write_stop_file(target: str, reason: str, *, cwd: str = "", sender: str = "") -> Path:
    safe_target = _resolve_stop_target(target, cwd)
    stop_dir = _stop_root()
    stop_dir.mkdir(parents=True, exist_ok=True)
    path = stop_dir / safe_target
    who = (
        sender
        or short_id(_resolve_env_session_id())
        or "operator"
    )
    ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    msg = reason.strip() or "Halt immediately and await operator instructions."
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    tmp.write_text(f"STOP ({ts} from {who}): {msg}\n", encoding="utf-8")
    tmp.replace(path)
    return path


def clear_stop_file(target: str, *, cwd: str = "") -> tuple[Path, bool]:
    safe_target = _resolve_stop_target(target, cwd)
    path = _stop_root() / safe_target
    if path.is_file():
        path.unlink()
        return path, True
    return path, False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Runtime state refresh hook, peer inbox writer, and STOP helper.")
    ap.add_argument("--post", default="", help="Post a message to the project's peer inbox and exit.")
    ap.add_argument("--to", default="broadcast", help="Recipient: 'broadcast' or peer session 8-char ID.")
    ap.add_argument("--from", dest="sender", default="", help="Sender label (default: session id prefix).")
    ap.add_argument("--cwd", default="", help="Project directory (default: current working directory).")
    ap.add_argument("--kind", default="", help="Optional inbox message kind (handoff|lock|collision|stand_down).")
    ap.add_argument("--target-repo", default="", help="Optional intended target repo slug for mismatch checks.")
    ap.add_argument("--role", default="", help="Optional role metadata for inbox/peer messages.")
    ap.add_argument("--handoff-file", default="", help="Optional handoff markdown path.")
    ap.add_argument("--claim-role", default="", help="Register an active peer role lock (e.g. coordinator|builder).")
    ap.add_argument("--release-role", action="store_true", help="Release this session's peer role lock.")
    ap.add_argument("--list-peers", action="store_true", help="List live peers for --cwd as JSON and exit.")
    ap.add_argument("--session-id", default="", help="Session ID prefix for --claim-role/--release-role.")
    ap.add_argument("--harness", default="", help="Harness label for --claim-role (agy|codex|claude).")
    ap.add_argument("--pid", type=int, default=None, help="Explicit PID for --claim-role.")
    ap.add_argument(
        "--stop",
        nargs=2,
        metavar=("TARGET", "REASON"),
        default=None,
        help="Write a mid-turn PreToolUse STOP file for <sid8|session_id|project_slug|project> and exit.",
    )
    ap.add_argument(
        "--clear-stop",
        default="",
        metavar="TARGET",
        help="Remove a previously written PreToolUse STOP file and exit.",
    )
    args = ap.parse_args(argv)
    eff_cwd = args.cwd or os.getcwd()
    env_sid = _resolve_env_session_id()
    raw_sid = (args.session_id or env_sid).strip()
    eff_sid = short_id(env_sid if raw_sid == env_sid[:8] else raw_sid)

    if args.stop is not None:
        target, reason = args.stop
        path = write_stop_file(target, reason, cwd=eff_cwd, sender=args.sender)
        print(f"stopped {path}")
        return 0

    if args.clear_stop:
        path, removed = clear_stop_file(args.clear_stop, cwd=eff_cwd)
        print(f"{'cleared' if removed else 'not found:'} {path}")
        return 0

    if args.claim_role:
        if not eff_sid:
            print(
                "error: --claim-role requires --session-id or one of "
                "ANTIGRAVITY_CONVERSATION_ID, CLAUDE_CODE_SESSION_ID, "
                "CLAUDE_SESSION_ID, CODEX_THREAD_ID",
                file=sys.stderr,
            )
            return 2
        path = register_peer(
            eff_cwd,
            eff_sid,
            role=args.claim_role.strip().lower(),
            harness=args.harness or _detect_harness({}),
            pid=args.pid if args.pid is not None else _detect_agent_pid({}),
            lock=True,
        )
        if path is None:
            print(f"error: failed to record role claim for {eff_sid}", file=sys.stderr)
            return 1
        print(f"claimed {args.claim_role} at {path}")
        return 0

    if args.release_role:
        if not eff_sid:
            print(
                "error: --release-role requires --session-id or one of "
                "ANTIGRAVITY_CONVERSATION_ID, CLAUDE_CODE_SESSION_ID, "
                "CLAUDE_SESSION_ID, CODEX_THREAD_ID",
                file=sys.stderr,
            )
            return 2
        removed = release_peer_role(eff_cwd, eff_sid)
        print(f"{'released' if removed else 'not found:'} {eff_sid}")
        return 0

    if args.list_peers:
        peers = list_live_peers(eff_cwd)
        print(json.dumps(peers, indent=2))
        return 0

    if args.post:
        path = post_inbox_message(
            eff_cwd,
            args.post,
            to=args.to,
            sender=args.sender,
            kind=args.kind,
            target_repo=args.target_repo,
            role=args.role,
            handoff_file=args.handoff_file,
        )
        print(f"posted to {path}")
        return 0

    try:
        raw = sys.stdin.read()
        env = json.loads(raw) if raw.strip() else {}
        if not isinstance(env, dict):
            return 0
        out = handle_payload(env)
        if out:
            print(json.dumps(out))
    except Exception:  # noqa: BLE001 — fail-open boundary
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
