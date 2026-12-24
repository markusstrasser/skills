#!/usr/bin/env python3
# Gov-ID: hook:uv-worktree-venv-guard
# goal: stop `uv run` building a second ~700 MB .venv inside a linked git worktree
# verifier: hooks/test_pretool_uv_worktree_venv_guard.py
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
import shlex
import sys
import tomllib
from pathlib import Path

_HOOKS_DIR = str(Path(__file__).resolve().parent)
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

from lib_bash_cmd_strip import shell_scan  # noqa: E402

_UV_RUN = re.compile(r"\buv\s+run\b")
_NO_PROJECT_ENV = re.compile(r"--(?:no-project|isolated|script)\b")
_WORD = r"('[^']*'|\"[^\"]*\"|[^\s;&|()<>]+)"
_ASSIGN = re.compile(r"(?:^|(?<=[\s;&|(]))([A-Za-z_][A-Za-z0-9_]*)=" + _WORD)
_CD = re.compile(r"(?:^|(?<=[\s;&|(]))cd\s+" + _WORD)
_DIR_FLAG = re.compile(r"--(?:directory|project)(?:=|\s+)" + _WORD)
_SEGMENT_END = re.compile(r"&&|\|\||[;|\n]")
_VAR = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_SHELL_C_CMD = re.compile(
    r"(?:^|(?<=[\s;&|(]))(?:(?:/[^\s;&|()<>]*/)?(?:ba|z)?sh)\s+(?:-[a-zA-Z]*c[a-zA-Z]*)\s+(?:--\s+)?('[^']*'|\"(?:\\.|[^\"\\])*\")"
)
_PREFIX_CONTROL_WORDS = frozenset({"if", "elif", "then", "else", "do", "while", "until", "!", "{", "("})
_PREFIX_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _masked(cmd: str) -> list[bool]:
    """True at every offset inside quotes, escapes, comments, or heredoc bodies."""
    return shell_scan(cmd)[0]


def _is_shell_c_command_pos(seg_prefix: str) -> bool:
    """True if the text preceding `bash -c` inside its segment leaves `bash` in command position."""
    # Trim anything up to and including the last unquoted `(` or `{` (subshell / `$(` / `{`).
    last_open = -1
    quote = ""
    i = 0
    while i < len(seg_prefix):
        ch = seg_prefix[i]
        if quote == "'":
            if ch == "'":
                quote = ""
            i += 1
        elif quote == '"':
            if ch == "\\" and i + 1 < len(seg_prefix):
                i += 2
                continue
            if ch == '"':
                quote = ""
            i += 1
        else:
            if ch == "\\" and i + 1 < len(seg_prefix):
                i += 2
                continue
            if ch in "'\"":
                quote = ch
            elif ch in "({":
                last_open = i
            i += 1
    tail = seg_prefix[last_open + 1 :].strip()
    if not tail:
        return True
    try:
        toks = shlex.split(tail)
    except ValueError:
        return False
    idx = 0
    n = len(toks)
    while idx < n:
        t = toks[idx]
        if t in _PREFIX_CONTROL_WORDS or _PREFIX_ASSIGN_RE.match(t):
            idx += 1
            continue
        base = os.path.basename(t)
        if base in ("command", "nohup"):
            idx += 1
            continue
        if base == "exec":
            idx += 1
            while idx < n and toks[idx] in ("-c", "-l", "-a"):
                idx += 2 if toks[idx] == "-a" else 1
            continue
        if base == "time":
            idx += 1
            if idx < n and toks[idx] == "-p":
                idx += 1
            continue
        if base == "nice":
            idx += 1
            if idx < n and toks[idx] == "-n":
                idx += 2
            elif idx < n and re.fullmatch(r"-[+-]?\d+", toks[idx]):
                idx += 1
            continue
        if base == "caffeinate":
            idx += 1
            while idx < n:
                if toks[idx] == "-t":
                    idx += 2
                elif re.fullmatch(r"-[dimsuw]+", toks[idx]):
                    idx += 1
                else:
                    break
            continue
        if base in ("timeout", "gtimeout"):
            idx += 1
            while idx < n and toks[idx].startswith("-"):
                opt = toks[idx]
                if opt == "--":
                    idx += 1
                    break
                idx += 2 if opt in ("-k", "-s", "--kill-after", "--signal") else 1
            if idx < n:
                idx += 1  # duration
            continue
        if base == "stdbuf":
            idx += 1
            while idx < n and toks[idx].startswith("-"):
                idx += 2 if toks[idx] in ("-i", "-o", "-e") else 1
            continue
        if base == "env":
            idx += 1
            while idx < n:
                opt = toks[idx]
                if opt in ("-i", "-0", "--"):
                    idx += 1
                    if opt == "--":
                        break
                elif opt in ("-u", "-C", "-S"):
                    idx += 2
                elif _PREFIX_ASSIGN_RE.match(opt):
                    idx += 1
                else:
                    break
            continue
        if base in ("bgrun", "watchdog-run.sh"):
            dd = next((k for k in range(idx + 1, n) if toks[k] == "--"), -1)
            if dd != -1:
                idx = dd + 1
                continue
        return False
    return True


# Programs whose remaining words are text, patterns or paths. Any other program ahead of a
# `uv run` is taken for a launcher (`xargs`, `sudo`, `lane run n --`, `$W`, `./wt.sh`): a list of
# known launchers would miss about 1 in 20 of the real worktree calls it was replayed against.
_TEXT_COMMANDS = frozenset(
    "echo printf print grep egrep fgrep rg ag git sed awk cat ls man which type whence alias "
    "llmx claude codex agentlogs emb".split()
)
_RUNNER_OPTION = re.compile(r"-.*|\d+|\{\}|%")


def _open_command(prefix: str) -> str:
    """The unfinished simple command at the end of `prefix`: what follows the innermost open
    paren or brace, a lone `&`, or a case arm. Closed `$(...)`, `${...}` and backticks collapse
    to a placeholder, so `X=$(date +%s) ` still reads as one assignment."""
    levels = [""]
    i, n = 0, len(prefix)
    while i < n:
        ch = prefix[i]
        if ch == "\\":
            levels[-1] += " " if prefix[i + 1 : i + 2] == "\n" else prefix[i : i + 2]
            i += 2
            continue
        if ch in "'\"`":
            j = i + 1
            while j < n and prefix[j] != ch:
                j += 2 if ch != "'" and prefix[j] == "\\" else 1
            levels[-1] += "``" if ch == "`" else prefix[i : j + 1]
            i = j + 1
            continue
        if ch in "({":
            levels.append("")
        elif ch in ")}":
            if len(levels) > 1:
                levels.pop()
                levels[-1] += "_"
            elif ch == ")":
                levels[-1] = ""
        elif ch == "&" and prefix[i - 1 : i] not in ("<", ">") and prefix[i + 1 : i + 2] != ">":
            levels[-1] = ""
        else:
            levels[-1] += ch
        i += 1
    return levels[-1].strip()


def _is_uv_command_pos(prefix: str) -> bool:
    """True if a `uv run` after `prefix` (its segment so far) is run, not passed as text."""
    try:
        toks = shlex.split(_open_command(prefix))
    except ValueError:
        return True
    while not _is_shell_c_command_pos(shlex.join(toks)):
        head = next(
            k for k in range(len(toks)) if not _is_shell_c_command_pos(shlex.join(toks[: k + 1]))
        )
        if os.path.basename(toks[head]) in _TEXT_COMMANDS:
            return False
        rest = head + 1  # a launcher: judge what it launches (`xargs -0 echo uv run`)
        while rest < len(toks) and _RUNNER_OPTION.fullmatch(toks[rest]):
            rest += 1
        toks = toks[rest:]
    return True


def _uv_start(cmd: str, mask: list[bool], start: int) -> int | None:
    """Where the executable word ending in this `uv` begins (`/opt/homebrew/bin/uv` whole), or
    None when the word is another program or an argument (`my-uv run`)."""
    begin = start
    while begin and (mask[begin - 1] or cmd[begin - 1] not in " \t\r\n;&|()<>`"):
        begin -= 1
    word = cmd[begin:start]
    return begin if not word or word.endswith("/") else None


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


def _shared_venv_for_script(
    cmd: str,
    start_here: Path | None,
    initial_names: dict[str, str] | None = None,
) -> Path | None:
    """Return the single shared main `.venv` ONLY when EVERY env-consuming `uv run` in `cmd`
    resolves to that same shared worktree venv; otherwise None (never leak across projects)."""
    if "uv" not in cmd or not _UV_RUN.search(cmd):
        return None
    mask = _masked(cmd)
    spans = [(m.start(), m.end()) for m in _SEGMENT_END.finditer(cmd) if not mask[m.start()]]
    events: list[tuple[int, str, re.Match]] = []
    for kind, pattern in (("assign", _ASSIGN), ("cd", _CD), ("uv", _UV_RUN)):
        events.extend((m.start(), kind, m) for m in pattern.finditer(cmd) if not mask[m.start()])
    names: dict[str, str] = dict(initial_names or {})
    here: Path | None = start_here
    targets: list[Path | None] = []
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
        else:
            bounds = _segment(spans, start, match.end(), len(cmd))
            uv_start = _uv_start(cmd, mask, start)
            if uv_start is None or not _is_uv_command_pos(cmd[bounds[0] : uv_start]):
                continue
            if chosen_everywhere or bounds[0] in chosen_segments:
                continue
            segment = cmd[match.end() : bounds[1]]
            if _NO_PROJECT_ENV.search(segment):
                continue
            flag = _DIR_FLAG.search(segment)
            target = _resolve(flag.group(1), here, names) if flag else here
            located = _linked_worktree_project(target) if target is not None else None
            shared = shared_env(*located) if located else None
            targets.append(shared)
    if not targets or any(t is None for t in targets):
        return None
    unique = set(targets)
    return targets[0] if len(unique) == 1 else None


def rewrite(cmd: str, cwd: str) -> tuple[str, list[str]] | None:
    """The command with each worktree-bound `uv run` prefixed (before the whole executable
    path, and only where the shell runs it), plus the venvs used; None if unchanged.

    Also inspects `bash -c` / `sh -c` / `zsh -lc` payloads (including behind `bgrun ... --`,
    `exec`, subshells `(bash -c ...)`, and command substitutions `OUT=$(bash -c ...)`) and
    injects `env UV_PROJECT_ENVIRONMENT=<main>/.venv UV_NO_SYNC=1` directly before the matched
    shell binary ONLY when every env-consuming `uv run` inside resolves to the same shared
    worktree venv (never leaking into unrelated projects).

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
            if not _is_shell_c_command_pos(cmd[bounds[0] : start]):
                continue
            inner = _unquote_shell_c(match.group(1), names)
            shared = _shared_venv_for_script(inner, here, names)
            if shared is not None:
                inserts.append((start, shared))
        elif here is not None:
            bounds = _segment(spans, start, match.end(), len(cmd))
            uv_start = _uv_start(cmd, mask, start)
            if uv_start is None or not _is_uv_command_pos(cmd[bounds[0] : uv_start]):
                continue
            segment = cmd[match.end() : bounds[1]]
            if _NO_PROJECT_ENV.search(segment):
                continue
            flag = _DIR_FLAG.search(segment)
            target = _resolve(flag.group(1), here, names) if flag else here
            located = _linked_worktree_project(target) if target is not None else None
            shared = shared_env(*located) if located else None
            if shared is not None:
                inserts.append((uv_start, shared))
    if not inserts:
        return None
    out = cmd
    for start, shared in sorted(inserts, reverse=True):
        out = f"{out[:start]}env UV_PROJECT_ENVIRONMENT={shlex.quote(str(shared))} UV_NO_SYNC=1 {out[start:]}"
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
