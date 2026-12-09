#!/usr/bin/env python3
"""PreToolUse gate for the REPL tool: run Bash blocking gates on its shell commands.

The REPL tool runs JavaScript whose Bun shell template literals (``$`git ...` ``)
execute shell commands that no Bash-matcher hook sees. This hook extracts each
``$`...` `` literal, replaces every ``${...}`` interpolation with a placeholder,
and runs the Bash dispatcher's MANIFEST gates on it as a synthetic Bash payload.

Only blocks are enforced. Rewrites cannot be applied to JavaScript, so a gate
that wanted to rewrite has its note (or a generic notice) passed on as
additionalContext; plain advisories are dropped. Fails open on any error.
"""
# Gov-ID: hook:repl-shell-gate
# goal: shell run from the REPL tool meets the same blocking gates as the Bash tool
# verifier: null
# blast_radius: shared
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
PLACEHOLDER = "__REPL_VAR__"
HOOK_NAME = "repl-shell-gate"


def _skip_js_string(code: str, i: int) -> int:
    """i at an opening quote/backtick; return index just past the closing one."""
    q = code[i]
    i += 1
    while i < len(code):
        c = code[i]
        if c == "\\":
            i += 2
            continue
        if c == q:
            return i + 1
        if q == "`" and code.startswith("${", i):
            i = _skip_interp(code, i + 2)
            continue
        i += 1
    return i


def _skip_interp(code: str, i: int) -> int:
    """i just past '${'; return index just past the matching '}'."""
    depth = 1
    while i < len(code):
        c = code[i]
        if c in "'\"`":
            i = _skip_js_string(code, i)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i


def _read_shell_literal(code: str, i: int) -> tuple[str, int]:
    """i just past the opening backtick of $`...`; return (command, end index)."""
    out: list[str] = []
    while i < len(code):
        c = code[i]
        if c == "\\" and i + 1 < len(code):
            nxt = code[i + 1]
            # \` and \$ are JS escapes for the literal char; keep other escapes as written.
            out.append(nxt if nxt in "`$\\" else c + nxt)
            i += 2
            continue
        if c == "`":
            return "".join(out), i + 1
        if code.startswith("${", i):
            out.append(PLACEHOLDER)
            i = _skip_interp(code, i + 2)
            continue
        out.append(c)
        i += 1
    return "".join(out), i


def extract_shell_commands(code: str) -> list[str]:
    """Every Bun $`...` literal in `code`, interpolations replaced by PLACEHOLDER.

    Skips JS comments and ordinary strings so a $` inside them is not read.
    """
    cmds: list[str] = []
    i, n = 0, len(code)
    while i < n:
        c = code[i]
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "$" and i + 1 < n and code[i + 1] == "`" and (i == 0 or not (code[i - 1].isalnum() or code[i - 1] in "_$")):
            cmd, i = _read_shell_literal(code, i + 2)
            if cmd.strip():
                cmds.append(cmd)
            continue
        if c in "'\"`":
            i = _skip_js_string(code, i)
            continue
        i += 1
    return cmds


def _load_dispatcher():
    spec = importlib.util.spec_from_file_location(
        "pretool_bash_dispatch", HOOKS_DIR / "pretool-bash-dispatch.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _log(action: str, detail: str, cmd: str = "") -> None:
    try:
        subprocess.run(
            [str(HOOKS_DIR / "hook-trigger-log.sh"), HOOK_NAME, action, detail, cmd],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        )
    except Exception:
        pass


def evaluate(envelope: dict, dispatch=None) -> dict | None:
    """Return the hook output object, or None for no output."""
    code = (envelope.get("tool_input") or {}).get("code")
    if not isinstance(code, str) or "$`" not in code:
        return None
    cmds = extract_shell_commands(code)
    if not cmds:
        return None
    d = dispatch or _load_dispatcher()
    notes: list[str] = []
    log_only = d._log_only_names() if hasattr(d, "_log_only_names") else {}
    for cmd in cmds:
        payload = dict(envelope)
        payload["tool_name"] = "Bash"
        payload["tool_input"] = {"command": cmd}
        raw = json.dumps(payload)
        for gate in d.MANIFEST:
            if not d._if_matches(gate["if"], cmd):
                continue
            try:
                result = gate["run"](raw)
            except Exception:
                continue
            kind, val = d._classify(result)
            if kind == "block":
                msg = val if isinstance(val, str) else json.dumps(val)
                _log("block", gate["name"], cmd)
                reason = f"In REPL shell command `{cmd[:120]}`: {msg}"
                return {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                }
            if kind == "mutate" and gate["name"] in log_only:
                _log("log-only", gate["name"], cmd)
                continue
            if kind == "mutate":
                note = d._mutate_note(result) or (
                    f"Bash gate {gate['name']} would rewrite this command to "
                    f"{json.dumps(val)[:300]}; REPL code cannot be rewritten, apply it yourself."
                )
                note = f"In REPL shell command `{cmd[:120]}` ({gate['name']}, rewrite not applied): {note}"
                if note not in notes:
                    notes.append(note)
                    _log("warn", gate["name"], cmd)
    if notes:
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "\n\n".join(notes)}}
    return None


def main() -> None:
    try:
        envelope = json.loads(sys.stdin.read() or "{}")
        if not isinstance(envelope, dict) or envelope.get("tool_name") != "REPL":
            sys.exit(0)
        out = evaluate(envelope)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
    if out:
        sys.stdout.write(json.dumps(out))
    sys.exit(0)


if __name__ == "__main__":
    main()
