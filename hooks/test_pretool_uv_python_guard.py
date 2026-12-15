"""Regression tests for pretool-uv-python-guard.py (B6, B7, B8, B9) with bash -n checks."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent
HOOK = HOOKS_DIR / "pretool-uv-python-guard.py"


def _run_hook(cmd: str, cwd: Path | str = "/tmp") -> tuple[int, dict, str]:
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd)})
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        timeout=15,
    )
    out = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc.returncode, out, proc.stderr


def _rewritten_cmd(out: dict) -> str | None:
    return ((out.get("hookSpecificOutput") or {}).get("updatedInput") or {}).get("command")


def _assert_bash_syntax_ok(cmd: str) -> None:
    proc = subprocess.run(["bash", "-n"], input=cmd, capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, f"bash -n failed for {cmd!r}: {proc.stderr}"


@pytest.mark.parametrize(
    "cmd",
    [
        r"printf '%s\n' label\;python3",
        r"echo a\|python3",
        r"echo a\&\&python3",
        "ssh host \\\n  python3 /srv/x.py",
        "ssh host\\\n  python3 /srv/x.py",
        "docker exec c \\\n  python3 /app/x.py",
        "uv run --with numpy \\\n  python3 x.py",
    ],
)
def test_b6_escaped_separators_and_line_continuations_not_mangled(cmd: str, tmp_path: Path):
    """B6: Escaped shell separators and line continuations must never splice `uv run`."""
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 0, (cmd, stderr)
    assert _rewritten_cmd(out) is None, (cmd, out)


def test_b6_line_continuation_after_env_assign_rewrites_cleanly(tmp_path: Path):
    """B6 positive control: env assignment followed by backslash-newline still rewrites python3 cleanly."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "t"\nversion = "0"\n')
    cmd = "FOO=1 \\\n  python3 x.py"
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 0, stderr
    rw = _rewritten_cmd(out)
    assert rw == "FOO=1 \\\n  uv run python3 x.py"
    _assert_bash_syntax_ok(rw)


def test_b7_pythonpath_subproject_with_spaces_is_shell_quoted(tmp_path: Path):
    """B7: PYTHONPATH pointing to a subproject with spaces must be shlex-quoted."""
    sub = tmp_path / "team tools"
    sub.mkdir()
    (sub / "pyproject.toml").write_text('[project]\nname = "tt"\nversion = "0"\n')
    (sub / ".venv").mkdir()

    # Fake uv binary that prints its argv so we prove --project receives "team tools" intact.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text('#!/bin/sh\nfor a in "$@"; do printf "<%s>" "$a"; done; echo\n')
    fake_uv.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")

    cases = [
        'PYTHONPATH="team tools" python3 train.py',
        'PYTHONPATH="team tools" uv run python3 train.py',
        "bash -c 'PYTHONPATH=\"team tools\" python3 train.py'",
        'bash -c "PYTHONPATH=\'team tools\' python3 train.py"',
    ]
    for cmd in cases:
        rc, out, stderr = _run_hook(cmd, tmp_path)
        assert rc == 0, (cmd, stderr)
        rw = _rewritten_cmd(out)
        assert rw is not None, (cmd, out)
        _assert_bash_syntax_ok(rw)
        run = subprocess.run(["bash", "-c", rw], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15)
        assert run.returncode == 0, (cmd, rw, run.stderr)
        assert "<run><--project><team tools><python3><train.py>" in run.stdout, (cmd, rw, run.stdout)


@pytest.mark.parametrize(
    "cmd",
    [
        "# don't clobber\ngit commit -m 'Fix runner\npython3 -m foo now works'",
        "echo hi # don't break\ngit commit -m 'note\npython3 x.py'",
        "cat <<'EOF'\npython3 inside.py\nEOF",
        "cat <<EOF\npython3 inside.py\nEOF",
        "git commit -m \"$(cat <<'EOF'\nShe said \"don't\"\npython3 -m foo\nEOF\n)\"",
    ],
)
def test_b8_comments_and_heredocs_do_not_corrupt_quotes(cmd: str, tmp_path: Path):
    """B8: Apostrophes in comments/heredocs must never flip quote parity or rewrite prose."""
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 0, (cmd, stderr)
    assert _rewritten_cmd(out) is None, (cmd, out)


def test_b8_command_after_heredoc_with_apostrophe_still_rewritten(tmp_path: Path):
    """B8 positive control: heredoc containing apostrophe must not hide a real python3 after it."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "t"\nversion = "0"\n')
    cmd = "cat <<'EOF'\ndon't clobber\nEOF\npython3 real.py"
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 0, stderr
    rw = _rewritten_cmd(out)
    assert rw == "cat <<'EOF'\ndon't clobber\nEOF\nuv run python3 real.py"
    _assert_bash_syntax_ok(rw)


@pytest.mark.parametrize(
    "cmd",
    [
        "uvx pyright --pythonpath python3",
        "uvx ruff check python",
        "uvx --python python3 ruff check .",
        "uvx --from ruff ruff check python3",
        "uvx --with duckdb python3 -c 'import duckdb'",
        "uvx -w duckdb python3 -c 'import duckdb'",
        "uvx --with=duckdb python3 foo.py",
    ],
)
def test_b9_uvx_non_python_tools_and_with_deps_allowed(cmd: str, tmp_path: Path):
    """B9: Only uvx's executable token is checked against python/python3."""
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 0, (cmd, stderr)
    assert _rewritten_cmd(out) is None, (cmd, out)


@pytest.mark.parametrize(
    "cmd",
    [
        "uvx python3 foo.py",
        "uvx python -c 'import duckdb'",
        "uvx --isolated python3 -c 'import duckdb'",
        "uvx -p 3.12 python3 foo.py",
        "uvx --python 3.12 python3 foo.py",
        "uvx -- python3 foo.py",
        "uvx python3 - <<'PY'\nimport duckdb\nPY",
    ],
)
def test_b9_uvx_bare_python_executable_still_blocks(cmd: str, tmp_path: Path):
    """B9 positive control: bare `uvx python`/`uvx python3` without `--with` still blocks."""
    rc, out, stderr = _run_hook(cmd, tmp_path)
    assert rc == 2, (cmd, rc, out, stderr)
    assert "uvx python" in stderr
