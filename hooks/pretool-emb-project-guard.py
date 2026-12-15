#!/usr/bin/env python3
# Gov-ID: hook:emb-project-guard
# goal: stop ModuleNotFoundError: emb and prevent recreating ~/Projects/emb/.venv
#       by steering emb-touching python onto ~/.local/share/uv/tools/emb/bin/python
#       and ~/.local/bin/emb instead of bare python3 or `uv run --project ~/Projects/emb`
# verifier: --selftest
# blast_radius: shared (PreToolUse Bash; Cursor shell guards)
"""pretool-emb-project-guard.py — steer emb-touching python into the installed emb uv tool.

Measured (observe 2026-07-20 failures): missing-module:emb ×3/2d — Codex/Claude
invoking `scripts/blindspot_miner.py` or `from emb.embed import …` with
`uv run python3` from agent-infra/evals cwd. Updated 2026-12-09 after retiring
~/Projects/emb/.venv onto the single editable `uv tool install -e ~/Projects/emb[local,gemini]`
environment: steer onto `~/.local/share/uv/tools/emb/bin/python` and `~/.local/bin/emb`
so no agent recreates ~/Projects/emb/.venv or contends on ~/.cache/uv/.lock.
Prefer rewrite; fail-open.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_bash_cmd_strip import strip_heredocs, strip_quoted

_EMB_BIN = Path.home() / ".local" / "bin" / "emb"
_EMB_PYTHON = Path.home() / ".local" / "share" / "uv" / "tools" / "emb" / "bin" / "python"
_UV_RUN = re.compile(r"\buv\s+run\b")
# Only commands that execute Python can hit ModuleNotFoundError; `rg "from emb"` cannot.
_RUNS_PYTHON = re.compile(r"\b(?:python3?(?:\.\d+)?|uv\s+run|pytest)\b")
_EMB_PROJ_ARG = r"""['"]?(?:~|\$HOME|[^\s'"]*/)?(?:Projects/)?emb/?['"]?"""
_UV_RUN_EMB_PYTHON = re.compile(
    rf"\buv\s+run\s+--(?:project|directory)\s+{_EMB_PROJ_ARG}\s+python3?(?:\.\d+)?\b"
)
_UV_RUN_EMB_CLI = re.compile(
    rf"\buv\s+run\s+--(?:project|directory)\s+{_EMB_PROJ_ARG}\s+emb\b"
)
_UV_RUN_EMB_ANY = re.compile(
    rf"\buv\s+run\s+--(?:project|directory)\s+{_EMB_PROJ_ARG}(?:\s|$)"
)
_UV_RUN_BARE_PYTHON = re.compile(r"\buv\s+run\s+python3?(?:\.\d+)?\b")
_EMB_VENV_EXEC = re.compile(
    r"(?:~|\$HOME|/Users/[^/\s]+)?/?Projects/emb/\.venv/bin/(?:python3?(?:\.\d+)?|pytest|emb)\b"
)
_USES_EMB_TOOL_PYTHON = re.compile(
    r"(?:~|\$HOME|/Users/[^/\s]+)?/\.local/share/uv/tools/emb/bin/python3?(?:\.\d+)?\b"
    r"|\$\{?EMB_PYTHON\}?\b"
)
# Explicit non-emb project venv (e.g., personal/knowledge/.venv/bin/python or .venv/bin/pytest)
_USES_EXPLICIT_VENV = re.compile(
    r"(?:^|[\s;&|()])[^\s;&|()]*\.venv/bin/(?:python3?(?:\.\d+)?|pytest)\b"
)
_NEEDS_EMB = re.compile(
    r"\bblindspot_miner\.py\b"
    r"|\b(?:from|import)\s+emb(?:\.|\b)"
    r"|\bimportlib\.import_module\(\s*['\"]emb(?:\.|['\"])"
    r"|\b__import__\(\s*['\"]emb(?:\.|['\"])"
    r"|\bemb\.embed\b"
)


def _emb_python() -> Path:
    env = os.environ.get("EMB_PYTHON")
    if env:
        return Path(env).expanduser()
    return _EMB_PYTHON


def _emb_bin() -> Path:
    env = os.environ.get("EMB_BIN")
    if env:
        return Path(env).expanduser()
    return _EMB_BIN


def _needs_emb(cmd: str) -> bool:
    return bool(_NEEDS_EMB.search(cmd or ""))


def verdict(cmd: str, cwd: str = "") -> tuple[str, str]:
    """Return ('block'|'rewrite'|'pass', message_or_new_cmd)."""
    del cwd  # fleet-wide; not cwd-gated
    if not cmd or not cmd.strip():
        return "pass", ""

    no_heredoc = strip_heredocs(cmd)
    unquoted = strip_quoted(no_heredoc)
    emb_py = _emb_python()
    emb_bin = _emb_bin()

    # 1. Catch any real `uv run --project/--directory ~/Projects/emb ...` (even without
    #    `import emb` in the command) so agents never recreate ~/Projects/emb/.venv.
    if _UV_RUN.search(unquoted):
        if _UV_RUN_EMB_PYTHON.search(no_heredoc):
            return "rewrite", _UV_RUN_EMB_PYTHON.sub(str(emb_py), cmd, count=1)
        if _UV_RUN_EMB_CLI.search(no_heredoc):
            return "rewrite", _UV_RUN_EMB_CLI.sub(str(emb_bin), cmd, count=1)
        if _UV_RUN_EMB_ANY.search(no_heredoc):
            return (
                "block",
                "BLOCK: ~/Projects/emb/.venv is retired (do not run `uv run --project ~/Projects/emb`, "
                f"which recreates it). Use `{emb_py} …` or `{emb_bin} …`.",
            )

    # 2. Catch direct execution of the retired ~/Projects/emb/.venv/bin/...
    if _EMB_VENV_EXEC.search(unquoted):
        return (
            "block",
            "BLOCK: ~/Projects/emb/.venv is retired. Use "
            f"`{emb_py} …` or `{emb_bin} …` instead.",
        )

    # 3. Remaining checks apply only to commands that actually execute Python and touch emb.
    if not _needs_emb(no_heredoc) or not _RUNS_PYTHON.search(unquoted):
        return "pass", ""
    if _USES_EMB_TOOL_PYTHON.search(unquoted):
        return "pass", ""
    if _USES_EXPLICIT_VENV.search(unquoted):
        return "pass", ""

    if _UV_RUN.search(unquoted):
        if _UV_RUN_BARE_PYTHON.search(unquoted) and _UV_RUN_BARE_PYTHON.search(no_heredoc):
            return "rewrite", _UV_RUN_BARE_PYTHON.sub(str(emb_py), cmd, count=1)
        return (
            "block",
            "BLOCK: this command imports `emb` / runs `blindspot_miner.py` but "
            f"`uv run` is pinned to a non-emb project. Use: "
            f"`{emb_py} …` (or `{emb_bin} …` / `just blindspot`). "
            "Do NOT recreate ~/Projects/emb/.venv or pip-install emb/torch into another project.",
        )

    return (
        "block",
        "BLOCK: emb lives in the installed uv tool env. Run: "
        f"`{emb_py} …` (or `{emb_bin} …` / `just blindspot`). "
        "Bare python3 / wrong-cwd uv will ModuleNotFoundError: emb; "
        "do NOT use `uv run --project ~/Projects/emb`.",
    )


def _selftest() -> int:
    emb_py = str(_emb_python())
    emb_bin = str(_emb_bin())
    cases: list[tuple[str, str, str | None]] = [
        ("uv run python3 scripts/blindspot_miner.py --days 7", "rewrite", emb_py),
        ('uv run python3 -c "from emb.embed import EmbeddingEngine"', "rewrite", emb_py),
        ("uv run --project ~/Projects/emb python3 scripts/blindspot_miner.py", "rewrite", emb_py),
        ("uv run --project /Users/alien/Projects/emb emb search idx 'q'", "rewrite", emb_bin),
        ("uv run --project ~/Projects/emb pytest tests/", "block", None),
        ("~/Projects/emb/.venv/bin/python -c 'import emb'", "block", None),
        (f"{emb_py} scripts/blindspot_miner.py --days 7", "pass", None),
        ("~/.local/share/uv/tools/emb/bin/python -c 'from emb.embed import EmbeddingEngine'", "pass", None),
        ("/Users/alien/Projects/personal/knowledge/.venv/bin/python -c 'import emb'", "pass", None),
        ("just blindspot", "pass", None),
        ("uv run python3 scripts/doctor.py", "pass", None),
        ('rg -n "^from emb|import emb" src/', "pass", None),
        ("rg -n 'uv run --project ~/Projects/emb' scripts/", "pass", None),
        ('git commit -m "avoid uv run --project ~/Projects/emb python3"', "pass", None),
        ('python3 -c "from emb.embed import EmbeddingEngine"', "block", None),
        (
            "uv run --project /Users/alien/Projects/other-repo python3 "
            "scripts/blindspot_miner.py",
            "block",
            None,
        ),
    ]
    bad = 0
    for cmd, want, needle in cases:
        got, msg = verdict(cmd)
        ok = got == want
        if ok and want == "rewrite" and needle:
            ok = msg.startswith(needle) and "--project" not in msg
        if ok and want == "block":
            ok = emb_py in msg and "uv run --project /Users/alien/Projects/emb" not in msg
        bad += not ok
        print(f"  {'ok' if ok else 'FAIL'} want={want} got={got} cmd={cmd!r}")
        if want == "rewrite" and got == "rewrite":
            print(f"       → {msg}")
    print("PASS" if not bad else "FAIL", f"{len(cases) - bad}/{len(cases)}")
    return 1 if bad else 0


def main(*, defer_auto_mode: bool = False) -> int:
    if "--selftest" in sys.argv:
        return _selftest()
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("tool_name") not in (None, "Bash", "Shell"):
        return 0
    ti = payload.get("tool_input") or {}
    if not isinstance(ti, dict):
        return 0
    cmd = ti.get("command", "")
    cwd = payload.get("cwd") or ""
    action, msg = verdict(cmd, cwd)
    if action == "block":
        print(msg, file=sys.stderr)
        return 2
    if action == "rewrite" and msg:
        if not defer_auto_mode and payload.get("permission_mode") == "auto":
            print(
                "BLOCK [emb-project-guard]: use the installed `emb` uv tool instead of `uv run` "
                "(Claude Code auto mode rejects PreToolUse updatedInput rewrites and voids "
                "parallel siblings). Rerun with this exact command:\n"
                f"{msg}",
                file=sys.stderr,
            )
            return 2
        updated = dict(ti)
        updated["command"] = msg
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "updatedInput": updated,
                    }
                }
            )
        )
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
