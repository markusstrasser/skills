#!/usr/bin/env python3
"""Test pretool-uv-worktree-venv-guard.py on a throwaway main checkout and linked worktree.

Run: python3 <thisfile> (or pytest). Exit 0 = all cases pass.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "pretool-uv-worktree-venv-guard.py"
DISPATCH = HERE / "pretool-bash-dispatch.py"
VIRTUAL = '[project]\nname = "demo"\nversion = "0"\nrequires-python = ">=3.11"\n'
PACKAGED = VIRTUAL + '\n[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _repo(root: Path, pyproject: str = VIRTUAL) -> tuple[Path, Path]:
    main = root / "main"
    main.mkdir()
    (main / "pyproject.toml").write_text(pyproject)
    (main / "uv.lock").write_text("version = 1\n")
    _git("init", "-q", cwd=main)
    _git("add", "pyproject.toml", "uv.lock", cwd=main)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init", cwd=main)
    worktree = root / "wt"
    _git("worktree", "add", "-q", "--detach", str(worktree), cwd=main)
    (main / ".venv").mkdir()
    return main.resolve(), worktree.resolve()


_CACHE = tempfile.mkdtemp(prefix="uv-guard-cache-")  # never the real ~/.cache


def _run(
    command: str, cwd: Path | str, hook: Path = HOOK, session_id: str | None = None,
    cache: str = _CACHE,
) -> dict:
    envelope = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    if session_id is not None:
        envelope["session_id"] = session_id
    env = dict(os.environ, HOOK_TRIGGER_LOG=os.devnull, XDG_CACHE_HOME=cache)
    proc = subprocess.run(
        [sys.executable, str(hook)], input=json.dumps(envelope),
        capture_output=True, text=True, timeout=30, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


def _command(out: dict) -> str | None:
    return ((out.get("hookSpecificOutput") or {}).get("updatedInput") or {}).get("command")


def _prefix(main: Path) -> str:
    return f"env UV_PROJECT_ENVIRONMENT={main / '.venv'} UV_NO_SYNC=1 "


def test_rewrites_uv_run_bound_for_a_linked_worktree() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        prefix = _prefix(main)
        out = _run("uv run python3 x.py", wt)
        assert _command(out) == prefix + "uv run python3 x.py"
        assert "uv-worktree-venv-guard" in out["hookSpecificOutput"]["additionalContext"]
        assert _command(_run(f"cd {wt} && uv run python3 x.py", main)) == (
            f"cd {wt} && {prefix}uv run python3 x.py"
        )
        assert _command(_run(f"W={wt}; cd $W && uv run pytest", main)) == (
            f"W={wt}; cd $W && {prefix}uv run pytest"
        )
        assert _command(_run(f'cd "{wt}/sub" 2>/dev/null; uv run x', main)) == (
            f'cd "{wt}/sub" 2>/dev/null; {prefix}uv run x'
        )
        assert _command(_run(f"uv run --directory {wt} python3", main)) == (
            f"{prefix}uv run --directory {wt} python3"
        )
        # Only the worktree-bound call of two is prefixed.
        assert _command(_run(f"cd {wt} && uv run a; cd {main} && uv run b", main)) == (
            f"cd {wt} && {prefix}uv run a; cd {main} && uv run b"
        )


def test_passes_where_a_separate_environment_is_right_or_unknown() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        assert _run("uv run python3 x.py", main) == {}  # the main checkout itself
        assert _run("UV_PROJECT_ENVIRONMENT=/x uv run python3", wt) == {}  # caller chose
        assert _run("uv run --no-project python3 -c 1", wt) == {}  # no project env
        assert _run("echo 'uv run x'", wt) == {}  # quoted text
        assert _run("cat <<'EOF'\nuv run x\nEOF", wt) == {}  # heredoc body
        assert _run("cd $UNSET_DIR && uv run x", main) == {}  # unresolvable cd
        assert _run("ls", wt) == {}
        (wt / "uv.lock").write_text("version = 2\n")  # dependency files differ
        assert _run("uv run python3 x.py", wt) == {}
        (wt / "uv.lock").write_text("version = 1\n")
        (wt / ".venv").mkdir()  # the worktree already has its own environment
        assert _run("uv run python3 x.py", wt) == {}
    with tempfile.TemporaryDirectory() as tmp:
        _, wt = _repo(Path(tmp), PACKAGED)  # uv installs the package: main's venv points at main
        assert _run("uv run python3 x.py", wt) == {}
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        (main / ".venv").rmdir()  # nothing to share
        assert _run("uv run python3 x.py", wt) == {}


def test_a_caller_choice_covers_only_the_commands_the_shell_applies_it_to() -> None:
    """A later `UV_PROJECT_ENVIRONMENT=x uv run` once left an earlier bare `uv run` unguarded
    (genomics 2026-10-31: a candidate worktree grew a .venv twice in one session)."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        later = "uv run python3 a.py\nUV_PROJECT_ENVIRONMENT=/x UV_NO_SYNC=1 uv run ruff check a.py"
        assert _command(_run(later, wt)) == _prefix(main) + later
        assert _run("export UV_PROJECT_ENVIRONMENT=/x; uv run python3 a.py", wt) == {}
        assert _run("UV_PROJECT_ENVIRONMENT=/x\nuv run python3 a.py", wt) == {}
        before = "uv run python3 a.py; export UV_PROJECT_ENVIRONMENT=/x; uv run b"
        assert _command(_run(before, wt)) == _prefix(main) + before
        quoted = "echo 'UV_PROJECT_ENVIRONMENT=/x' && uv run python3 a.py"
        assert _command(_run(quoted, wt)) == "echo 'UV_PROJECT_ENVIRONMENT=/x' && " + _prefix(main) + "uv run python3 a.py"
        prefixed_other = "UV_PROJECT_ENVIRONMENT=/x ruff check a.py; uv run python3 a.py"
        assert _command(_run(prefixed_other, wt)) == (
            "UV_PROJECT_ENVIRONMENT=/x ruff check a.py; " + _prefix(main) + "uv run python3 a.py"
        )


def test_rewritten_command_delivers_the_variables_through_wrappers() -> None:
    """Positive control: a fake `uv` sees the shared venv even behind `exec` and `nohup`."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "uv"
        fake.write_text('#!/bin/sh\necho "env=$UV_PROJECT_ENVIRONMENT nosync=$UV_NO_SYNC"\n')
        fake.chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
        for original in ("uv run x", "exec uv run x", "nohup uv run x 2>/dev/null"):
            command = _command(_run(original, wt))
            assert command, original
            proc = subprocess.run(
                ["bash", "-c", command], cwd=wt, env=env, capture_output=True, text=True, timeout=30
            )
            assert f"env={main / '.venv'} nosync=1" in proc.stdout, (original, proc.stdout, proc.stderr)
        (Path(wt) / "nohup.out").unlink(missing_ok=True)


def test_dispatcher_runs_the_gate_after_the_bare_python_rewrite() -> None:
    """A bare `python3` in a worktree becomes `uv run python3` first, then gets the shared venv."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        out = _run("python3 x.py", wt, hook=DISPATCH)
        assert _command(out) == _prefix(main) + "uv run python3 x.py"
        assert "uv-worktree-venv-guard" in out["hookSpecificOutput"]["additionalContext"]


def _note(out: dict) -> str | None:
    return (out.get("hookSpecificOutput") or {}).get("additionalContext")


def test_note_shows_once_per_session_but_rewrite_every_time() -> None:
    for hook in (HOOK, DISPATCH):
        with tempfile.TemporaryDirectory() as tmp:
            main, wt = _repo(Path(tmp))
            cache = str(Path(tmp) / "cache")
            cmd = "uv run python3 x.py" if hook == HOOK else "python3 x.py"
            want = _prefix(main) + "uv run python3 x.py"
            first = _run(cmd, wt, hook, session_id="s1", cache=cache)
            assert _command(first) == want and "uv-worktree-venv-guard" in (_note(first) or ""), hook
            second = _run(cmd, wt, hook, session_id="s1", cache=cache)
            assert _command(second) == want, hook
            assert not _note(second), (hook, second)
            other = _run(cmd, wt, hook, session_id="s2", cache=cache)
            assert "uv-worktree-venv-guard" in (_note(other) or ""), hook
            for _ in range(2):  # no session id: always explain
                missing = _run(cmd, wt, hook, cache=cache)
                assert _command(missing) == want and _note(missing), hook


def _run_raw(
    command: str,
    cwd: Path | str,
    hook: Path = HOOK,
    *,
    permission_mode: str | None = None,
    session_id: str | None = None,
    cache: str = _CACHE,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    envelope: dict[str, object] = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    if permission_mode is not None:
        envelope["permission_mode"] = permission_mode
    if session_id is not None:
        envelope["session_id"] = session_id
    env = dict(os.environ, HOOK_TRIGGER_LOG=os.devnull, XDG_CACHE_HOME=cache)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(hook)],
        input=json.dumps(envelope),
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
        check=False,
    )


_RERUN_MARKER = "Rerun with this exact command:\n"


def _extract_rewritten_cmd(proc: subprocess.CompletedProcess, ctx: object = "") -> str:
    assert proc.returncode == 2, (ctx, proc.returncode, proc.stdout, proc.stderr)
    assert proc.stdout == "", (ctx, repr(proc.stdout))
    assert _RERUN_MARKER in proc.stderr, (ctx, proc.stderr)
    return proc.stderr.split(_RERUN_MARKER, 1)[1].rstrip("\n")


def test_auto_mode_exits_2_with_exact_command_and_is_idempotent() -> None:
    for hook in (HOOK, DISPATCH):
        with tempfile.TemporaryDirectory() as tmp:
            main, wt = _repo(Path(tmp))
            cache = str(Path(tmp) / "cache")
            cmd = "uv run python3 x.py" if hook == HOOK else "python3 x.py"
            want = _prefix(main) + "uv run python3 x.py"
            extracted = ""
            for _ in range(2):
                proc = _run_raw(cmd, wt, hook, permission_mode="auto", session_id="s-auto", cache=cache)
                extracted = _extract_rewritten_cmd(proc, hook)
                assert extracted == want, (hook, repr(extracted))
                assert "uv-worktree-venv-guard" in proc.stderr, (hook, proc.stderr)
            # Rerunning the exact extracted command passes cleanly in auto mode.
            rerun = _run_raw(extracted, wt, hook, permission_mode="auto", session_id="s-auto", cache=cache)
            assert rerun.returncode == 0, (hook, rerun.stderr)
            assert rerun.stdout == "", (hook, repr(rerun.stdout))
            # Auto-mode exit 2 must not consume the non-auto first-note session marker.
            non_auto = _run(cmd, wt, hook, session_id="s-auto", cache=cache)
            assert _command(non_auto) == want and _note(non_auto), (hook, non_auto)
            # Env vars must never override permission_mode from payload JSON.
            env_ignored = _run_raw(
                cmd,
                wt,
                hook,
                permission_mode="default",
                cache=cache,
                env_extra={"LANE_AUTO_MODE": "1", "CLAUDE_PERMISSION_MODE": "auto"},
            )
            assert env_ignored.returncode == 0, (hook, env_ignored.stderr)
            assert _command(json.loads(env_ignored.stdout)) == want, hook


def test_dispatcher_auto_mode_triple_chains_uv_venv_and_worktree_cd() -> None:
    """I79: `cd <managed-wt> && python3 x.py` chains all three mutators into one exit-2 block."""
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main"
        main.mkdir()
        (main / "pyproject.toml").write_text(VIRTUAL)
        (main / "uv.lock").write_text("version = 1\n")
        _git("init", "-q", cwd=main)
        _git("add", "pyproject.toml", "uv.lock", cwd=main)
        _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init", cwd=main)
        wt = main / ".claude" / "worktrees" / "lane-x"
        wt.parent.mkdir(parents=True)
        _git("worktree", "add", "-q", "--detach", str(wt), cwd=main)
        (main / ".venv").mkdir()
        main_r, wt_r = main.resolve(), wt.resolve()
        cache = str(Path(tmp) / "cache")

        cmd = f"cd {wt_r} && python3 x.py"
        want = f"(\ncd {wt_r} && {_prefix(main_r)}uv run python3 x.py\n)"
        proc = _run_raw(cmd, main_r, DISPATCH, permission_mode="auto", session_id="s-triple", cache=cache)
        extracted = _extract_rewritten_cmd(proc, "triple-chain")
        assert extracted == want, repr(extracted)

        rerun = _run_raw(extracted, main_r, DISPATCH, permission_mode="auto", session_id="s-triple", cache=cache)
        assert rerun.returncode == 0, rerun.stderr
        assert rerun.stdout == "", repr(rerun.stdout)


def test_bgrun_bash_c_worktree_uv_run_bypass_closed() -> None:
    """improvement-log.md:4612: `bgrun ... -- bash -c "cd ${lw} && watchdog-run.sh ... -- uv run ..."`
    must inherit UV_PROJECT_ENVIRONMENT=<main>/.venv UV_NO_SYNC=1 via outer env injection."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        cache = str(Path(tmp) / "cache")

        # 1. Exact incident shape with outer variable `${lw}` + `bgrun -- bash -c "..."`
        cmd = f'lw={wt}; bgrun canary -- bash -c "cd ${{lw}} && watchdog-run.sh -- uv run python3 run.py"'
        out = _run(cmd, main, HOOK, session_id="s-bgrun-1", cache=cache)
        want = f'lw={wt}; {_prefix(main)}bgrun canary -- bash -c "cd ${{lw}} && watchdog-run.sh -- uv run python3 run.py"'
        assert _command(out) == want, out
        # Idempotent on rerun (outer UV_PROJECT_ENVIRONMENT governs the command)
        assert _run(want, main, HOOK, session_id="s-bgrun-1", cache=cache) == {}

        # 2. Dispatcher chains uv-python-guard + uv-worktree-venv-guard through `bgrun -- bash -c`
        cmd_bare = f'bgrun job2 -- bash -c "cd {wt} && python3 run.py"'
        out_disp = _run(cmd_bare, main, DISPATCH, session_id="s-bgrun-2", cache=cache)
        want_disp = f'{_prefix(main)}bgrun job2 -- bash -c "cd {wt} && uv run python3 run.py"'
        assert _command(out_disp) == want_disp, out_disp

        # 3. Negative control: `--no-project` inside `bash -c` passes untouched
        cmd_noproj = f"bgrun job3 -- bash -c 'cd {wt} && uv run --no-project python3 run.py'"
        assert _run(cmd_noproj, main, HOOK, session_id="s-bgrun-3", cache=cache) == {}

        # 4. Negative control: explicit UV_PROJECT_ENVIRONMENT inside `bash -c` passes untouched
        cmd_explicit = f"bgrun job4 -- bash -c 'cd {wt} && UV_PROJECT_ENVIRONMENT=/custom/.venv uv run python3 run.py'"
        assert _run(cmd_explicit, main, HOOK, session_id="s-bgrun-4", cache=cache) == {}

        # 5. Negative control: `bash -c` in main checkout (not a worktree) passes untouched
        cmd_main = f'bgrun job5 -- bash -c "cd {main} && uv run python3 run.py"'
        assert _run(cmd_main, main, HOOK, session_id="s-bgrun-5", cache=cache) == {}


if __name__ == "__main__":
    failed = 0
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            try:
                func()
                print(f"  ok   {name}")
            except AssertionError as error:
                failed += 1
                print(f"  FAIL {name}: {error}")
    print("FAIL" if failed else "PASS", f"{failed} failed")
    raise SystemExit(1 if failed else 0)
