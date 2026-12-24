"""transcript_event_adapter.py — unified stdlib-only, fail-open transcript event parser.

Single source of truth for incremental JSONL transcript parsing across:
  - Claude Code (`assistant` tool_use, `user` tool_result / human turn, `system` compact_boundary)
  - Antigravity (`USER_INPUT`, `PLANNER_RESPONSE`, `GENERIC`, `SYSTEM_MESSAGE`, `CHECKPOINT`)
  - Codex CLI & Desktop:
      * classic/direct `response_item` (`function_call`/`function_call_output`,
        `custom_tool_call`/`custom_tool_call_output` for `exec_command`/`shell_command`/
        `shell`/`apply_patch`) + `event_msg` `user_message`
      * modern `event_msg` `item_completed` (`CommandExecution`, `FileChange`, `UserMessage`)

Consumed by both `transcript-telemetry-alarm.py` and `pretool-circuit-breaker.py` so
transcript cursor tracking, background/interleaved call correlation, partial-line
safety, deduplication, and 0-parsed schema-drift canary detection have ONE definition.

Stdlib-only, Python 3.9+ compatible, fail-open everywhere.
"""
# Gov-ID: lib:transcript-event-adapter
# goal: single fail-open normalized transcript event adapter for Claude, agy, and Codex with 0-parsed schema-drift canary
# verifier: hooks/test_transcript_telemetry_alarm.py
# blast_radius: shared
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple, Union

from cli_breaker_lib import unquote_json_str

INITIAL_TAIL_BYTES = 131_072
MID_SESSION_ATTACH_BYTES = 16_384
CANARY_MIN_LINES = 20
CANARY_COOLDOWN_S = 24 * 3600.0
_MAX_PENDING_MAP = 64
_MAX_SEEN_CALL_IDS = 256

_SHELL_TOOLS = frozenset(
    {
        "Bash",
        "run_command",
        "exec_command",
        "shell_command",
        "shell",
        "local_shell",
        "bash",
        "CommandExecution",
    }
)

_EDIT_TOOLS = frozenset(
    {
        "Write",
        "Edit",
        "MultiEdit",
        "NotebookEdit",
        "write_file",
        "edit_file",
        "apply_patch",
        "FileChange",
    }
)

_CODEX_SHELL_TOOLS = frozenset({"exec_command", "shell_command", "shell", "local_shell", "bash"})
_SHELL_WRAPPERS = frozenset({"sh", "bash", "zsh", "dash"})

_BG_START_RE = re.compile(
    r"Tool is running as a background task with task id:\s*([A-Za-z0-9._/-]+)(?:\s+Task Description:\s*(.*))?",
    re.DOTALL,
)
_BG_DONE_RE = re.compile(r'Task id "([^"]+)" (finished|was cancell?ed) with result:')
_CLAUDE_BG_ACK_RE = re.compile(r"Command running in background with ID: ")
_MSG_TS_RE = re.compile(r"timestamp=(\S+)")
_EXIT_CODE_RE = re.compile(
    r"^(?:Command exited with code|Exit code:?|Process exited with code)\s+(-?\d+)\.?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_CODEX_WALL_TIME_RE = re.compile(r"^Wall time:?\s+(\d+(?:\.\d+)?)\s+seconds?\b", re.IGNORECASE | re.MULTILINE)
_CODEX_RUNNING_RE = re.compile(r"^(?:Process|Script)\s+running\b", re.IGNORECASE)
_CODEX_FAILED_RE = re.compile(r"^(?:Script failed|Aborted by user)\b", re.IGNORECASE)
_CODEX_GUARDIAN_PREFIX = "The following is the Codex agent history added since"

# Known metadata-only line types that legitimately emit 0 tool/user events.
_CLAUDE_METADATA_TYPES = frozenset(
    {
        "session-owner",
        "api-request-route",
        "api-request-shape",
        "api-request-blob",
        "api-request",
        "queue-operation",
        "attachment",
        "data-flow-records",
        "atis-latch",
        "last-prompt",
        "progress",
        "file-history-snapshot",
        "file-history-delta",
        "ai-title",
        "mode",
        "repl-mode",
        "bridge-session",
        "summary",
        "custom-title",
        "pr-link",
        "system",
        "call-started",
        "call-finished",
    }
)
_CODEX_METADATA_OUTER_TYPES = frozenset(
    {
        "session_meta",
        "turn_context",
        "world_state",
        "token_usage_record",
        "inter_agent_communication_metadata",
    }
)
_CODEX_METADATA_EVENT_MSGS = frozenset(
    {
        "token_count",
        "task_started",
        "task_complete",
        "turn_aborted",
        "thread_settings_applied",
        "raw_response_completed",
        "agent_message",
        "agent_reasoning",
    }
)
_CODEX_METADATA_ITEM_TYPES = frozenset(
    {
        "Reasoning",
        "AgentMessage",
        "Extension",
        "SubAgentActivity",
        "ImageView",
        "McpToolCall",
        "WebSearch",
    }
)
_CODEX_METADATA_RESPONSE_TYPES = frozenset(
    {
        "reasoning",
        "message",
        "additional_tools",
        "configuration_update",
        "agent_message",
    }
)
_AGY_METADATA_TYPES = frozenset({"ERROR_MESSAGE", "SYSTEM_MESSAGE", "CHECKPOINT"})


class ToolStarted(NamedTuple):
    call_id: str
    tool_name: str
    command: str
    timestamp: float
    is_background: bool = False


class ToolFinished(NamedTuple):
    call_id: str
    tool_name: str
    command: str
    exit_code: int | None
    duration_s: float | None
    output: str
    timestamp: float
    is_blocked: bool = False


class UserMessage(NamedTuple):
    timestamp: float


class CompactBoundary(NamedTuple):
    timestamp: float


TranscriptEvent = Union[ToolStarted, ToolFinished, UserMessage, CompactBoundary]


class ParseResult(NamedTuple):
    events: list[TranscriptEvent]
    new_offset: int
    advanced: bool
    is_mid_session_attach: bool
    non_empty_lines: int
    non_metadata_lines: int
    canary_warning: str | None = None


def is_shell_tool(tool_name: str) -> bool:
    return tool_name in _SHELL_TOOLS


def is_edit_tool(tool_name: str) -> bool:
    return tool_name in _EDIT_TOOLS


def default_adapter_state() -> dict[str, Any]:
    return {
        "offset": -1,
        "bg_starts": {},
        "pending_tools": [],
        "claude_tool_starts": {},
        "codex_tool_starts": {},
        "seen_call_ids": [],
        "last_cmd": "",
        "canary_zero_parsed": 0,
        "canary_last_warn": 0.0,
    }


def bound_adapter_state(state: dict[str, Any]) -> None:
    """Keep persisted adapter tracking maps bounded so state files stay tiny."""
    pending = state.get("pending_tools")
    if isinstance(pending, list) and len(pending) > _MAX_PENDING_MAP:
        state["pending_tools"] = pending[-_MAX_PENDING_MAP:]

    for key in ("bg_starts", "claude_tool_starts", "codex_tool_starts"):
        m = state.get(key)
        if isinstance(m, dict) and len(m) > _MAX_PENDING_MAP:
            keys = list(m.keys())[-_MAX_PENDING_MAP:]
            state[key] = {k: m[k] for k in keys}

    seen = state.get("seen_call_ids")
    if isinstance(seen, list) and len(seen) > _MAX_SEEN_CALL_IDS:
        state["seen_call_ids"] = seen[-_MAX_SEEN_CALL_IDS:]


def parse_iso_timestamp(raw: Any) -> float | None:
    """Parse ISO-8601 timestamp string (Python 3.9+ compatible, handles trailing 'Z')."""
    if not raw or not isinstance(raw, str):
        return None
    iso = raw.strip()
    if not iso:
        return None
    if iso.endswith(("Z", "z")):
        iso = iso[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return None


def _normalize_command(raw: Any) -> str:
    """Normalize shell command string or argv list (unwrapping `[shell, '-lc'|'-c', cmd]`)."""
    if isinstance(raw, list):
        parts = [str(x) for x in raw if x is not None]
        if (
            len(parts) == 3
            and os.path.basename(parts[0]).lower() in _SHELL_WRAPPERS
            and parts[1] in ("-c", "-lc", "-cl")
        ):
            return parts[2]
        return " ".join(parts)
    if isinstance(raw, str):
        return raw
    return ""


def _extract_claude_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                txt = item.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def _parse_codex_output(raw_out: Any) -> tuple[str, int | None, float | None]:
    """Extract `(text, exit_code, duration_s)` from structured or textual Codex tool output."""
    if raw_out is None:
        return "", None, None

    def _from_dict(d: dict[str, Any]) -> tuple[str, int | None, float | None]:
        meta = d.get("metadata") if isinstance(d.get("metadata"), dict) else {}
        ec_raw = d.get("exit_code")
        if ec_raw is None:
            ec_raw = meta.get("exit_code")
        ec: int | None = None
        if isinstance(ec_raw, int) and not isinstance(ec_raw, bool):
            ec = ec_raw
        elif isinstance(ec_raw, str) and re.fullmatch(r"-?\d+", ec_raw.strip()):
            ec = int(ec_raw.strip())

        dur_raw = d.get("wall_time_seconds")
        if dur_raw is None:
            dur_raw = d.get("duration_seconds")
        if dur_raw is None:
            dur_raw = meta.get("duration_seconds")
        if dur_raw is None:
            dur_raw = meta.get("wall_time_seconds")
        dur: float | None = None
        if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool):
            dur = max(0.0, float(dur_raw))

        out_val = d.get("output")
        if isinstance(out_val, str):
            text = out_val
        elif out_val is None:
            text = ""
        else:
            text = json.dumps(out_val, ensure_ascii=False)

        if ec is None and text:
            m_ec = _EXIT_CODE_RE.search(text[:400])
            if m_ec:
                ec = int(m_ec.group(1))
        if dur is None and text:
            m_wt = _CODEX_WALL_TIME_RE.search(text[:400])
            if m_wt:
                dur = max(0.0, float(m_wt.group(1)))
        return text, ec, dur

    if isinstance(raw_out, dict):
        return _from_dict(raw_out)

    if isinstance(raw_out, list):
        texts: list[str] = []
        found_ec: int | None = None
        found_dur: float | None = None
        for blk in raw_out:
            btxt = ""
            if isinstance(blk, dict):
                btxt = str(blk.get("text") or "")
            elif isinstance(blk, str):
                btxt = blk
            if not btxt:
                continue
            stripped = btxt.strip()
            if stripped.startswith("{") and stripped.endswith("}"):
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, dict) and (
                        "exit_code" in parsed or "output" in parsed or "metadata" in parsed
                    ):
                        t, ec, dur = _from_dict(parsed)
                        if t:
                            texts.append(t)
                        if ec is not None:
                            found_ec = ec
                        if dur is not None:
                            found_dur = dur
                        continue
                except ValueError:
                    pass
            texts.append(btxt)
        joined = "\n".join(texts)
        if found_ec is None:
            m_ec = _EXIT_CODE_RE.search(joined[:400])
            if m_ec:
                found_ec = int(m_ec.group(1))
            elif _CODEX_FAILED_RE.match(joined.lstrip()):
                found_ec = 1
        if found_dur is None:
            m_wt = _CODEX_WALL_TIME_RE.search(joined[:400])
            if m_wt:
                found_dur = max(0.0, float(m_wt.group(1)))
        return joined, found_ec, found_dur

    if isinstance(raw_out, str):
        stripped = raw_out.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return _from_dict(parsed)
            except ValueError:
                pass
        ec = None
        dur = None
        if not _CODEX_RUNNING_RE.match(stripped):
            m_ec = _EXIT_CODE_RE.search(raw_out[:400])
            if m_ec:
                ec = int(m_ec.group(1))
            elif _CODEX_FAILED_RE.match(stripped):
                ec = 1
        m_wt = _CODEX_WALL_TIME_RE.search(raw_out[:400])
        if m_wt:
            dur = max(0.0, float(m_wt.group(1)))
        return raw_out, ec, dur

    return str(raw_out), None, None


def _is_known_metadata_line(o: dict[str, Any]) -> bool:
    """True when `o` is a known metadata/non-tool transcript line (excluded from 0-parsed canary)."""
    t = o.get("type")
    if t in _CLAUDE_METADATA_TYPES or t in _CODEX_METADATA_OUTER_TYPES or t in _AGY_METADATA_TYPES:
        return True
    if o.get("isSidechain"):
        return True
    if t == "assistant" and isinstance(o.get("message"), dict):
        content = o["message"].get("content")
        if content is None or isinstance(content, str):
            return True
        if isinstance(content, list):
            return all(
                isinstance(b, dict) and b.get("type") in ("text", "thinking", "redacted_thinking", "tool_use")
                for b in content
            )
        return False
    if t == "user" and isinstance(o.get("message"), dict) and o.get("isMeta"):
        return True
    if t == "PLANNER_RESPONSE" and not o.get("tool_calls"):
        return True
    if t == "USER_INPUT":
        return True
    if t == "GENERIC":
        return True
    if t == "event_msg":
        pl = o.get("payload")
        if isinstance(pl, dict):
            pt = pl.get("type")
            if pt in _CODEX_METADATA_EVENT_MSGS:
                return True
            if pt == "item_completed":
                item = pl.get("item")
                if isinstance(item, dict) and item.get("type") in _CODEX_METADATA_ITEM_TYPES:
                    return True
    if t == "response_item":
        pl = o.get("payload")
        if isinstance(pl, dict) and pl.get("type") in _CODEX_METADATA_RESPONSE_TYPES:
            return True
    return False


def _mark_seen(call_id: str, state: dict[str, Any]) -> bool:
    """Return True if `call_id` was NOT seen before (and record it); False if duplicate."""
    if not call_id:
        return True
    seen = state.setdefault("seen_call_ids", [])
    if not isinstance(seen, list):
        seen = []
        state["seen_call_ids"] = seen
    if call_id in seen:
        return False
    seen.append(call_id)
    if len(seen) > _MAX_SEEN_CALL_IDS:
        del seen[: len(seen) - _MAX_SEEN_CALL_IDS]
    return True


def _process_agy_obj(
    o: dict[str, Any], state: dict[str, Any], now_ts: float, out: list[TranscriptEvent]
) -> bool:
    """Parse one agy transcript dict; return True if recognized as an agy record."""
    t = o.get("type")
    ts = parse_iso_timestamp(o.get("created_at")) or now_ts
    c = o.get("content") if isinstance(o.get("content"), str) else ""

    if t == "USER_INPUT":
        if "<USER_REQUEST>" in c:
            out.append(UserMessage(timestamp=ts))
        return True

    if t == "CHECKPOINT":
        out.append(CompactBoundary(timestamp=ts))
        return True

    if t == "PLANNER_RESPONSE":
        tcs = o.get("tool_calls")
        if isinstance(tcs, list) and tcs:
            step_idx = o.get("step_index")
            batch: list[list[Any]] = []
            for idx, tc in enumerate(tcs):
                if not isinstance(tc, dict):
                    continue
                name = str(tc.get("name") or "")
                args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                cmd = ""
                if name == "run_command":
                    cmd = unquote_json_str(args.get("CommandLine") or args.get("toolSummary") or "")
                    state["last_cmd"] = cmd
                elif name in ("write_file", "edit_file"):
                    cmd = unquote_json_str(args.get("Path") or "")
                call_id = str(tc.get("id") or (f"agy:{step_idx}:{idx}" if step_idx is not None else ""))
                out.append(
                    ToolStarted(
                        call_id=call_id,
                        tool_name=name,
                        command=cmd,
                        timestamp=ts,
                        is_background=False,
                    )
                )
                batch.append([name, cmd, call_id, ts])
            state["pending_tools"] = batch
        return True

    if t in ("GENERIC", "RUN_COMMAND"):
        pending = state.get("pending_tools")
        slot = pending.pop(0) if isinstance(pending, list) and pending else None
        t0: float | None = None
        call_id = ""
        if isinstance(slot, list) and len(slot) >= 2:
            tool_name = str(slot[0] or "")
            cmd = str(slot[1] or "")
            if len(slot) >= 3:
                call_id = str(slot[2] or "")
            if len(slot) >= 4 and isinstance(slot[3], (int, float)):
                t0 = float(slot[3])
            if tool_name != "run_command":
                return True  # Ignore read_file / read_board / edit_file output; not a shell result.
        else:
            cmd = str(state.get("last_cmd") or "")

        head_lines = "\n".join(c.splitlines()[:3])
        if "Tool is running as a background task" in head_lines:
            m = _BG_START_RE.search(c[:500])
            if m:
                tid = m.group(1)
                raw_desc = (m.group(2) or "").strip()
                desc = (raw_desc.splitlines() or [""])[0].strip()
                eff_cmd = (cmd or desc) if slot is not None else (desc or cmd)
                bg_starts = state.setdefault("bg_starts", {})
                if isinstance(bg_starts, dict):
                    bg_starts[tid] = [ts, eff_cmd]
                out.append(
                    ToolStarted(
                        call_id=tid,
                        tool_name="run_command",
                        command=eff_cmd,
                        timestamp=ts,
                        is_background=True,
                    )
                )
            return True

        m_exit = _EXIT_CODE_RE.search(c[:800])
        if m_exit:
            code = int(m_exit.group(1))
            dur = max(0.0, ts - t0) if t0 is not None else None
            step_idx = o.get("step_index")
            dedup_id = call_id or (f"agy-step:{step_idx}" if step_idx is not None else "")
            if _mark_seen(dedup_id, state):
                out.append(
                    ToolFinished(
                        call_id=dedup_id,
                        tool_name="run_command",
                        command=cmd,
                        exit_code=code,
                        duration_s=dur,
                        output=c,
                        timestamp=ts,
                    )
                )
        return True

    if t == "SYSTEM_MESSAGE":
        m = _BG_DONE_RE.search(c)
        if not m:
            return True
        tid = m.group(1)
        if not _mark_seen(f"agy-bg:{tid}", state):
            return True
        mts = _MSG_TS_RE.search(c)
        end_ts = (parse_iso_timestamp(mts.group(1)) if mts else None) or ts
        bg_starts = state.setdefault("bg_starts", {})
        entry = bg_starts.pop(tid, None) if isinstance(bg_starts, dict) else None
        cmd = ""
        dur_s: float | None = None
        if isinstance(entry, list) and len(entry) >= 2:
            t0_bg = float(entry[0])
            cmd = str(entry[1] or "")
            dur_s = max(0.0, end_ts - t0_bg)
        elif isinstance(entry, str):
            cmd = entry
        # A canceled task ran for this long but never returned, so it has no exit code.
        m_exit = _EXIT_CODE_RE.search(c[:800]) if m.group(2) == "finished" else None
        exit_code = int(m_exit.group(1)) if m_exit else None
        out.append(
            ToolFinished(
                call_id=tid,
                tool_name="run_command",
                command=cmd,
                exit_code=exit_code,
                duration_s=dur_s,
                output=c,
                timestamp=end_ts,
            )
        )
        return True

    return False


def _process_claude_obj(
    o: dict[str, Any],
    state: dict[str, Any],
    now_ts: float,
    out: list[TranscriptEvent],
    *,
    allow_sidechain: bool = False,
) -> bool:
    """Parse one Claude Code transcript dict; return True if recognized."""
    if o.get("isSidechain") and not allow_sidechain:
        return True
    t = o.get("type")
    ts = parse_iso_timestamp(o.get("timestamp")) or now_ts

    if t == "system":
        if o.get("subtype") == "compact_boundary":
            out.append(CompactBoundary(timestamp=ts))
        return True

    msg = o.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None

    if t == "assistant" and isinstance(msg, dict):
        if isinstance(content, list):
            starts = state.setdefault("claude_tool_starts", {})
            for b in content:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                name = str(b.get("name") or "")
                tid = str(b.get("id") or "")
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                cmd = ""
                is_bg = False
                if name == "Bash":
                    cmd = _normalize_command(inp.get("command"))
                    is_bg = bool(inp.get("run_in_background"))
                elif name in ("Write", "Edit", "MultiEdit"):
                    cmd = str(inp.get("file_path") or "")
                if tid and isinstance(starts, dict):
                    starts[tid] = [ts, cmd, name, is_bg]
                out.append(
                    ToolStarted(
                        call_id=tid,
                        tool_name=name,
                        command=cmd,
                        timestamp=ts,
                        is_background=is_bg,
                    )
                )
        return True

    if t == "user":
        if o.get("isCompactSummary"):
            out.append(CompactBoundary(timestamp=ts))
            return True
        if isinstance(content, list):
            starts = state.setdefault("claude_tool_starts", {})
            has_tool_result = False
            for b in content:
                if not isinstance(b, dict) or b.get("type") != "tool_result":
                    continue
                has_tool_result = True
                tid = str(b.get("tool_use_id") or "")
                if tid and not _mark_seen(f"claude:{tid}", state):
                    continue
                entry = starts.pop(tid, None) if isinstance(starts, dict) else None
                t0: float | None = None
                cmd = ""
                name = "Bash"
                is_bg = isinstance(entry, list) and len(entry) >= 4 and bool(entry[3])
                if isinstance(entry, list) and len(entry) >= 2:
                    t0 = float(entry[0])
                    cmd = str(entry[1] or "")
                    if len(entry) >= 3 and entry[2]:
                        name = str(entry[2])
                elif isinstance(entry, str):
                    cmd = entry
                out_text = _extract_claude_text(b.get("content"))
                is_blocked = False
                exit_code: int | None
                if b.get("is_error"):
                    if "BLOCKED:" in out_text[:300] or "PreToolUse" in out_text[:300]:
                        is_blocked = True
                        exit_code = None
                    else:
                        m_exit = _EXIT_CODE_RE.search(out_text[:400])
                        exit_code = int(m_exit.group(1)) if m_exit else 1
                else:
                    # A background launch is acknowledged at once; the command has no outcome yet.
                    exit_code = None if is_bg or _CLAUDE_BG_ACK_RE.match(out_text) else 0
                dur_s = max(0.0, ts - t0) if t0 is not None else None
                out.append(
                    ToolFinished(
                        call_id=tid,
                        tool_name=name,
                        command=cmd,
                        exit_code=exit_code,
                        duration_s=dur_s,
                        output=out_text,
                        timestamp=ts,
                        is_blocked=is_blocked,
                    )
                )
            if not has_tool_result and not o.get("isMeta"):
                out.append(UserMessage(timestamp=ts))
            return True
        if isinstance(content, str) and not o.get("isMeta"):
            out.append(UserMessage(timestamp=ts))
            return True
        return True

    return False


def _extract_codex_fn_command(name: str, raw_args: Any) -> str:
    """Extract shell command or patch text from Codex function_call / custom_tool_call args."""
    if name == "apply_patch":
        if isinstance(raw_args, str):
            s = raw_args.strip()
            if s.startswith("{"):
                try:
                    d = json.loads(s)
                    if isinstance(d, dict):
                        return str(d.get("input") or d.get("patch") or d.get("command") or raw_args)
                except ValueError:
                    pass
            return raw_args
        if isinstance(raw_args, dict):
            return str(raw_args.get("input") or raw_args.get("patch") or raw_args.get("command") or "")
        return ""

    parsed: dict[str, Any] | None = None
    if isinstance(raw_args, dict):
        parsed = raw_args
    elif isinstance(raw_args, str):
        s = raw_args.strip()
        if s.startswith("{"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    parsed = obj
            except ValueError:
                parsed = None
        else:
            return raw_args
    if isinstance(parsed, dict):
        for key in ("cmd", "command", "script", "input"):
            val = parsed.get(key)
            if val is not None:
                return _normalize_command(val)
    return ""


def _process_codex_obj(
    o: dict[str, Any], state: dict[str, Any], now_ts: float, out: list[TranscriptEvent]
) -> bool:
    """Parse one Codex rollout dict (both response_item and event_msg); return True if recognized."""
    t = o.get("type")
    ts = parse_iso_timestamp(o.get("timestamp")) or now_ts

    if t == "compacted":
        out.append(CompactBoundary(timestamp=ts))
        return True

    pl = o.get("payload")
    if not isinstance(pl, dict):
        return False

    if t == "event_msg":
        pt = pl.get("type")
        if pt == "user_message":
            out.append(UserMessage(timestamp=ts))
            return True
        if pt == "item_completed":
            item = pl.get("item")
            if not isinstance(item, dict):
                return False
            itype = item.get("type")
            if itype == "CommandExecution":
                cid = str(item.get("id") or "")
                if cid and not _mark_seen(f"codex-ce:{cid}", state):
                    return True
                cmd = _normalize_command(item.get("command"))
                ec_raw = item.get("exit_code")
                exit_code = ec_raw if isinstance(ec_raw, int) and not isinstance(ec_raw, bool) else None
                dur_s: float | None = None
                dur_obj = item.get("duration")
                if isinstance(dur_obj, dict):
                    secs = dur_obj.get("secs")
                    nanos = dur_obj.get("nanos", 0)
                    if isinstance(secs, (int, float)) and isinstance(nanos, (int, float)):
                        dur_s = max(0.0, float(secs) + float(nanos) / 1e9)
                if dur_s is None:
                    s_ms = pl.get("started_at_ms")
                    c_ms = pl.get("completed_at_ms")
                    if isinstance(s_ms, (int, float)) and isinstance(c_ms, (int, float)):
                        dur_s = max(0.0, (float(c_ms) - float(s_ms)) / 1000.0)
                output = str(item.get("aggregated_output") or "")
                out.append(
                    ToolFinished(
                        call_id=cid,
                        tool_name="CommandExecution",
                        command=cmd,
                        exit_code=exit_code,
                        duration_s=dur_s,
                        output=output,
                        timestamp=ts,
                    )
                )
                return True
            if itype == "FileChange":
                cid = str(item.get("id") or "")
                if cid and not _mark_seen(f"codex-fc:{cid}", state):
                    return True
                changes = item.get("changes")
                paths = ", ".join(str(k) for k in changes.keys()) if isinstance(changes, dict) else ""
                out.append(
                    ToolFinished(
                        call_id=cid,
                        tool_name="FileChange",
                        command=paths,
                        exit_code=0,
                        duration_s=None,
                        output=str(item.get("stdout") or ""),
                        timestamp=ts,
                    )
                )
                return True
            if itype == "UserMessage":
                content = item.get("content")
                first_txt = _extract_claude_text(content).lstrip()
                if not first_txt.startswith(_CODEX_GUARDIAN_PREFIX):
                    out.append(UserMessage(timestamp=ts))
                return True
        return False

    if t == "response_item":
        pt = pl.get("type")
        if pt == "compaction":
            out.append(CompactBoundary(timestamp=ts))
            return True

        starts = state.setdefault("codex_tool_starts", {})

        if pt == "function_call":
            name = str(pl.get("name") or "")
            cid = str(pl.get("call_id") or pl.get("id") or "")
            raw_args = pl.get("arguments")
            if raw_args is None:
                raw_args = pl.get("args")
            cmd = _extract_codex_fn_command(name, raw_args) if (name in _CODEX_SHELL_TOOLS or name == "apply_patch") else ""
            if cid and isinstance(starts, dict):
                starts[cid] = [ts, cmd, name]
            out.append(
                ToolStarted(
                    call_id=cid,
                    tool_name=name,
                    command=cmd,
                    timestamp=ts,
                    is_background=False,
                )
            )
            return True

        if pt == "custom_tool_call":
            name = str(pl.get("name") or "")
            cid = str(pl.get("call_id") or pl.get("id") or "")
            raw_in = pl.get("input")
            if raw_in is None:
                raw_in = pl.get("arguments")
            if name == "exec":
                # Modern Codex V8 JS orchestration tool; real inner shell commands emit
                # `event_msg` `item_completed` `CommandExecution`. Keep non-shell name so
                # JS code is not misparsed as bash or double-counted.
                eff_name = "codex_js_exec"
                cmd = ""
            elif name in _CODEX_SHELL_TOOLS or name == "apply_patch":
                eff_name = name
                cmd = _extract_codex_fn_command(name, raw_in)
            else:
                eff_name = name
                cmd = ""
            if cid and isinstance(starts, dict):
                starts[cid] = [ts, cmd, eff_name]
            out.append(
                ToolStarted(
                    call_id=cid,
                    tool_name=eff_name,
                    command=cmd,
                    timestamp=ts,
                    is_background=False,
                )
            )
            return True

        if pt in ("function_call_output", "custom_tool_call_output"):
            cid = str(pl.get("call_id") or pl.get("id") or "")
            if cid and not _mark_seen(f"codex:{cid}", state):
                return True
            entry = starts.pop(cid, None) if isinstance(starts, dict) else None
            t0: float | None = None
            cmd = ""
            name = "exec_command"
            if isinstance(entry, list) and len(entry) >= 3:
                t0 = float(entry[0])
                cmd = str(entry[1] or "")
                name = str(entry[2] or "exec_command")
            out_text, exit_code, dur_s = _parse_codex_output(pl.get("output"))
            if dur_s is None and t0 is not None:
                dur_s = max(0.0, ts - t0)
            out.append(
                ToolFinished(
                    call_id=cid,
                    tool_name=name,
                    command=cmd,
                    exit_code=exit_code,
                    duration_s=dur_s,
                    output=out_text,
                    timestamp=ts,
                )
            )
            return True

    return False


def read_new_jsonl_lines(
    transcript: Path,
    prev_offset: int,
    *,
    initial_tail_bytes: int = INITIAL_TAIL_BYTES,
) -> tuple[list[dict[str, Any]], int, int, int]:
    """Read newly appended JSONL lines without advancing past a half-written trailing line.

    Returns `(objs, new_offset, non_empty_lines, bad_json_lines)`.
    """
    if not transcript.is_file():
        return [], prev_offset, 0, 0
    try:
        size = transcript.stat().st_size
    except OSError:
        return [], prev_offset, 0, 0

    discard_partial = False
    if prev_offset < 0:
        start = max(0, size - initial_tail_bytes)
        discard_partial = start > 0
    elif size < prev_offset:
        start = 0  # file truncated / rotated
    elif size == prev_offset:
        return [], prev_offset, 0, 0
    else:
        start = prev_offset

    try:
        with transcript.open("rb") as fh:
            fh.seek(start)
            if discard_partial:
                fh.readline()  # align to next complete line when seeking into tail
            base_offset = fh.tell()
            raw = fh.read()
    except OSError:
        return [], prev_offset, 0, 0

    if not raw:
        return [], base_offset, 0, 0

    # If the trailing chunk does not end with a newline, verify whether the trailing
    # fragment is complete JSON. If truncated/in-progress, leave offset right before it
    # so the next poll reads the completed line cleanly.
    effective_raw = raw
    if not raw.endswith(b"\n"):
        last_nl = raw.rfind(b"\n")
        tail_frag = raw[last_nl + 1 :] if last_nl >= 0 else raw
        if tail_frag.strip():
            try:
                parsed_tail = json.loads(tail_frag.decode("utf-8"))
                if not isinstance(parsed_tail, dict):
                    effective_raw = raw[: last_nl + 1] if last_nl >= 0 else b""
            except (UnicodeDecodeError, ValueError):
                effective_raw = raw[: last_nl + 1] if last_nl >= 0 else b""

    new_offset = base_offset + len(effective_raw)
    if not effective_raw:
        return [], prev_offset, 0, 0

    objs: list[dict[str, Any]] = []
    non_empty_lines = 0
    bad_json_lines = 0
    for line in effective_raw.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        non_empty_lines += 1
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                objs.append(obj)
            else:
                bad_json_lines += 1
        except ValueError:
            bad_json_lines += 1
    return objs, new_offset, non_empty_lines, bad_json_lines


def parse_transcript_objects(
    objs: list[dict[str, Any]],
    state: dict[str, Any],
    *,
    now_ts: float,
    allow_sidechain: bool = False,
    source_name: str = "",
    bad_json_lines: int = 0,
) -> tuple[list[TranscriptEvent], int, str | None]:
    """Normalize parsed JSONL dicts into `(events, non_metadata_lines, canary_warning)`."""
    events: list[TranscriptEvent] = []
    non_metadata_lines = bad_json_lines

    for o in objs:
        if not isinstance(o, dict):
            non_metadata_lines += 1
            continue
        before = len(events)
        t = o.get("type")
        recognized = False
        if t in ("USER_INPUT", "PLANNER_RESPONSE", "GENERIC", "RUN_COMMAND", "SYSTEM_MESSAGE", "CHECKPOINT"):
            recognized = _process_agy_obj(o, state, now_ts, events)
        elif t in ("assistant", "user", "system"):
            recognized = _process_claude_obj(o, state, now_ts, events, allow_sidechain=allow_sidechain)
        elif t in ("response_item", "event_msg", "compacted"):
            recognized = _process_codex_obj(o, state, now_ts, events)

        emitted = len(events) > before
        if not emitted and not _is_known_metadata_line(o):
            # Recognized record that wasn't a known metadata-only shape and emitted 0 events
            # (or an unknown schema line altogether) counts toward schema-drift canary.
            if not recognized:
                non_metadata_lines += 1
            elif t in ("response_item", "event_msg"):
                # Unrecognized payload subtype inside response_item/event_msg.
                non_metadata_lines += 1

    # Hooks read a few lines per tool call, so unknown lines add up across reads until one parses.
    unknown = 0 if events else int(state.get("canary_unknown_lines") or 0) + non_metadata_lines
    state["canary_unknown_lines"] = unknown
    canary_warning: str | None = None
    if unknown >= CANARY_MIN_LINES:
        state["canary_unknown_lines"] = 0
        count = int(state.get("canary_zero_parsed") or 0) + 1
        state["canary_zero_parsed"] = count
        last_warn = float(state.get("canary_last_warn") or 0.0)
        if now_ts - last_warn >= CANARY_COOLDOWN_S:
            state["canary_last_warn"] = now_ts
            label = source_name or "transcript"
            canary_warning = (
                f"TRANSCRIPT PARSER CANARY: parsed 0 events from {unknown} non-metadata "
                f"JSONL lines in {label} (canary_zero_parsed={count}). Possible runtime transcript "
                "schema drift — inspect transcript_event_adapter.py before telemetry goes blind."
            )

    return events, non_metadata_lines, canary_warning


def read_and_parse_transcript(
    transcript: Path,
    state: dict[str, Any],
    *,
    now_ts: float | None = None,
    allow_sidechain: bool = False,
    initial_tail_bytes: int = INITIAL_TAIL_BYTES,
    mid_session_attach_bytes: int = MID_SESSION_ATTACH_BYTES,
) -> ParseResult:
    """Incrementally read & normalize new events from `transcript`, updating `state` in place."""
    ts_now = time.time() if now_ts is None else now_ts
    prev_offset = int(state.get("offset", -1))
    objs, new_offset, non_empty_lines, bad_json_lines = read_new_jsonl_lines(
        transcript, prev_offset, initial_tail_bytes=initial_tail_bytes
    )
    if new_offset == prev_offset:
        return ParseResult(
            events=[],
            new_offset=prev_offset,
            advanced=False,
            is_mid_session_attach=False,
            non_empty_lines=0,
            non_metadata_lines=0,
            canary_warning=None,
        )

    state["offset"] = new_offset
    is_mid_attach = prev_offset < 0 and new_offset > mid_session_attach_bytes
    events, non_metadata_lines, canary_warning = parse_transcript_objects(
        objs,
        state,
        now_ts=ts_now,
        allow_sidechain=allow_sidechain,
        source_name=transcript.name,
        bad_json_lines=bad_json_lines,
    )
    bound_adapter_state(state)
    return ParseResult(
        events=events,
        new_offset=new_offset,
        advanced=True,
        is_mid_session_attach=is_mid_attach,
        non_empty_lines=non_empty_lines,
        non_metadata_lines=non_metadata_lines,
        canary_warning=canary_warning,
    )
