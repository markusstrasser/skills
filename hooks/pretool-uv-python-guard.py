#!/usr/bin/env python3
# Gov-ID: hook:uv-python-guard
# goal: stop "ModuleNotFoundError" launch failures from bare/uvx python invocations
#       that skip the project venv (system python / isolated uvx env lack deps).
# verifier: --selftest
# blast_radius: shared
"""pretool-uv-python-guard.py — steer python invocations to `uv run`.

2026-06-21: auto-REWRITE bare python invocations via PreToolUse updatedInput
(gate-ergonomics transform). 2026-07-06: rewrite EVERYWHERE — `uv run` resolves
the project at execution cwd, which is strictly more correct. Only
uvx-python-without-deps still blocks (genuinely hazardous, no safe rewrite).

2026-12-14: fix multiline (`\\n`, e.g. after `resource-guard.py`'s `export OMP_NUM_THREADS=...\\n`
rewrite in `agy`), env-var prefix (`PYTHONPATH=bots python3 ...`), transparent wrappers
(`env`, `timeout`, `nohup`, `caffeinate`, `time`, `nice`, `bgrun ... --`, `watchdog-run.sh ... --`),
per-segment scanning (an earlier `uv run` no longer suppresses bare `python3` in a later
segment), `bash -c` / `sh -c` / `zsh -lc` inner script inspection (including `bgrun -- bash -c`),
and subproject PYTHONPATH resolution when cwd lacks a root `pyproject.toml`.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

_HOOKS_DIR = str(Path(__file__).resolve().parent)
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

from lib_bash_cmd_strip import shell_scan  # noqa: E402

_ASSIGN_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|\"(?:\\.|[^\"\\])*\"|(?:\\.|[^\s;&|()<>\\])*)$"
)
_CONTROL_WORDS = frozenset({"if", "elif", "then", "else", "do", "!", "{"})
_SIMPLE_WRAPPERS = frozenset({"command", "exec", "nohup"})
_SHELL_NAMES = frozenset({"sh", "bash", "zsh"})
_BARE_PY_NAMES = frozenset({"python", "python3"})
_UV_NO_SUBPROJECT_FLAGS = frozenset({"--project", "--directory", "--no-project", "--isolated", "--script", "--with"})
_VAR_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")

# Empirically verified against `uvx --help` (`uv tool run`):
_UVX_WITH_OPTS = frozenset({"-w", "--with", "--with-editable", "--with-requirements"})
_UVX_VALUE_OPTS = frozenset({
    "--from",
    "-w", "--with", "--with-editable", "--with-requirements",
    "-c", "--constraints", "-b", "--build-constraints", "--overrides",
    "--env-file", "--python-platform", "--torch-backend",
    "--index", "--default-index", "-i", "--index-url", "--extra-index-url",
    "-f", "--find-links", "--index-strategy", "--keyring-provider",
    "-P", "--upgrade-package", "--upgrade-group", "--resolution",
    "--prerelease", "--prerelease-package", "--fork-strategy",
    "--exclude-newer", "--exclude-newer-package", "--no-sources-package",
    "--reinstall-package", "--link-mode",
    "-C", "--config-setting", "--config-settings-package",
    "--no-build-isolation-package", "--no-build-package", "--no-binary-package",
    "--cache-dir", "--refresh-package",
    "-p", "--python",
    "--color", "--allow-insecure-host", "--directory", "--project", "--config-file",
})
_UVX_SHORT_VALUE_OPTS = frozenset({"-w", "-c", "-b", "-i", "-f", "-P", "-C", "-p"})


def _masked(cmd: str) -> list[bool]:
    """True at every offset inside quotes, escapes, comments, or heredoc bodies."""
    return shell_scan(cmd)[0]


def _split_segments(cmd: str) -> list[tuple[int, int]]:
    """Return `(start, end)` spans of top-level simple command segments."""
    return shell_scan(cmd)[1]


def _tokenize_segment(cmd: str, start: int, end: int) -> list[tuple[int, int, str]]:
    """Tokenize `[start, end)` into `(tok_start, tok_end, raw_token)` respecting shell quotes and line continuations."""
    tokens: list[tuple[int, int, str]] = []
    i = start
    while i < end:
        while i < end:
            if cmd[i] in " \t\r":
                i += 1
            elif cmd[i] == "\\" and i + 1 < end and cmd[i + 1] == "\n":
                i += 2
            else:
                break
        if i >= end:
            break
        if cmd[i] == "#":
            break
        tok_start = i
        quote = ""
        while i < end:
            ch = cmd[i]
            if quote == "'":
                if ch == "'":
                    quote = ""
                i += 1
            elif quote == '"':
                if ch == "\\" and i + 1 < end:
                    i += 2
                    continue
                if ch == '"':
                    quote = ""
                i += 1
            else:
                if ch in " \t\r":
                    break
                if ch == "\\" and i + 1 < end:
                    if cmd[i + 1] == "\n":
                        if i + 2 >= end or cmd[i + 2] in " \t\r":
                            break
                        i += 2
                        continue
                    i += 2
                    continue
                if ch in "'\"":
                    quote = ch
                i += 1
        tokens.append((tok_start, i, cmd[tok_start:i]))
    return tokens


def _unquote(tok: str) -> str:
    if len(tok) >= 2 and tok[0] == "'" and tok[-1] == "'":
        return tok[1:-1]
    if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
        inner = tok[1:-1]
        return re.sub(r'\\(["\\$`\n])', r"\1", inner)
    if "\\" in tok:
        tok = tok.replace("\\\n", "")
        return re.sub(r"\\(.)", r"\1", tok)
    return tok


def _unquote_with_map(raw: str, raw_start: int) -> tuple[str, list[int]] | None:
    """Unquote a single- or double-quoted token, returning `(text, orig_offset_per_char)`."""
    if len(raw) < 2 or raw[0] not in "'\"" or raw[-1] != raw[0]:
        return None
    q = raw[0]
    chars: list[str] = []
    offsets: list[int] = []
    i = 1
    limit = len(raw) - 1
    if q == "'":
        while i < limit:
            chars.append(raw[i])
            offsets.append(raw_start + i)
            i += 1
    else:
        while i < limit:
            if raw[i] == "\\" and i + 1 < limit and raw[i + 1] in '"\\$`':
                chars.append(raw[i + 1])
                offsets.append(raw_start + i + 1)
                i += 2
            else:
                chars.append(raw[i])
                offsets.append(raw_start + i)
                i += 1
    return "".join(chars), offsets


def _is_invocation(cmd: str, end: int) -> bool:
    rest = cmd[end:].lstrip()
    if rest == "":
        return True
    if rest[0] in "-<>":
        return True
    first = rest.split()[0] if rest.split() else ""
    if "/" in first or first.endswith(".py"):
        return True
    return False


def _is_invocation_tokens(tokens: list[tuple[int, int, str]], idx: int) -> bool:
    if idx + 1 >= len(tokens):
        return True
    nxt = _unquote(tokens[idx + 1][2])
    if not nxt:
        return True
    if nxt[0] in "-<>":
        return True
    if "/" in nxt or nxt.endswith(".py"):
        return True
    return False


def _skip_wrappers(tokens: list[tuple[int, int, str]]) -> tuple[int, dict[str, str]]:
    """Advance past control keywords, env assignments, and transparent wrappers.

    Returns `(head_idx, segment_env_assigns)`.
    """
    i = 0
    n = len(tokens)
    env_assigns: dict[str, str] = {}
    while i < n:
        raw = tokens[i][2]
        tok = _unquote(raw)
        if tok in _CONTROL_WORDS:
            i += 1
            continue
        if _ASSIGN_RE.match(raw):
            m = _VAR_ASSIGN_RE.match(raw)
            if m:
                env_assigns[m.group(1)] = _unquote(m.group(2))
            i += 1
            continue
        base = os.path.basename(tok)
        if base in _SIMPLE_WRAPPERS:
            i += 1
            continue
        if base == "time":
            i += 1
            if i < n and tokens[i][2] == "-p":
                i += 1
            continue
        if base == "nice":
            i += 1
            if i < n and tokens[i][2] == "-n":
                i += 2
            elif i < n and re.fullmatch(r"-[+-]?\d+", tokens[i][2]):
                i += 1
            continue
        if base == "caffeinate":
            i += 1
            while i < n:
                t = tokens[i][2]
                if t == "-t":
                    i += 2
                elif re.fullmatch(r"-[dimsuw]+", t):
                    i += 1
                else:
                    break
            continue
        if base in ("timeout", "gtimeout"):
            i += 1
            while i < n and tokens[i][2].startswith("-"):
                t = tokens[i][2]
                if t == "--":
                    i += 1
                    break
                if t in ("-k", "-s", "--kill-after", "--signal"):
                    i += 2
                else:
                    i += 1
            if i < n:
                i += 1  # duration
            continue
        if base == "stdbuf":
            i += 1
            while i < n and tokens[i][2].startswith("-"):
                t = tokens[i][2]
                if t in ("-i", "-o", "-e"):
                    i += 2
                else:
                    i += 1
            continue
        if base == "env":
            i += 1
            while i < n:
                t = tokens[i][2]
                if t in ("-i", "-0", "--"):
                    i += 1
                    if t == "--":
                        break
                elif t in ("-u", "-C", "-S"):
                    i += 2
                elif _ASSIGN_RE.match(t):
                    m = _VAR_ASSIGN_RE.match(t)
                    if m:
                        env_assigns[m.group(1)] = _unquote(m.group(2))
                    i += 1
                else:
                    break
            continue
        if base in ("bgrun", "watchdog-run.sh"):
            # Skip up to and including `--` when present
            dd = next((k for k in range(i + 1, n) if tokens[k][2] == "--"), -1)
            if dd != -1 and dd + 1 < n:
                i = dd + 1
                continue
        break
    return i, env_assigns


def _find_shell_c_arg(tokens: list[tuple[int, int, str]], head_idx: int) -> tuple[int, int, str] | None:
    """If `tokens[head_idx]` is `sh`/`bash`/`zsh` with `-c`/`-lc`, return the script token."""
    if head_idx >= len(tokens):
        return None
    base = os.path.basename(_unquote(tokens[head_idx][2]))
    if base not in _SHELL_NAMES:
        return None
    i = head_idx + 1
    saw_c = False
    while i < len(tokens):
        tok = tokens[i][2]
        if tok == "--":
            i += 1
            break
        if tok.startswith("-") and len(tok) > 1 and not tok.startswith("--"):
            flags = tok[1:]
            if "o" in flags or "O" in flags:
                i += 2
                continue
            if "c" in flags:
                saw_c = True
            i += 1
            continue
        break
    if saw_c and i < len(tokens):
        return tokens[i]
    return None


def _parse_uvx_command(
    tokens: list[tuple[int, int, str]],
    head_idx: int,
) -> tuple[bool, int | None]:
    """Parse `uvx [OPTIONS] [COMMAND ...]` -> `(has_with, command_token_index)`."""
    has_with = False
    k = head_idx + 1
    n = len(tokens)
    while k < n:
        tok = _unquote(tokens[k][2])
        if tok == "--":
            k += 1
            return has_with, (k if k < n else None)
        if tok.startswith("--"):
            if "=" in tok:
                opt = tok.split("=", 1)[0]
                if opt in _UVX_WITH_OPTS:
                    has_with = True
                k += 1
            else:
                if tok in _UVX_WITH_OPTS:
                    has_with = True
                k += 2 if tok in _UVX_VALUE_OPTS else 1
            continue
        if tok.startswith("-") and len(tok) > 1:
            if tok in _UVX_VALUE_OPTS:
                if tok in _UVX_WITH_OPTS:
                    has_with = True
                k += 2
            elif tok[:2] in _UVX_SHORT_VALUE_OPTS:
                if tok.startswith("-w"):
                    has_with = True
                k += 1
            else:
                k += 1
            continue
        return has_with, k
    return has_with, None


def _has_ancestor_pyproject(start: Path | None) -> bool:
    """True when `start` or an ancestor directory (up to $HOME) holds a `pyproject.toml`."""
    if start is None:
        return True  # unknown cwd: preserve conservative rewrite behavior
    try:
        cur = start.resolve()
        home = Path.home().resolve()
    except OSError:
        return True
    for directory in (cur, *cur.parents):
        if (directory / "pyproject.toml").is_file():
            return True
        if directory == home:
            break
    return False


def _script_target_subproject(
    tokens: list[tuple[int, int, str]],
    head_idx: int,
    cwd: Path | None,
) -> Path | None:
    """If bare python runs a `.py` path inside a subdir with `pyproject.toml`, return its parent."""
    if cwd is None:
        return None
    for _, _, raw in tokens[head_idx + 1 :]:
        tok = _unquote(raw)
        if not tok or tok == "--":
            continue
        if tok.startswith("-"):
            if tok in ("-c", "-m"):
                return None
            continue
        if tok.endswith(".py") and "$" not in tok:
            p = Path(os.path.expanduser(tok))
            resolved = p if p.is_absolute() else (cwd / p)
            try:
                parent = resolved.resolve().parent
            except OSError:
                return None
            if _has_ancestor_pyproject(parent):
                return parent
        return None
    return None


def _subproject_for_pythonpath(
    pythonpath: str,
    cwd: Path | None,
) -> str | None:
    """When `cwd` lacks `pyproject.toml`, check if a `PYTHONPATH` entry names a uv subproject."""
    if not pythonpath or cwd is None:
        return None
    if _has_ancestor_pyproject(cwd):
        return None
    for entry in pythonpath.split(":"):
        entry = entry.strip()
        if not entry or "$" in entry:
            continue
        p = Path(os.path.expanduser(entry))
        resolved = p if p.is_absolute() else (cwd / p)
        try:
            resolved = resolved.resolve()
        except OSError:
            continue
        if (resolved / "pyproject.toml").is_file() and (resolved / ".venv").is_dir():
            return entry
    return None


def _scan_command(
    cmd: str,
    *,
    cwd: Path | None = None,
    depth: int = 0,
) -> tuple[str | None, list[tuple[int, int, str]]]:
    """Scan `cmd` for uvx blocks or bare-python / subproject rewrite replacements.

    Returns `(block_msg_or_None, [(start, end, replacement), ...])`.
    """
    replacements: list[tuple[int, int, str]] = []
    cur_cwd = cwd
    exported_pythonpath = ""

    for seg_start, seg_end in _split_segments(cmd):
        tokens = _tokenize_segment(cmd, seg_start, seg_end)
        if not tokens:
            continue

        # Track top-level `cd <dir>` and `export PYTHONPATH=...` across segments.
        first_tok = _unquote(tokens[0][2])
        if first_tok == "cd" and len(tokens) >= 2 and cur_cwd is not None:
            target = _unquote(tokens[1][2])
            if target and target != "-" and "$" not in target and not target.startswith("-"):
                p = Path(os.path.expanduser(target))
                try:
                    cur_cwd = (p if p.is_absolute() else cur_cwd / p).resolve()
                except OSError:
                    pass
            continue
        if first_tok == "export":
            for _, _, raw in tokens[1:]:
                m = _VAR_ASSIGN_RE.match(raw)
                if m and m.group(1) == "PYTHONPATH":
                    exported_pythonpath = _unquote(m.group(2))
            continue

        head_idx, seg_env = _skip_wrappers(tokens)
        if head_idx >= len(tokens):
            continue

        head_start, head_end, head_raw = tokens[head_idx]
        head = _unquote(head_raw)
        head_base = os.path.basename(head)

        # Case 1: `uv run ...` — already routed through uv; check PYTHONPATH subproject hint.
        if head_base == "uv" and head_idx + 1 < len(tokens) and _unquote(tokens[head_idx + 1][2]) == "run":
            run_end = tokens[head_idx + 1][1]
            uv_flags = {_unquote(t[2]).split("=", 1)[0] for t in tokens[head_idx + 2 :]}
            if not (uv_flags & _UV_NO_SUBPROJECT_FLAGS):
                pp = seg_env.get("PYTHONPATH") or exported_pythonpath
                subproj = _subproject_for_pythonpath(pp, cur_cwd)
                if subproj:
                    replacements.append(
                        (head_start, run_end, f"{cmd[head_start:run_end]} --project {shlex.quote(subproj)}")
                    )
            continue

        # Case 2: `uvx python` without `--with` -> always block (check executable token ONLY).
        if head_base == "uvx":
            has_with, cmd_idx = _parse_uvx_command(tokens, head_idx)
            if not has_with and cmd_idx is not None:
                cmd_tok = _unquote(tokens[cmd_idx][2]).split("@", 1)[0]
                if cmd_tok in _BARE_PY_NAMES and _is_invocation_tokens(tokens, cmd_idx):
                    return (
                        "BLOCK: `uvx python` runs an isolated interpreter with NO project deps "
                        "(the `No module named …` failure mode). Use `uv run python3` from the "
                        "project root, or `uvx --with <pkg> python3` for a real ephemeral env.",
                        [],
                    )
            continue

        # Case 3: bare `python` / `python3` in command position.
        if head in _BARE_PY_NAMES and _is_invocation_tokens(tokens, head_idx):
            pp = seg_env.get("PYTHONPATH") or exported_pythonpath
            subproj = _subproject_for_pythonpath(pp, cur_cwd)
            seg_text = cmd[seg_start:seg_end]
            needs_emb_chain = "emb" in seg_text or "blindspot_miner" in seg_text
            if not subproj and not needs_emb_chain and cur_cwd is not None and not _has_ancestor_pyproject(cur_cwd):
                script_parent = _script_target_subproject(tokens, head_idx, cur_cwd)
                if script_parent is None:
                    continue
                prefix = f"uv run --project {shlex.quote(str(script_parent))} "
            else:
                prefix = f"uv run --project {shlex.quote(subproj)} " if subproj else "uv run "
            replacements.append((head_start, head_end, f"{prefix}{head_raw}"))
            continue

        # Case 4: `bash -c "..."` / `sh -c '...'` / `bgrun job -- bash -c "..."` (1 level deep).
        if depth == 0:
            c_tok = _find_shell_c_arg(tokens, head_idx)
            if c_tok is not None:
                unquoted = _unquote_with_map(c_tok[2], c_tok[0])
                if unquoted is not None:
                    inner_text, orig_map = unquoted
                    inner_block, inner_repls = _scan_command(inner_text, cwd=cur_cwd, depth=1)
                    if inner_block:
                        return inner_block, []
                    outer_q = c_tok[2][0] if c_tok[2] else ""
                    for rs, re_end, repl in inner_repls:
                        if 0 <= rs < len(orig_map) and 0 < re_end <= len(orig_map):
                            orig_s = orig_map[rs]
                            orig_e = orig_map[re_end - 1] + 1
                            # Verify contiguous unmodified slice before splicing.
                            if cmd[orig_s:orig_e] == inner_text[rs:re_end]:
                                if outer_q == "'":
                                    encoded = repl.replace("'", "'\\''")
                                elif outer_q == '"':
                                    encoded = re.sub(r'([\\"$`])', r"\\\1", repl)
                                else:
                                    encoded = repl
                                replacements.append((orig_s, orig_e, encoded))

    return None, replacements


def _rewrite_bare_python(cmd: str, *, cwd: str = "") -> str | None:
    """Rewrite bare python invocations to `uv run python`. None if unchanged."""
    cwd_path = Path(cwd).resolve() if cwd and os.path.isdir(cwd) else None
    block_msg, repls = _scan_command(cmd, cwd=cwd_path)
    if block_msg or not repls:
        return None
    out = cmd
    for s, e, repl in sorted(repls, key=lambda item: item[0], reverse=True):
        out = out[:s] + repl + out[e:]
    return out if out != cmd else None


def verdict(cmd: str, *, can_rewrite: bool = False, cwd: str = "") -> tuple[str, str]:
    """Return ('block'|'rewrite'|'pass', message_or_new_cmd)."""
    if not cmd or not cmd.strip():
        return "pass", ""
    cwd_path = Path(cwd).resolve() if cwd and os.path.isdir(cwd) else None
    block_msg, repls = _scan_command(cmd, cwd=cwd_path)
    if block_msg:
        return "block", block_msg
    if not repls:
        return "pass", ""
    if can_rewrite:
        out = cmd
        for s, e, repl in sorted(repls, key=lambda item: item[0], reverse=True):
            out = out[:s] + repl + out[e:]
        if out != cmd:
            return "rewrite", out
        return "pass", ""
    # Block mode (can_rewrite=False): only block bare python (not already-uv subproject hints)
    has_bare = any(cmd[s:e] in _BARE_PY_NAMES for s, e, _ in repls)
    if not has_bare:
        return "pass", ""
    first_s = min(s for s, _, _ in repls)
    if first_s == 0 or not cmd[:first_s].strip():
        return (
            "block",
            "BLOCK: use `uv run python3`, not bare `python`/`python3` — system python "
            "lacks project deps (duckdb, etc.). Stdlib throwaway: `uv run --no-project python3`.",
        )
    return (
        "block",
        "BLOCK: bare `python3` in compound/wrapped command uses system python, which "
        "lacks project deps (numpy, duckdb, etc.) — use `uv run python3 …`.",
    )


def _selftest() -> int:
    cases = [
        ("python3 foo.py", "block"),
        ("uvx python3 - <<'PY'\nimport duckdb\nPY", "block"),
        ("cd /Users/alien/Projects/intel && python3 setup_duckdb.py", "block"),
        ("export OMP_NUM_THREADS=1\npython3 -c 'import numpy'", "block"),
        ("PYTHONPATH=bots python3 foo.py", "block"),
        ("bgrun job1 -- bash -c 'cd /tmp && python3 foo.py'", "block"),
        ("uv run ruff check a.py && python3 b.py", "block"),
        ("uv run python3 foo.py", "pass"),
        ("which python3", "pass"),
        ("git commit -m 'fix `uvx python3` bypass'", "pass"),
        ("cat <<'EOF'\npython3 inside heredoc\nEOF", "pass"),
        # B6: escaped separators and line continuations must never split or splice
        (r"printf '%s\n' label\;python3", "pass"),
        ("ssh host \\\n  python3 /srv/x.py", "pass"),
        ("uv run --with numpy \\\n  python3 x.py", "pass"),
        # B8: comment/heredoc apostrophes must not corrupt quote parity
        ("# don't clobber\ngit commit -m 'Fix runner\npython3 -m foo now works'", "pass"),
        ("cat <<'EOF'\ndon't\nEOF\npython3 real.py", "block"),
        # B9: uvx options & arguments taking python/python3 must pass; uvx python3 still blocks
        ("uvx pyright --pythonpath python3", "pass"),
        ("uvx ruff check python", "pass"),
        ("uvx --python python3 ruff check .", "pass"),
        ("uvx -w duckdb python3 -c 'import duckdb'", "pass"),
        ("uvx -p 3.12 python3 foo.py", "block"),
        ("uvx --isolated python3 -c 'import duckdb'", "block"),
    ]
    bad = 0
    for cmd, want in cases:
        got = verdict(cmd, can_rewrite=False)[0]
        ok = got == want
        bad += not ok
        print(f"  {'ok ' if ok else 'FAIL'} want={want:<7} got={got:<7} {cmd!r}")
    rw_cases = [
        ("python3 foo.py", "uv run python3 foo.py"),
        ("cd x && python3 -c 'import duckdb'", "cd x && uv run python3 -c 'import duckdb'"),
        ("uv run python3 foo.py", None),
        ("which python3", None),
        ("tail -1 x.jsonl 2>/dev/null || python3 a.py | python3 -m json.tool",
         "tail -1 x.jsonl 2>/dev/null || uv run python3 a.py | uv run python3 -m json.tool"),
        ("python3 d.py --drain 2>&1 | tail -6; tail -1 x.jsonl | python3 -m json.tool",
         "uv run python3 d.py --drain 2>&1 | tail -6; tail -1 x.jsonl | uv run python3 -m json.tool"),
        ("git commit -m 'run && python3 later'", None),
        # agy resource-guard prepend newline + env prefix + wrappers + bash -c:
        ("export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1\npython3 -c 'import numpy'",
         "export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1\nuv run python3 -c 'import numpy'"),
        ("PYTHONPATH=bots python3 -c 'import numpy'",
         "PYTHONPATH=bots uv run python3 -c 'import numpy'"),
        ("uv run ruff check a.py && python3 b.py",
         "uv run ruff check a.py && uv run python3 b.py"),
        ("bgrun j1 -- bash -c \"cd /tmp && python3 foo.py\"",
         "bgrun j1 -- bash -c \"cd /tmp && uv run python3 foo.py\""),
        ("timeout 60 python3 script.py",
         "timeout 60 uv run python3 script.py"),
        # B6: escaped separators and line continuations pass untouched
        (r"printf '%s\n' label\;python3", None),
        (r"echo a\|python3", None),
        ("ssh host \\\n  python3 /srv/x.py", None),
        ("uv run --with numpy \\\n  python3 x.py", None),
        # B8: comment/heredoc apostrophes
        ("# don't clobber\ngit commit -m 'Fix runner\npython3 -m foo now works'", None),
        ("cat <<'EOF'\ndon't\nEOF\npython3 real.py",
         "cat <<'EOF'\ndon't\nEOF\nuv run python3 real.py"),
        # B9: uvx legitimate tools pass untouched
        ("uvx pyright --pythonpath python3", None),
        ("uvx ruff check python", None),
    ]
    for cmd, want in rw_cases:
        got = verdict(cmd, can_rewrite=True)
        if want is None:
            ok = got[0] == "pass"
        else:
            ok = got[0] == "rewrite" and got[1] == want
        bad += not ok
        print(f"  {'ok ' if ok else 'FAIL'} rewrite want={want!r} got={got} cmd={cmd!r}")
    print(f"{'FAIL' if bad else 'PASS'}: {bad} failures")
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
    cwd = str(ti.get("workdir") or payload.get("cwd") or "")
    action, msg = verdict(cmd, can_rewrite=True, cwd=cwd)
    if action == "block":
        print(msg, file=sys.stderr)
        return 2
    if action == "rewrite" and msg:
        if not defer_auto_mode and payload.get("permission_mode") == "auto":
            print(
                "BLOCK [uv-python-guard]: bare `python`/`python3` skips `uv run` "
                "(Claude Code auto mode rejects PreToolUse updatedInput rewrites and voids "
                "parallel siblings). Rerun with this exact command:\n"
                f"{msg}",
                file=sys.stderr,
            )
            return 2
        updated = dict(ti)
        updated["command"] = msg
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "updatedInput": updated,
            }
        }))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
