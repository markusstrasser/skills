#!/usr/bin/env python3
"""codex_hook_shim.py — normalize Claude-dialect hook output to Codex's contract.

Claude Code and Codex CLI share a hook *firing* model but differ on the
*output/decision* contract. Our shared hooks (skills/hooks/*.sh + per-project
.claude/hooks) all speak Claude's dialect:

  - exit 2 with the block reason on EITHER stdout (as `{"decision":"block",...}`)
    or stderr (as plain text), and
  - advisory injection as a TOP-LEVEL `{"decision":"allow","additionalContext":"…"}`
    on stdout.

Codex (>=0.137) enforces a stricter shape, extracted from its binary's error
strings:

  - "PreToolUse hook exited with code 2 but did not write a blocking reason to
    stderr"  -> exit 2 REQUIRES a non-empty reason on STDERR.
  - "hook returned invalid pre-tool-use JSON output" -> any STDOUT on a
    JSON-parsed hook event must be valid Codex-schema JSON, i.e.
    `{"hookSpecificOutput": {"hookEventName": "<EVT>", "additionalContext": "…"}}`,
    NOT top-level `additionalContext`.
  - "decision:block without a non-empty reason" -> block needs a reason.

`codex_parity_sync.py` wraps every generated `.codex/hooks.json` command with
this shim (passing the event via CODEX_HOOK_EVENT). The Claude path and the hook
bodies stay untouched — translation happens only on the Codex side, at runtime.

Contract: read the hook payload on stdin, run the real command with that stdin,
capture (stdout, stderr, exit), re-emit in Codex's shape. Fail OPEN — if the
shim itself errors, pass the inner command's raw output/exit through unchanged.

Usage (as emitted by codex_parity_sync):
    CODEX_HOOK_EVENT=PreToolUse python3 codex_hook_shim.py '<full hook command>'
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from typing import NamedTuple

# The invocation log grew to 1.6 GB between 2026-08-20 and 2026-10-20 with no
# rotation. Past this size it is renamed aside and zstd-compressed (~30x).
INVOCATION_LOG_ROTATE_BYTES = 256 * 1024 * 1024
# Compressed archives kept per rotation (newest by mtime). At the pre-consolidation rate
# (~33 MB/day, 2026-10-20..24) a 256 MB rotation is ~8 days, so 12 archives cover ~90+
# days; fewer hook processes per call only stretch that window.
INVOCATION_LOG_KEEP_ARCHIVES = 12

# Events whose stdout Codex parses as JSON.
JSON_STDOUT_EVENTS = {
    "SessionStart",
    "UserPromptSubmit",
    "PreToolUse",
    "PermissionRequest",
    "PostToolUse",
    "Stop",
    "SubagentStart",
    "SubagentStop",
    "PostCompact",
}
# Events where a non-JSON stdout line is accepted as plain advisory text.
PLAIN_TEXT_OK_EVENTS = {"SessionStart", "UserPromptSubmit", "SubagentStart"}
# Events where free-form advisory text is meaningful and can be lifted into
# additionalContext when a hook prints plain text instead of JSON.
ADDITIONAL_CONTEXT_EVENTS = {"PreToolUse", "PostToolUse", "UserPromptSubmit"}
# Events whose Codex JSON output schema declares additionalProperties:false with
# NO hookSpecificOutput property (only continue/stopReason/suppressOutput/
# systemMessage, plus decision/reason on Stop/SubagentStop).
NO_HOOK_SPECIFIC_EVENTS = {"PostCompact", "Stop", "SubagentStop"}

REASON_KEYS = ("reason", "permissionDecisionReason", "additionalContext", "message", "stopReason")

_PATCH_BEGIN = "*** Begin Patch"
_PATCH_END = "*** End Patch"
_PATCH_ADD_PREFIX = "*** Add File:"
_PATCH_UPDATE_PREFIX = "*** Update File:"
_PATCH_DELETE_PREFIX = "*** Delete File:"
_PATCH_MOVE_PREFIX = "*** Move to:"


class FileMutation(NamedTuple):
    operation: str  # "add" | "update" | "delete" | "move"
    source_path: str
    destination_path: str | None = None


def _resolve_mutation_path(raw_path: str, cwd: str = "") -> str:
    p = raw_path.strip()
    if not p:
        return ""
    if p == "~" or p.startswith("~/"):
        p = os.path.expanduser(p)
    if cwd and not os.path.isabs(p):
        return os.path.normpath(os.path.join(cwd, p))
    return os.path.normpath(p)


def _extract_apply_patch_sections(command_text: str, cwd: str = "") -> list[tuple[FileMutation, str]]:
    """Parse Codex `apply_patch` text into `[(FileMutation, added_lines_text), ...]`.

    Handles `*** Add File:`, `*** Update File:`, `*** Delete File:`, `*** Move to:`,
    multi-file patches, heredoc-wrapped `apply_patch <<'EOF' ... EOF`, and relative
    paths resolved against `cwd`. Ignores diff-body lines prefixed with `+`/`-`/` `.
    """
    if not command_text:
        return []
    lines = command_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    has_begin = any(ln.strip() == _PATCH_BEGIN for ln in lines)
    in_patch = not has_begin

    sections: list[tuple[FileMutation, str]] = []
    cur_op: str | None = None
    cur_src: str = ""
    cur_dst: str | None = None
    cur_added: list[str] = []

    def _flush() -> None:
        nonlocal cur_op, cur_src, cur_dst, cur_added
        if cur_op and cur_src:
            sections.append(
                (
                    FileMutation(operation=cur_op, source_path=cur_src, destination_path=cur_dst),
                    "\n".join(cur_added),
                )
            )
        cur_op = None
        cur_src = ""
        cur_dst = None
        cur_added = []

    eff_cwd = cwd
    if has_begin:
        prefix = command_text.split(_PATCH_BEGIN, 1)[0]
        m_cd = re.search(r"\bcd\s+(?:\"([^\"]+)\"|'([^']+)'|([^\s;&|]+))", prefix)
        if m_cd:
            cd_dir = next((g for g in m_cd.groups() if g), "")
            if cd_dir and cd_dir != "-":
                resolved_cd = _resolve_mutation_path(cd_dir, cwd)
                if resolved_cd:
                    eff_cwd = resolved_cd

    for line in lines:
        # Require column-0 patch envelope markers so indented diff context lines
        # like ` *** End Patch` can never prematurely terminate parsing.
        if line == _PATCH_BEGIN:
            _flush()
            in_patch = True
            continue
        if not in_patch:
            continue
        if line == _PATCH_END:
            _flush()
            if has_begin:
                in_patch = False
            continue
        # Only column-0 `*** ...` directives can start file headers (diff body lines
        # start with `+`, `-`, ` `, or `@@`).
        if line.startswith(_PATCH_ADD_PREFIX):
            _flush()
            path = _resolve_mutation_path(line[len(_PATCH_ADD_PREFIX) :], eff_cwd)
            if path:
                cur_op, cur_src, cur_dst = "add", path, None
            continue
        if line.startswith(_PATCH_UPDATE_PREFIX):
            _flush()
            path = _resolve_mutation_path(line[len(_PATCH_UPDATE_PREFIX) :], eff_cwd)
            if path:
                cur_op, cur_src, cur_dst = "update", path, None
            continue
        if line.startswith(_PATCH_DELETE_PREFIX):
            _flush()
            path = _resolve_mutation_path(line[len(_PATCH_DELETE_PREFIX) :], eff_cwd)
            if path:
                cur_op, cur_src, cur_dst = "delete", path, None
            continue
        if line.startswith(_PATCH_MOVE_PREFIX) and cur_op == "update":
            dest = _resolve_mutation_path(line[len(_PATCH_MOVE_PREFIX) :], eff_cwd)
            if dest:
                cur_op = "move"
                cur_dst = dest
            continue
        if cur_op in ("add", "update", "move") and line.startswith("+"):
            cur_added.append(line[1:])

    _flush()
    return sections


def extract_apply_patch_mutations(command_text: str, cwd: str = "") -> list[FileMutation]:
    """Extract normalized `FileMutation(operation, source_path, destination_path)` entries from `apply_patch`."""
    return [mut for mut, _ in _extract_apply_patch_sections(command_text, cwd=cwd)]


def _translate_apply_patch_payloads(event: str, payload: str) -> list[str] | None:
    """When Codex sends `tool_name == 'apply_patch'` on PreToolUse/PostToolUse, return one
    normalized `tool_name='Edit'` JSON payload per mutated file path (both source and
    destination for moves), populating both `tool_input.file_path` and top-level `file_path`.
    """
    if event not in ("PreToolUse", "PostToolUse") or not payload.strip():
        return None
    try:
        data = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("tool_name") != "apply_patch":
        return None
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return None
    raw_cmd = ti.get("command") or ti.get("input") or ti.get("patch") or ""
    if not isinstance(raw_cmd, str) or not raw_cmd.strip():
        return None
    cwd = str(data.get("cwd") or "")
    sections = _extract_apply_patch_sections(raw_cmd, cwd=cwd)
    if not sections:
        return None

    targets: list[tuple[str, str]] = []
    seen_paths: set[str] = set()
    for mut, added_text in sections:
        for path in (mut.source_path, mut.destination_path):
            if path and path not in seen_paths:
                seen_paths.add(path)
                targets.append((path, added_text))

    out_payloads: list[str] = []
    for fp, added_text in targets:
        norm = dict(data)
        norm["tool_name"] = "Edit"
        norm["file_path"] = fp
        norm_ti = dict(ti)
        norm_ti["file_path"] = fp
        if added_text and "new_string" not in norm_ti:
            norm_ti["new_string"] = added_text
        norm["tool_input"] = norm_ti
        out_payloads.append(json.dumps(norm, ensure_ascii=False))
    return out_payloads or None


def _is_block_result(rc: int, stdout: str) -> bool:
    if rc == 2:
        return True
    text = stdout.strip()
    if not text:
        return False
    try:
        obj = json.loads(text)
    except ValueError:
        return False
    return isinstance(obj, dict) and obj.get("decision") == "block"


def _merge_advisory_outputs(outputs: list[str], event: str) -> str:
    """Merge normalized stdout JSON strings across multi-file apply_patch hook runs."""
    contexts: list[str] = []
    last_obj: dict | None = None
    for raw in outputs:
        norm = _normalize_stdout(raw, event).strip()
        if not norm:
            continue
        try:
            obj = json.loads(norm)
        except ValueError:
            if norm not in contexts:
                contexts.append(norm)
            continue
        if isinstance(obj, dict):
            last_obj = obj
            hs = obj.get("hookSpecificOutput")
            if isinstance(hs, dict):
                ac = hs.get("additionalContext")
                if isinstance(ac, str) and ac.strip() and ac.strip() not in contexts:
                    contexts.append(ac.strip())
            sm = obj.get("systemMessage")
            if isinstance(sm, str) and sm.strip() and sm.strip() not in contexts:
                contexts.append(sm.strip())
    if contexts:
        return json.dumps(
            {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n\n".join(contexts)}}
        )
    return json.dumps(last_obj) if last_obj is not None else ""


def _resolve_agent_tty(start_pid: int | None = None) -> tuple[int, str]:
    """Find the interactive Codex/Claude parent pid + writable tty device.

    Hook subprocesses are spawned by this shim (no controlling terminal). The
  agent process that owns the Ghostty tab is our parent (or one hop up).
    """
    pid = start_pid if start_pid is not None else os.getppid()
    for _ in range(6):
        if pid <= 1:
            break
        try:
            ps = subprocess.run(
                ["ps", "-p", str(pid), "-o", "tty=,command="],
                capture_output=True,
                text=True,
                timeout=1,
            )
            line = (ps.stdout or "").strip()
        except Exception:
            line = ""
        tty = ""
        if line:
            parts = line.split(None, 1)
            tty = parts[0] if parts else ""
        if tty and tty not in ("?", "-", "??"):
            dev = tty if tty.startswith("/dev/") else f"/dev/{tty}"
            return pid, dev
        try:
            pid = int(
                subprocess.run(
                    ["ps", "-p", str(pid), "-o", "ppid="],
                    capture_output=True,
                    text=True,
                    timeout=1,
                ).stdout.strip()
                or "0"
            )
        except Exception:
            break
    return start_pid or os.getppid(), ""


def _hook_env(event: str, payload: str, agent_pid: int, tty: str) -> dict[str, str]:
    env = os.environ.copy()
    env["COCKPIT_AGENT_PID"] = str(agent_pid)
    env["CLAUDE_PID"] = str(agent_pid)
    if tty:
        env["COCKPIT_TTY"] = tty
    if event == "PreToolUse" and payload.strip():
        try:
            data = json.loads(payload)
            tool = data.get("tool_name") if isinstance(data, dict) else None
            if isinstance(tool, str) and tool:
                env["CLAUDE_TOOL_NAME"] = tool
        except json.JSONDecodeError:
            pass
    return env


def _flush_tab_title(agent_pid: int, tty: str) -> None:
    """Consume one pending title without putting TTY discovery on every hook."""
    path = f"/tmp/cockpit-tab-pending-{agent_pid}"
    if not os.path.isfile(path):
        return

    claim_path = f"{path}.{os.getpid()}.claim"
    try:
        os.replace(path, claim_path)
    except OSError:
        return
    try:
        title = open(claim_path, encoding="utf-8").read().strip()
        if not title:
            return
        if not tty:
            _resolved_pid, tty = _resolve_agent_tty(agent_pid)
        if tty:
            with open(tty, "w", encoding="utf-8") as tty_file:
                tty_file.write(f"\033]2;{title}\007")
    except Exception:
        pass
    finally:
        try:
            os.unlink(claim_path)
        except OSError:
            pass


def _extract_reason(stdout: str) -> str:
    """Best-effort block reason from a hook's stdout."""
    text = stdout.strip()
    if not text:
        return ""
    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(d, dict):
        for key in REASON_KEYS:
            val = d.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        hs = d.get("hookSpecificOutput")
        if isinstance(hs, dict):
            val = hs.get("additionalContext")
            if isinstance(val, str) and val.strip():
                return val.strip()
    return text


def _normalize_stdout(stdout: str, event: str) -> str:
    """Reshape Claude-dialect stdout into Codex's JSON contract.

    Returns the stdout string to emit (possibly empty to suppress).
    """
    if event not in JSON_STDOUT_EVENTS:
        return stdout
    text = stdout.strip()
    if not text:
        return ""

    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        # Non-JSON stdout on a JSON-parsed event. Preserve as advisory where that
        # is meaningful; otherwise suppress (Codex would reject raw text, and a
        # stray echo is not worth a hard error).
        if event in PLAIN_TEXT_OK_EVENTS:
            return stdout
        if event in ADDITIONAL_CONTEXT_EVENTS:
            return json.dumps(
                {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
            )
        return ""

    if not isinstance(d, dict):
        return ""

    changed = False

    if event in NO_HOOK_SPECIFIC_EVENTS:
        # Codex PostCompact/Stop/SubagentStop schemas reject hookSpecificOutput
        # and top-level additionalContext (additionalProperties: false). Strip
        # both and fold any advisory text cleanly into top-level systemMessage.
        folded: list[str] = []
        if "additionalContext" in d:
            ac = d.pop("additionalContext")
            if isinstance(ac, str) and ac.strip():
                folded.append(ac.strip())
            changed = True
        if "hookSpecificOutput" in d:
            hs = d.pop("hookSpecificOutput")
            if isinstance(hs, dict):
                ac = hs.get("additionalContext")
                if isinstance(ac, str) and ac.strip():
                    folded.append(ac.strip())
                sm = hs.get("systemMessage")
                if isinstance(sm, str) and sm.strip():
                    folded.append(sm.strip())
            changed = True
        if folded:
            existing_sm = d.get("systemMessage")
            parts: list[str] = []
            if isinstance(existing_sm, str) and existing_sm.strip():
                parts.append(existing_sm.strip())
            for item in folded:
                if item not in parts:
                    parts.append(item)
            d["systemMessage"] = "\n\n".join(parts)
            changed = True
        # A block decision must carry a non-empty reason.
        if d.get("decision") == "block" and not (d.get("reason") or "").strip():
            d["reason"] = _extract_reason(text) or "blocked"
            changed = True
        if not d:
            return ""
        return json.dumps(d) if changed else stdout

    # Lift a top-level additionalContext into hookSpecificOutput (Codex's shape).
    if "additionalContext" in d:
        ac = d.pop("additionalContext")
        hs = d.get("hookSpecificOutput")
        if not isinstance(hs, dict):
            hs = {}
        hs.setdefault("hookEventName", event)
        hs["additionalContext"] = ac
        d["hookSpecificOutput"] = hs
        changed = True

    # Ensure any hookSpecificOutput carries the correct hookEventName.
    hs = d.get("hookSpecificOutput")
    if isinstance(hs, dict) and hs.get("hookEventName") != event:
        hs["hookEventName"] = event
        changed = True

    # Codex applies a PreToolUse rewrite only with permissionDecision:"allow" (allow is
    # its rewrite channel; allow without updatedInput is rejected). Without it Codex
    # marks the hook Failed and runs the original command. Its shell handlers then
    # require a string `command` (missing => the tool call errors), so any other
    # updatedInput shape is dropped: the command runs unrewritten.
    # Source: codex-rs/hooks/src/engine/output_parser.rs, core/src/tools/handlers/mod.rs.
    if event == "PreToolUse" and isinstance(hs, dict) and "updatedInput" in hs:
        upd = hs["updatedInput"]
        if isinstance(upd, dict) and isinstance(upd.get("command"), str):
            if hs.get("permissionDecision") != "allow":
                hs["permissionDecision"] = "allow"
                changed = True
        else:
            hs.pop("updatedInput")
            changed = True

    # A block decision must carry a non-empty reason.
    if d.get("decision") == "block" and not (d.get("reason") or "").strip():
        d["reason"] = _extract_reason(text) or "blocked"
        changed = True

    return json.dumps(d) if changed else stdout


def _pending_tool_metadata(payload: str) -> dict:
    """Receipt-only metadata; never retain pending input values or raw payload."""
    try:
        data = json.loads(payload)
    except (ValueError, TypeError):
        return {"shape": "invalid_json"}
    if not isinstance(data, dict):
        return {"shape": "not_object"}
    tool_name = data.get("tool_name")
    tool_input = data.get("tool_input")
    tool_id = data.get("tool_use_id")
    safe_name = isinstance(tool_name, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", tool_name)
    safe_keys = isinstance(tool_input, dict) and len(tool_input) <= 128 and all(
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key) for key in tool_input
    )
    result = {"shape": "valid" if safe_name and safe_keys and isinstance(tool_id, str) and tool_id else "invalid_fields"}
    if safe_name:
        result["tool_name"] = tool_name
    if safe_keys:
        result["tool_input_keys"] = sorted(tool_input)
    if isinstance(tool_id, str) and tool_id:
        try:
            encoded_id = tool_id.encode()
        except UnicodeEncodeError:
            result["shape"] = "invalid_fields"
        else:
            result["tool_use_id_sha256"] = hashlib.sha256(encoded_id).hexdigest()
    return result


def _prune_invocation_archives(log_path: str, keep: int = INVOCATION_LOG_KEEP_ARCHIVES) -> None:
    """Delete compressed archives beyond the newest `keep` (by mtime). Only finished
    `.zst` files count, so an in-flight compression is never touched. Fail open."""
    stem = os.path.basename(log_path).removesuffix(".jsonl")
    log_dir = os.path.dirname(log_path)
    try:
        archives = [
            os.path.join(log_dir, name)
            for name in os.listdir(log_dir)
            if name.startswith(stem + "-") and name.endswith(".jsonl.zst")
        ]
        archives.sort(key=os.path.getmtime, reverse=True)
    except OSError:
        return
    for stale in archives[keep:]:
        try:
            os.remove(stale)
        except OSError:
            pass


def _rotate_invocation_log(log_path: str) -> None:
    try:
        if os.path.getsize(log_path) < INVOCATION_LOG_ROTATE_BYTES:
            return
        # Per-process name: concurrent hooks never overwrite each other's rotation.
        rotated = log_path.removesuffix(".jsonl") + f"-until-{time.strftime('%Y-%m-%d')}-{os.getpid()}.jsonl"
        os.rename(log_path, rotated)
    except OSError:
        return
    _prune_invocation_archives(log_path)
    zstd = shutil.which("zstd") or next(
        (p for p in ("/opt/homebrew/bin/zstd", "/usr/local/bin/zstd") if os.path.exists(p)), None)
    if zstd:  # --rm drops the plain copy only after a successful compress
        subprocess.Popen([zstd, "-q", "-19", "--rm", rotated], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        return 0
    command = argv[1]
    if "pretool-bash-dispatch.py" in command and "--harness" not in command:
        command = f"{command} --harness codex"
    event = os.environ.get("CODEX_HOOK_EVENT", "")
    payload = sys.stdin.read()
    try:
        agent_pid = int(os.environ.get("COCKPIT_AGENT_PID", ""))
    except ValueError:
        agent_pid = 0
    agent_pid = agent_pid or os.getppid()
    agent_tty = os.environ.get("COCKPIT_TTY", "")
    started_at = time.monotonic()
    translated_payloads = _translate_apply_patch_payloads(event, payload)
    stdout = ""
    stderr = ""
    rc = 0
    if translated_payloads:
        collected_out: list[str] = []
        collected_err: list[str] = []
        blocked = False
        for tp in translated_payloads:
            tp_env = _hook_env(event, tp, agent_pid, agent_tty)
            try:
                proc = subprocess.run(
                    command,
                    input=tp,
                    text=True,
                    capture_output=True,
                    shell=True,
                    executable="/bin/bash",
                    env=tp_env,
                )
            except Exception:
                continue
            if event == "PreToolUse" and _is_block_result(proc.returncode, proc.stdout):
                stdout, stderr, rc = proc.stdout, proc.stderr, proc.returncode
                blocked = True
                break
            if proc.stdout:
                collected_out.append(proc.stdout)
            if proc.stderr:
                collected_err.append(proc.stderr)
            if proc.returncode != 0 and rc == 0:
                rc = proc.returncode
        if not blocked:
            stdout = _merge_advisory_outputs(collected_out, event)
            stderr = "".join(collected_err)
    else:
        hook_env = _hook_env(event, payload, agent_pid, agent_tty)
        try:
            proc = subprocess.run(
                command,
                input=payload,
                text=True,
                capture_output=True,
                shell=True,
                executable="/bin/bash",
                env=hook_env,
            )
        except Exception:
            # Could not even launch the inner hook — fail open, do not block.
            return 0
        stdout, stderr, rc = proc.stdout, proc.stderr, proc.returncode
    duration_ms = round((time.monotonic() - started_at) * 1000)

    _flush_tab_title(agent_pid, agent_tty)

    # Invocation log — the only ground truth that Codex actually fired the hook
    # (codex#25875 shipped a silent no-fire regression; this makes the next one
    # a one-line grep instead of a debugging session). Fail open.
    try:
        log_path = os.path.expanduser("~/.codex/log/hook_shim_invocations.jsonl")
        _rotate_invocation_log(log_path)
        with open(log_path, "a") as f:
            f.write(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "event": event,
                        "cmd": command.split()[0] if command.split() else "",
                        "rc": rc,
                        "duration_ms": duration_ms,
                        **({"pending_tool": _pending_tool_metadata(payload)}
                           if event == "PreToolUse" else {}),
                    }
                )
                + "\n"
            )
    except Exception:
        pass

    try:
        out_norm = _normalize_stdout(stdout, event)
        err_norm = stderr
        # exit 2 with empty stderr: Codex needs the reason on stderr.
        if rc == 2 and not stderr.strip():
            err_norm = _extract_reason(stdout) or "hook blocked (exit 2)"
    except Exception:
        # Normalizer bug must never break the agent — pass raw through.
        out_norm, err_norm = stdout, stderr

    if out_norm:
        sys.stdout.write(out_norm)
    if err_norm:
        sys.stderr.write(err_norm)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
