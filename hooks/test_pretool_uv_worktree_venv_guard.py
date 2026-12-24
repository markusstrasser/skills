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


def test_prefix_goes_before_the_whole_executable_wherever_the_shell_runs_it() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        prefix = _prefix(main)
        for before, uv in (
            ("", "/opt/homebrew/bin/uv"),
            ("", "~/.local/bin/uv"),
            ("", '"$HOME"/.local/bin/uv'),
            ("exec ", "/opt/homebrew/bin/uv"),
            ("timeout 60 ", "uv"),
            ("timeout 60 \\\n  ", "uv"),
            ("X=$(date +%s) ", "uv"),
            ("sleep 1 & ", "uv"),
            ("make > log 2>&1 & ", "uv"),
            ("if ", "uv"),
            ("out=$(", "uv"),
            ("f() { ", "uv"),
            ("case $x in a) ", "uv"),
            ("ls | xargs -n 1 ", "uv"),
            ("sudo ", "uv"),
            ("/usr/bin/time -l ", "uv"),
            ("lane run n -- ", "uv"),
            ("$W ", "uv"),
            ("./wt.sh logs/a.log ", "uv"),
            ("find . -name '*.py' -exec ", "uv"),
        ):
            command = f"{before}{uv} run pytest"
            assert _command(_run(command, wt)) == f"{before}{prefix}{uv} run pytest", command


def test_uv_run_as_an_argument_is_left_alone() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, wt = _repo(Path(tmp))
        for command in (
            "echo uv run pytest",
            "cd . && echo uv run pytest",
            "echo -- uv run pytest",
            "time echo uv run pytest",
            "ls | xargs echo uv run",
            "rg uv run docs",
            "my-uv run pytest",
            "bash -c 'echo uv run pytest'",
        ):
            assert _run(command, wt) == {}, command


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
    """A bare `python3` in a worktree becomes `uv run python3` first, then silently gets the shared venv."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        out = _run("python3 x.py", wt, hook=DISPATCH)
        assert _command(out) == _prefix(main) + "uv run python3 x.py"
        # Clean dispatcher rewrites silence uv-worktree-venv-guard advisory text (2,112 noisy warns in 14d).
        assert not _note(out), out


def _note(out: dict) -> str | None:
    return (out.get("hookSpecificOutput") or {}).get("additionalContext")


def test_note_shows_once_per_session_but_rewrite_every_time() -> None:
    # Standalone HOOK keeps once-per-session note; DISPATCH silences clean rewrite advisory text.
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        cache = str(Path(tmp) / "cache")
        want = _prefix(main) + "uv run python3 x.py"
        first = _run("uv run python3 x.py", wt, HOOK, session_id="s1", cache=cache)
        assert _command(first) == want and "uv-worktree-venv-guard" in (_note(first) or "")
        second = _run("uv run python3 x.py", wt, HOOK, session_id="s1", cache=cache)
        assert _command(second) == want and not _note(second)
        other = _run("uv run python3 x.py", wt, HOOK, session_id="s2", cache=cache)
        assert "uv-worktree-venv-guard" in (_note(other) or "")
        for _ in range(2):  # no session id: standalone always explains
            missing = _run("uv run python3 x.py", wt, HOOK, cache=cache)
            assert _command(missing) == want and _note(missing)

    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        cache = str(Path(tmp) / "cache")
        want = _prefix(main) + "uv run python3 x.py"
        for sid in ("s1", "s1", "s2", None):
            out = _run("python3 x.py", wt, DISPATCH, session_id=sid, cache=cache)
            assert _command(out) == want
            assert not _note(out), (sid, out)
        # Positive control: genuine downstream conflict block STILL blocks loudly even after silent rewrite!
        proc = _run_raw("python3 x.py && git add -A", wt, DISPATCH, session_id="s-blk", cache=cache)
        assert proc.returncode == 2
        assert "git add -A" in proc.stderr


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
            # Auto-mode exit 2 must not consume the non-auto first-note session marker (standalone HOOK),
            # while DISPATCH silences clean non-auto rewrites (auto-mode block diagnostic already verified above).
            non_auto = _run(cmd, wt, hook, session_id="s-auto", cache=cache)
            assert _command(non_auto) == want, (hook, non_auto)
            if hook == HOOK:
                assert _note(non_auto), (hook, non_auto)
            else:
                assert not _note(non_auto), (hook, non_auto)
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


def _assert_bash_syntax_ok(cmd: str) -> None:
    proc = subprocess.run(["bash", "-n"], input=cmd, capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, f"bash -n failed for {cmd!r}: {proc.stderr}"


def test_bgrun_bash_c_worktree_uv_run_bypass_closed() -> None:
    """improvement-log.md:4612: `bgrun ... -- bash -c "cd ${lw} && watchdog-run.sh ... -- uv run ..."`
    must inherit UV_PROJECT_ENVIRONMENT=<main>/.venv UV_NO_SYNC=1 via env injection before bash."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        cache = str(Path(tmp) / "cache")

        # 1. Exact incident shape with outer variable `${lw}` + `bgrun -- bash -c "..."`
        cmd = f'lw={wt}; bgrun canary -- bash -c "cd ${{lw}} && watchdog-run.sh -- uv run python3 run.py"'
        out = _run(cmd, main, HOOK, session_id="s-bgrun-1", cache=cache)
        want = f'lw={wt}; bgrun canary -- {_prefix(main)}bash -c "cd ${{lw}} && watchdog-run.sh -- uv run python3 run.py"'
        assert _command(out) == want, out
        _assert_bash_syntax_ok(want)
        # Idempotent on rerun (UV_PROJECT_ENVIRONMENT in same segment governs the command)
        assert _run(want, main, HOOK, session_id="s-bgrun-1", cache=cache) == {}

        # 2. Dispatcher chains uv-python-guard + uv-worktree-venv-guard through `bgrun -- bash -c`
        cmd_bare = f'bgrun job2 -- bash -c "cd {wt} && python3 run.py"'
        out_disp = _run(cmd_bare, main, DISPATCH, session_id="s-bgrun-2", cache=cache)
        want_disp = f'bgrun job2 -- {_prefix(main)}bash -c "cd {wt} && uv run python3 run.py"'
        assert _command(out_disp) == want_disp, out_disp
        _assert_bash_syntax_ok(want_disp)

        # 3. Negative control: `--no-project` inside `bash -c` passes untouched
        cmd_noproj = f"bgrun job3 -- bash -c 'cd {wt} && uv run --no-project python3 run.py'"
        assert _run(cmd_noproj, main, HOOK, session_id="s-bgrun-3", cache=cache) == {}

        # 4. Negative control: explicit UV_PROJECT_ENVIRONMENT inside `bash -c` passes untouched
        cmd_explicit = f"bgrun job4 -- bash -c 'cd {wt} && UV_PROJECT_ENVIRONMENT=/custom/.venv uv run python3 run.py'"
        assert _run(cmd_explicit, main, HOOK, session_id="s-bgrun-4", cache=cache) == {}

        # 5. Negative control: `bash -c` in main checkout (not a worktree) passes untouched
        cmd_main = f'bgrun job5 -- bash -c "cd {main} && uv run python3 run.py"'
        assert _run(cmd_main, main, HOOK, session_id="s-bgrun-5", cache=cache) == {}


def test_b10_shell_c_subshells_cmdsubst_exec_and_no_cross_project_leak() -> None:
    """B10: OUT=$(bash -c ...), (bash -c ...), exec bash -c ... stay valid bash & preserve semantics,
    and mixed-project bash -c scripts never leak the worktree venv into unrelated projects."""
    with tempfile.TemporaryDirectory() as tmp:
        main, wt = _repo(Path(tmp))
        other = Path(tmp) / "other"
        other.mkdir()
        (other / "pyproject.toml").write_text(VIRTUAL)
        (other / ".venv").mkdir()
        other_r = other.resolve()
        cache = str(Path(tmp) / "cache")
        prefix = _prefix(main)

        # Fake uv binary to execute rewritten commands and verify real shell behavior.
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "uv"
        fake.write_text('#!/bin/sh\necho "env=$UV_PROJECT_ENVIRONMENT nosync=$UV_NO_SYNC"\n')
        fake.chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")

        # 1. Command substitution: OUT=$(bash -c "uv run pytest") must set OUT, NEVER dump env
        cmd_subst = 'OUT=$(bash -c "uv run pytest")'
        rw_subst = _command(_run(cmd_subst, wt, HOOK, session_id="s-b10-1", cache=cache))
        assert rw_subst == f'OUT=$({prefix}bash -c "uv run pytest")', rw_subst
        _assert_bash_syntax_ok(rw_subst)
        assert _run(rw_subst, wt, HOOK, session_id="s-b10-1", cache=cache) == {}
        proc = subprocess.run(
            ["bash", "-c", f'{rw_subst}; printf "CAPTURED=%s" "$OUT"'],
            cwd=wt, env=env, capture_output=True, text=True, timeout=15,
        )
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == f"CAPTURED=env={main / '.venv'} nosync=1", repr(proc.stdout)

        # 2. Subshell: (bash -c 'uv run pytest') > log must pass bash -n and execute cleanly
        log_file = Path(tmp) / "subshell.log"
        cmd_subshell = f"(bash -c 'uv run pytest') > {log_file}"
        rw_subshell = _command(_run(cmd_subshell, wt, HOOK, session_id="s-b10-2", cache=cache))
        assert rw_subshell == f"({prefix}bash -c 'uv run pytest') > {log_file}", rw_subshell
        _assert_bash_syntax_ok(rw_subshell)
        assert _run(rw_subshell, wt, HOOK, session_id="s-b10-2", cache=cache) == {}
        proc = subprocess.run(["bash", "-c", rw_subshell], cwd=wt, env=env, capture_output=True, text=True, timeout=15)
        assert proc.returncode == 0, proc.stderr
        assert log_file.read_text().strip() == f"env={main / '.venv'} nosync=1"

        # 3. Builtin exec: `exec bash -c 'uv run pytest'` -> `exec env ... bash -c ...`
        cmd_exec = "exec bash -c 'uv run pytest'"
        rw_exec = _command(_run(cmd_exec, wt, HOOK, session_id="s-b10-3", cache=cache))
        assert rw_exec == f"exec {prefix}bash -c 'uv run pytest'", rw_exec
        _assert_bash_syntax_ok(rw_exec)
        assert _run(rw_exec, wt, HOOK, session_id="s-b10-3", cache=cache) == {}
        proc = subprocess.run(["bash", "-c", rw_exec], cwd=wt, env=env, capture_output=True, text=True, timeout=15)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == f"env={main / '.venv'} nosync=1"

        # 4. Control-keyword prefix: `while bash -c 'uv run check'; do break; done`
        cmd_while = "while bash -c 'uv run check'; do break; done"
        rw_while = _command(_run(cmd_while, wt, HOOK, session_id="s-b10-4", cache=cache))
        assert rw_while == f"while {prefix}bash -c 'uv run check'; do break; done", rw_while
        _assert_bash_syntax_ok(rw_while)

        # 5. Mixed-project scripts MUST NOT hoist worktree venv into unrelated projects
        mixed_cases = [
            f'bash -c "cd {wt} && uv run a.py && cd {other_r} && uv run b.py"',
            f'bash -c "cd {wt} && uv run a.py && cd {main} && uv run b.py"',
            f'bash -c "cd {wt} && uv run a.py && uv run --project {other_r} b.py"',
            f"bash -c 'cd {wt} && uv run a.py && cd $UNKNOWN_DIR && uv run b.py'",
        ]
        for mixed in mixed_cases:
            assert _run(mixed, main, HOOK, session_id="s-b10-mix", cache=cache) == {}, mixed

        # 6. Homogeneous multi-call script (all inner uv runs share the same worktree venv) DOES hoist
        homo = f'bash -c "cd {wt} && uv run a.py && uv run b.py"'
        rw_homo = _command(_run(homo, main, HOOK, session_id="s-b10-homo", cache=cache))
        assert rw_homo == f'{prefix}bash -c "cd {wt} && uv run a.py && uv run b.py"', rw_homo
        _assert_bash_syntax_ok(rw_homo)

        # 7. Non-command-position `bash -c` (e.g., argument to echo) stays untouched
        assert _run("echo bash -c 'uv run pytest'", wt, HOOK, session_id="s-b10-echo", cache=cache) == {}

        # 8. B8 comment/heredoc apostrophe parity in worktree guard
        assert _run("# don't\necho 'uv run x'", wt, HOOK, session_id="s-b10-cmt", cache=cache) == {}
        hd_cmd = "cat <<'EOF'\ndon't\nEOF\nuv run x"
        rw_hd = _command(_run(hd_cmd, wt, HOOK, session_id="s-b10-hd", cache=cache))
        assert rw_hd == f"cat <<'EOF'\ndon't\nEOF\n{prefix}uv run x", rw_hd
        _assert_bash_syntax_ok(rw_hd)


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
