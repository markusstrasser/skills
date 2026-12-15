#!/usr/bin/env python3
"""lib_git_stash_policy.py — Single-sourced `git stash` policy for PreToolUse guards.

Shared by `pretool-git-stash-guard.sh` and `pretool-bash-dispatch.py` so standalone
and dispatched behavior cannot drift:
- Quote-, escape-, comment-, and heredoc-aware segment splitting via `lib_bash_cmd_strip.shell_scan`.
- Path-limited safe branch restricted strictly to `git stash push -- <explicit-non-wildcard-paths>`
  (rejects legacy tree-wide `git stash save -- <path>` and broad pathspecs like `.`, `./`, `:/`, `*`,
  `..`, or the checkout root).
- Bare `git stash pop` / `apply` always blocks (shared `refs/stash` across linked worktrees);
  explicit `stash@{N}`, `refs/stash@{N}`, and 7–40 hex commit SHA refs are accepted.
"""
from __future__ import annotations

import os
import re
import shlex
import sys
from pathlib import Path

_HOOKS_DIR = str(Path(__file__).resolve().parent)
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

from lib_bash_cmd_strip import shell_scan  # noqa: E402

_STASH_READONLY_SUBCMDS = frozenset({"list", "show"})
_STASH_REF_RE = re.compile(r"^(?:(?:refs/)?stash@\{\d+\}|[0-9a-fA-F]{7,40})$")
_CONTROL_WORDS = frozenset({"if", "elif", "then", "else", "do", "while", "until", "!", "{"})
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_GIT_VALUE_OPTS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"})
_PUSH_VALUE_OPTS = frozenset({"-m", "--message", "--pathspec-from-file"})
_GLOB_CHARS = frozenset({"*", "?", "[", "]"})


def _iter_stash_segments(cmd: str) -> list[str]:
    """Split `cmd` into top-level command segments respecting quotes, escapes, comments, heredocs,
    and unquoted subshell/command-substitution parens."""
    mask, spans = shell_scan(cmd)
    out: list[str] = []
    for seg_start, seg_end in spans:
        sub_start = seg_start
        for k in range(seg_start, seg_end):
            if not mask[k] and cmd[k] in "()":
                piece = cmd[sub_start:k].strip()
                if piece:
                    out.append(piece)
                sub_start = k + 1
        tail = cmd[sub_start:seg_end].strip()
        if tail:
            out.append(tail)
    return out


def _git_stash_call_with_dir(seg: str) -> tuple[bool, list[str] | None, str]:
    """Return `(is_git_stash, subcommand_args, git_c_dir)` for a single shell segment."""
    seg = seg.strip()
    if not seg:
        return False, None, ""
    try:
        parts = shlex.split(seg)
    except ValueError:
        if re.match(r"^(?:[A-Za-z_]\w*=\S+\s+)*(?:/\S*/)?git\s+(?:-\S+\s+)*stash\b", seg):
            return True, None, ""
        return False, None, ""

    i = 0
    n = len(parts)
    while i < n:
        tok = parts[i]
        if tok in _CONTROL_WORDS or _ASSIGN_RE.match(tok):
            i += 1
            continue
        base = os.path.basename(tok)
        if base in ("command", "exec", "nohup"):
            i += 1
            continue
        if base == "env":
            i += 1
            while i < n:
                opt = parts[i]
                if opt in ("-i", "-0", "--"):
                    i += 1
                    if opt == "--":
                        break
                elif opt in ("-u", "-C", "-S"):
                    i += 2
                elif _ASSIGN_RE.match(opt):
                    i += 1
                else:
                    break
            continue
        break

    if i >= n or os.path.basename(parts[i]) != "git":
        return False, None, ""

    j = i + 1
    git_c_dir = ""
    while j < n and parts[j].startswith("-"):
        opt = parts[j]
        if opt == "-C" and j + 1 < n:
            git_c_dir = parts[j + 1]
            j += 2
        elif opt.startswith("-C") and len(opt) > 2:
            git_c_dir = opt[2:]
            j += 1
        elif opt in _GIT_VALUE_OPTS:
            j += 2
        else:
            j += 1

    if j >= n or parts[j] != "stash":
        return False, None, ""
    return True, parts[j + 1 :], git_c_dir


def git_stash_call(seg: str) -> tuple[bool, list[str] | None]:
    """Return `(is_git_stash, subcommand_args)` for a segment."""
    hit, args, _ = _git_stash_call_with_dir(seg)
    return hit, args


def _is_safe_explicit_pathspec(tok: str, *, cwd: str = "") -> bool:
    """True iff `tok` is an explicit, non-wildcard, non-tree-wide pathspec."""
    s = tok.strip()
    if not s:
        return False
    # Reject git pathspec magic (`:/`, `:(top)`, `:(glob)*`, `:!foo`, etc.)
    if s.startswith(":"):
        return False
    # Reject wildcard / glob pathspecs (`*`, `./*`, `*.py`, `?`, `[...]`)
    if any(ch in _GLOB_CHARS for ch in s):
        return False
    if s in ("$PWD", "${PWD}"):
        return False

    norm = os.path.normpath(s)
    if norm in (".", "..", "/"):
        return False
    # Reject pure parent-directory traversals like `../..`
    parts = [p for p in norm.split("/") if p]
    if not parts or all(p == ".." for p in parts):
        return False

    if cwd and "$" not in s:
        try:
            cwd_p = Path(cwd).resolve()
            cand_p = Path(os.path.expanduser(s))
            target_p = (cand_p if cand_p.is_absolute() else (cwd_p / cand_p)).resolve()
            if target_p == cwd_p or target_p in cwd_p.parents:
                return False
        except OSError:
            pass
    return True


def git_stash_classify(args: list[str] | None, *, cwd: str = "") -> str:
    """Classify a `git stash` invocation as:
      - 'safe': list/show, path-limited `push -- <explicit-non-wildcard-paths>`,
        or `pop`/`apply` with an explicit `stash@{N}` or 7–40 hex commit SHA ref.
      - 'always_block_pop_apply': bare `pop`/`apply` without explicit ref.
      - 'peer_gated': bare `git stash`, unscoped `push`, legacy `save`, `drop`/`clear`,
        broad pathspecs (`.`, `./`, `:/`, `*`), or unparseable.
    """
    if args is None or not args:
        return "peer_gated"
    sub = args[0]
    if sub in _STASH_READONLY_SUBCMDS:
        return "safe"
    if sub == "push":
        dd = -1
        k = 1
        while k < len(args):
            tok = args[k]
            if tok == "--":
                dd = k
                break
            if tok in _PUSH_VALUE_OPTS:
                k += 2
                continue
            k += 1
        if dd != -1:
            pathspecs = args[dd + 1 :]
            if pathspecs and all(_is_safe_explicit_pathspec(tok, cwd=cwd) for tok in pathspecs):
                return "safe"
        return "peer_gated"
    if sub in ("pop", "apply"):
        rest = args[1:]
        positionals: list[str] = []
        after_dd = False
        for tok in rest:
            if not after_dd and tok == "--":
                after_dd = True
                continue
            if after_dd or not tok.startswith("-"):
                positionals.append(tok)
        if any(_STASH_REF_RE.fullmatch(tok) for tok in positionals):
            return "safe"
        return "always_block_pop_apply"
    return "peer_gated"


def classify_git_stash_command(cmd: str, *, cwd: str = "") -> str:
    """Classify an entire Bash command string for git-stash-guard:
    'none' | 'safe' | 'peer_gated' | 'always_block_pop_apply'.
    """
    if not cmd or "stash" not in cmd:
        return "none"
    saw_stash = False
    verdict = "safe"
    for seg in _iter_stash_segments(cmd):
        hit, args, git_c_dir = _git_stash_call_with_dir(seg)
        if not hit:
            continue
        saw_stash = True
        eff_cwd = cwd
        if git_c_dir and "$" not in git_c_dir:
            try:
                p = Path(os.path.expanduser(git_c_dir))
                eff_cwd = str((p if p.is_absolute() or not cwd else Path(cwd) / p).resolve())
            except OSError:
                eff_cwd = git_c_dir
        cls = git_stash_classify(args, cwd=eff_cwd)
        if cls == "always_block_pop_apply":
            return "always_block_pop_apply"
        if cls == "peer_gated":
            verdict = "peer_gated"
    return verdict if saw_stash else "none"
