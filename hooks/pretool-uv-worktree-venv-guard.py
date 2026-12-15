#!/usr/bin/env python3
# Gov-ID: hook:uv-worktree-venv-guard
# goal: stop `uv run` building a second ~700 MB .venv inside a linked git worktree
# verifier: evals/graders/governance/no_redundant_worktree_venv.py
# blast_radius: shared (PreToolUse Bash; fires only when `uv run` resolves into a linked worktree)
"""pretool-uv-worktree-venv-guard.py — a linked worktree of a virtual project shares main's venv.

`uv run` creates `<project>/.venv` when the project has none. In a linked worktree that is a
second ~700 MB environment: genomics lanes and their parent built four in 24 hours
(2026-10-26/27), one inside a peer session's suite worktree. When the project is virtual (uv
installs no package for it, so nothing in the venv points back at main's source) and the
worktree's pyproject.toml and uv.lock equal the main checkout's, the main .venv is the right
environment: the gate prefixes each such `uv run` with `env UV_PROJECT_ENVIRONMENT=<main>/.venv
UV_NO_SYNC=1` (env, so `exec`, `nohup` or `timeout` before it still work). It rewrites on every
fire but explains the rewrite only on the first one in each session (marker under
`${XDG_CACHE_HOME:-~/.cache}/uv-worktree-venv-guard/<session_id>`); later rewrites are silent. A packaged project, a worktree whose dependency files differ, or one
that already has its own .venv passes untouched: there a separate environment is correct.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

_UV_RUN = re.compile(r"\buv\s+run\b")
_NO_PROJECT_ENV = re.compile(r"--(?:no-project|isolated|script)\b")
_WORD = r"('[^']*'|\"[^\"]*\"|[^\s;&|()<>]+)"
_ASSIGN = re.compile(r"(?:^|(?<=[\s;&|(]))([A-Za-z_][A-Za-z0-9_]*)=" + _WORD)
_CD = re.compile(r"(?:^|(?<=[\s;&|(]))cd\s+" + _WORD)
_DIR_FLAG = re.compile(r"--(?:directory|project)(?:=|\s+)" + _WORD)
_SEGMENT_END = re.compile(r"&&|\|\||[;|\n]")
_HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
_VAR = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_SHELL_C_CMD = re.compile(
    r"(?:^|(?<=[\s;&|(]))(?:(?:/[^\s;&|()<>]*/)?(?:ba|z)?sh)\s+(?:-[a-zA-Z]*c[a-zA-Z]*)\s+(?:--\s+)?('[^']*'|\"(?:\\.|[^\"\\])*\")"
)
_OUTER_PREFIX_SKIP = re.compile(
    r"^\s*(?:(?:if|elif|then|else|do|!|\{)\s+)*"
)


def _masked(cmd: str) -> list[bool]:
    """True at every offset inside quotes or a heredoc body, where no command starts."""
    mask = [False] * len(cmd)
    quote = ""
    for index, char in enumerate(cmd):
        if quote:
            mask[index] = True
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
            mask[index] = True
    for match in _HEREDOC.finditer(cmd):
        if mask[match.start()]:
            continue
        body_start = cmd.find("\n", match.end())
        if body_start < 0:
            continue
        cursor = body_start + 1
        while cursor < len(cmd):
            line_end = cmd.find("\n", cursor)
            line_end = len(cmd) if line_end < 0 else line_end
            line = cmd[cursor:line_end]
            if (line.lstrip("\t") if match.group(1) else line) == match.group(3):
                break
            cursor = line_end + 1
        for index in range(body_start, min(cursor, len(cmd))):
            mask[index] = True
    return mask


def _resolve(word: str, base: Path | None, names: dict[str, str]) -> Path | None:
    text = word[1:-1] if word[:1] in "'\"" and word[-1:] == word[:1] else word
    if word[:1] != "'":
        text = _VAR.sub(lambda m: names.get(m.group(1) or m.group(2), m.group(0)), text)
    if "$" in text or "`" in text or text == "-":
        return None
    if text == "~" or text.startswith("~/"):
        text = os.path.expanduser(text)
    path = Path(text)
    if not path.is_absolute():
        if base is None:
            return None
        path = base / path
    return path.resolve()


def _linked_worktree_project(start: Path) -> tuple[Path, Path] | None:
    """(project root inside a linked worktree, its counterpart in the main checkout)."""
    project = None
    for directory in [start, *start.parents]:
        if project is None and (directory / "pyproject.toml").is_file():
            project = directory
        dot_git = directory / ".git"
        if dot_git.is_dir():
            return None
        if dot_git.is_file():
            text = dot_git.read_text(errors="replace").strip()
            if project is None or not text.startswith("gitdir:"):
                return None
            gitdir = (directory / text.split(":", 1)[1].strip()).resolve()
            if gitdir.parent.name != "worktrees":
                return None  # a submodule, not a linked worktree
            commondir = gitdir / "commondir"
            common = (
                (gitdir / commondir.read_text().strip()).resolve()
                if commondir.is_file()
                else gitdir.parent.parent
            )
            return project, common.parent / project.relative_to(directory)
    return None


def _is_package(project: Path) -> bool:
    try:
        data = tomllib.loads((project / "pyproject.toml").read_text())
    except Exception:
        return True  # unreadable: assume uv installs it, so never share
    declared = (data.get("tool") or {}).get("uv", {}).get("package")
    return bool(declared) if declared is not None else "build-system" in data


def _same_bytes(left: Path, right: Path) -> bool:
    if left.exists() != right.exists():
        return False
    return not left.exists() or left.read_bytes() == right.read_bytes()


def shared_env(project: Path, main_project: Path) -> Path | None:
    """The main checkout's venv when this worktree project can safely use it."""
    shared = main_project / ".venv"
    if (project / ".venv").exists() or not shared.is_dir() or _is_package(project):
        return None
    if not all(_same_bytes(project / n, main_project / n) for n in ("pyproject.toml", "uv.lock")):
        return None
    return shared


def _segment(spans: list[tuple[int, int]], start: int, end: int, size: int) -> tuple[int, int]:
    """Bounds of the simple command holding [start, end): the nearest unquoted separators."""
    return (
        max((stop for _, stop in spans if stop <= start), default=0),
        min((begin for begin, _ in spans if begin >= end), default=size),
    )


def _governs_later(cmd: str, match: re.Match, bounds: tuple[int, int]) -> bool:
    """An exported or standalone assignment sets the variable for the commands after it; a prefix
    assignment (`VAR=x cmd`) sets it for that one command only."""
    head = cmd[bounds[0] : match.start()].split()
    tail = cmd[match.end() : bounds[1]].split()
    if head[:1] in (["export"], ["declare"], ["typeset"]):
        return True
    return all("=" in word for word in head + tail)


def _unquote_shell_c(word: str, outer_names: dict[str, str]) -> str:
    """Unquote a `bash -c`/`sh -c` payload; expand outer vars inside double quotes."""
    if len(word) >= 2 and word[0] == "'" and word[-1] == "'":
        return word[1:-1]
    if len(word) >= 2 and word[0] == '"' and word[-1] == '"':
        inner = re.sub(r'\\(["\\$`\n])', r"\1", word[1:-1])
        return _VAR.sub(lambda m: outer_names.get(m.group(1) or m.group(2), m.group(0)), inner)
    return word


def _shared_venvs_in_script(
    cmd: str,
    start_here: Path | None,
    initial_names: dict[str, str] | None = None,
) -> list[Path]:
    """Return shared main `.venv` paths needed by unquoted `uv run` calls inside `cmd`."""
    if "uv" not in cmd or not _UV_RUN.search(cmd):
        return []
    mask = _masked(cmd)
    spans = [(m.start(), m.end()) for m in _SEGMENT_END.finditer(cmd) if not mask[m.start()]]
    events: list[tuple[int, str, re.Match]] = []
    for kind, pattern in (("assign", _ASSIGN), ("cd", _CD), ("uv", _UV_RUN)):
        events.extend((m.start(), kind, m) for m in pattern.finditer(cmd) if not mask[m.start()])
    names: dict[str, str] = dict(initial_names or {})
    here: Path | None = start_here
    needed: list[Path] = []
    chosen_everywhere = False
    chosen_segments: set[int] = set()
    for start, kind, match in sorted(events, key=lambda event: event[0]):
        if kind == "assign":
            value = match.group(2)
            names[match.group(1)] = value[1:-1] if value[:1] in "'\"" else value
            if match.group(1) == "UV_PROJECT_ENVIRONMENT":
                bounds = _segment(spans, start, match.end(), len(cmd))
                if _governs_later(cmd, match, bounds):
                    chosen_everywhere = True
                else:
                    chosen_segments.add(bounds[0])
        elif kind == "cd":
            here = _resolve(match.group(1), here, names)
        elif chosen_everywhere or _segment(spans, start, match.end(), len(cmd))[0] in chosen_segments:
            continue
        elif here is not None:
            end = _SEGMENT_END.search(cmd, match.end())
            segment = cmd[match.end() : end.start() if end else len(cmd)]
            if _NO_PROJECT_ENV.search(segment):
                continue
            flag = _DIR_FLAG.search(segment)
            target = _resolve(flag.group(1), here, names) if flag else here
            located = _linked_worktree_project(target) if target is not None else None
            shared = shared_env(*located) if located else None
            if shared is not None:
                needed.append(shared)
    return needed


def rewrite(cmd: str, cwd: str) -> tuple[str, list[str]] | None:
    """The command with each worktree-bound `uv run` prefixed, plus the venvs used; None if unchanged.

    Also inspects `bash -c` / `sh -c` / `zsh -lc` payloads (including behind `bgrun ... --`,
    closing the 2026-12-09 `bgrun -- bash -c "... uv run ..."` bypass) and injects
    `env UV_PROJECT_ENVIRONMENT=<main>/.venv UV_NO_SYNC=1` before the outer command so no
    fragile nested-quote surgery is needed.

    A caller's own UV_PROJECT_ENVIRONMENT is kept where the shell applies it: a prefix assignment
    covers its own command, an exported or standalone one every command after it.
    """
    if "uv" not in cmd or not _UV_RUN.search(cmd):
        return None
    mask = _masked(cmd)
    spans = [(m.start(), m.end()) for m in _SEGMENT_END.finditer(cmd) if not mask[m.start()]]
    events: list[tuple[int, str, re.Match]] = []
    for kind, pattern in (("assign", _ASSIGN), ("cd", _CD), ("uv", _UV_RUN), ("shell_c", _SHELL_C_CMD)):
        events.extend((m.start(), kind, m) for m in pattern.finditer(cmd) if not mask[m.start()])
    names: dict[str, str] = {}
    here: Path | None = Path(cwd).resolve() if cwd else None
    inserts: list[tuple[int, Path]] = []
    inserted_segments: set[int] = set()
    chosen_everywhere = False
    chosen_segments: set[int] = set()
    for start, kind, match in sorted(events, key=lambda event: event[0]):
        if kind == "assign":
            value = match.group(2)
            names[match.group(1)] = value[1:-1] if value[:1] in "'\"" else value
            if match.group(1) == "UV_PROJECT_ENVIRONMENT":
                bounds = _segment(spans, start, match.end(), len(cmd))
                if _governs_later(cmd, match, bounds):
                    chosen_everywhere = True
                else:
                    chosen_segments.add(bounds[0])
        elif kind == "cd":
            here = _resolve(match.group(1), here, names)
        elif chosen_everywhere or _segment(spans, start, match.end(), len(cmd))[0] in chosen_segments:
            continue
        elif kind == "shell_c":
            bounds = _segment(spans, start, match.end(), len(cmd))
            if bounds[0] in inserted_segments:
                continue
            inner = _unquote_shell_c(match.group(1), names)
            inner_shared = sorted({p for p in _shared_venvs_in_script(inner, here, names)})
            if len(inner_shared) == 1:
                seg_text = cmd[bounds[0] : bounds[1]]
                lead = _OUTER_PREFIX_SKIP.match(seg_text)
                ins_pos = bounds[0] + (lead.end() if lead else 0)
                inserts.append((ins_pos, inner_shared[0]))
                inserted_segments.add(bounds[0])
        elif here is not None:
            end = _SEGMENT_END.search(cmd, match.end())
            segment = cmd[match.end() : end.start() if end else len(cmd)]
            if _NO_PROJECT_ENV.search(segment):
                continue
            flag = _DIR_FLAG.search(segment)
            target = _resolve(flag.group(1), here, names) if flag else here
            located = _linked_worktree_project(target) if target is not None else None
            shared = shared_env(*located) if located else None
            if shared is not None:
                inserts.append((start, shared))
    if not inserts:
        return None
    out = cmd
    for start, shared in sorted(inserts, reverse=True):
        out = f"{out[:start]}env UV_PROJECT_ENVIRONMENT={shared} UV_NO_SYNC=1 {out[start:]}"
    return out, sorted({str(shared) for _, shared in inserts})


def _first_note_in_session(session_id: object) -> bool:
    """True the first time a session sees the note; any doubt (no id, I/O error) shows it."""
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", session_id):
        return True
    try:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        marker = base / "uv-worktree-venv-guard" / session_id
        marker.parent.mkdir(parents=True, exist_ok=True)
        with open(marker, "x"):
            pass
        return True
    except FileExistsError:
        return False
    except Exception:
        return True


def main(*, defer_auto_mode: bool = False) -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("tool_name") not in (None, "Bash", "Shell"):
        return 0
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0
    try:
        result = rewrite(tool_input.get("command", "") or "", payload.get("cwd") or "")
    except Exception:
        return 0
    if result is None:
        return 0
    command, envs = result
    is_auto = payload.get("permission_mode") == "auto"
    if not defer_auto_mode and is_auto:
        print(
            "BLOCK [uv-worktree-venv-guard]: `uv run` inside a linked worktree would build a "
            "duplicate ~700 MB .venv (same pyproject.toml and uv.lock as main; Claude Code auto "
            "mode rejects PreToolUse updatedInput rewrites and voids parallel siblings). "
            "Rerun with this exact command:\n"
            f"{command}",
            file=sys.stderr,
        )
        return 2
    note = (
        "uv-worktree-venv-guard: `uv run` here would build a separate ~700 MB .venv inside a "
        f"linked worktree, so it now runs with UV_PROJECT_ENVIRONMENT={', '.join(envs)} "
        "UV_NO_SYNC=1 (same pyproject.toml and uv.lock as the main checkout). Pass "
        "UV_PROJECT_ENVIRONMENT yourself, or `uv sync` in the worktree, to choose otherwise."
    )
    updated = dict(tool_input)
    updated["command"] = command
    output = {"hookEventName": "PreToolUse", "updatedInput": updated}
    if is_auto:
        # Deferred to pretool-bash-dispatch.py in auto mode: do not consume the once-per-session
        # note marker since the dispatcher converts any net rewrite to exit 2 on stderr.
        output["additionalContext"] = (
            "uv-worktree-venv-guard: `uv run` here would build a separate ~700 MB .venv inside a "
            f"linked worktree; share main's venv via UV_PROJECT_ENVIRONMENT={', '.join(envs)} "
            "UV_NO_SYNC=1 (same pyproject.toml and uv.lock as the main checkout)."
        )
    elif _first_note_in_session(payload.get("session_id")):
        output["additionalContext"] = note
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
