"""Tests for unified lane.denyRead / Codex permission profiles and fail-closed sandbox self-test."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest
from test_lane_scripts import wait_for_lane_file

BIN = Path(__file__).resolve().parent.parent / "bin"


def _parse_codex_c_overrides(argv: list[str]) -> dict[str, object]:
    """Parse `-c key=value` pairs emitted for codex into a TOML dict."""
    lines = []
    i = 0
    while i < len(argv):
        if argv[i] == "-c" and i + 1 < len(argv):
            lines.append(argv[i + 1])
            i += 2
        else:
            i += 1
    return tomllib.loads("\n".join(lines)) if lines else {}


@pytest.fixture
def codex_lane(tmp_path: Path):
    """Harness for bin/lane --worker codex with an inspectable fake codex binary.

    FAKE_CODEX_SANDBOX_MODE controls `codex sandbox`:
      - "pass" (default): executes the probe script directly inside a fake environment that
        simulates a working sandbox (returns EPERM for denied files via a tiny wrapper) OR
        runs real `codex sandbox` when `FAKE_CODEX_USE_REAL_SANDBOX=1`.
      - "leak": runs the probe script unsandboxed (so denied reads SUCCEED -> must abort!).
      - "silent-ok": exits 0 without printing the nonce (must abort!).
      - "crash": exits 134 (must abort!).
    """
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    capture = tmp_path / "capture"
    capture.mkdir()
    real_codex = shutil.which("codex") or ""

    fake_codex = fake_bin / "codex"
    fake_codex.write_text(f"""#!{sys.executable}
import json, os, subprocess, sys
from pathlib import Path

capture = Path({str(capture)!r})
argv = sys.argv[1:]
calls_file = capture / "calls.jsonl"
with calls_file.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"cwd": os.getcwd(), "argv": argv}}) + "\\n")

if argv and argv[0] == "sandbox":
    mode = os.environ.get("FAKE_CODEX_SANDBOX_MODE", "real")
    if mode == "real":
        real_bin = {real_codex!r}
        if not real_bin:
            sys.exit("no real codex binary found")
        os.execv(real_bin, [real_bin, *argv])
    elif mode == "leak":
        idx = argv.index("--")
        cmd = argv[idx + 1 :]
        raise SystemExit(subprocess.run(cmd, check=False).returncode)
    elif mode == "silent-ok":
        raise SystemExit(0)
    elif mode == "crash":
        print("simulated sandbox crash", file=sys.stderr)
        raise SystemExit(134)
    raise SystemExit(2)

# codex exec stub: record args and succeed
(capture / "exec.args.json").write_text(json.dumps(argv))
raise SystemExit(0)
""")
    fake_codex.chmod(0o755)

    for tool, output in {"ps": "Thu Aug 27 18:00:00 2026", "lsof": "p1\nf cwd\nn/"}.items():
        path = fake_bin / tool
        path.write_text(f"#!/bin/sh\nprintf '%s\\n' '{output}'\n")
        path.chmod(0o755)

    home = tmp_path / "lanes"
    repo = tmp_path / "repo"
    brief = tmp_path / "brief.md"
    repo.mkdir()
    (repo / "tracked.txt").write_text("base\n")
    brief.write_text("Do the fake codex task.\n")
    for args in [
        ("init", "-q"),
        ("add", "tracked.txt"),
        ("-c", "user.name=Lane Test", "-c", "user.email=lane@example.invalid", "commit", "-qm", "base"),
    ]:
        subprocess.run(["git", "-C", str(repo), *args], check=True)

    env = {k: v for k, v in os.environ.items() if not k.startswith("LANE_")}
    env.update(
        PATH=f"{fake_bin}:{env['PATH']}",
        LANE_HOME=str(home),
        LANE_NICE="0",
        LANE_MAX_RUNNING="none",
        LANE_ARCHIVE_VOLUME=str(tmp_path / "no-archive"),
        DISK_FLOOR_GIB="0",
        FAKE_CODEX_SANDBOX_MODE="real" if real_codex else "leak",
    )

    def invoke(*args, **overrides):
        with tempfile.TemporaryFile(mode="w+") as out:
            result = subprocess.run(
                [str(BIN / "lane"), *args],
                env=env | overrides,
                stdout=out,
                stderr=out,
                timeout=60,
                check=False,
            )
            out.seek(0)
            return result.returncode, out.read()

    return invoke, home, repo, brief, capture


@pytest.mark.skipif(not shutil.which("codex"), reason="requires codex CLI")
def test_codex_fenced_launch_omits_legacy_flags_and_persists_append_only(tmp_path: Path, codex_lane):
    invoke, home, repo, brief, capture = codex_lane
    extra = tmp_path / "extra root"
    extra.mkdir()
    secret_a = extra / "secret_a.txt"
    secret_b = tmp_path / "secret_b"
    secret_c = tmp_path / "secret_c.txt"
    secret_d = tmp_path / "secret_d.txt"
    secret_b.mkdir()
    secret_a.write_text("CANARY_A\n")
    (secret_b / "nested.txt").write_text("CANARY_B\n")
    secret_c.write_text("CANARY_C\n")
    secret_d.write_text("CANARY_D\n")

    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(secret_b)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.codexDenyRead", str(secret_c)], check=True)

    code, out = invoke(
        "run",
        "fenced",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "codex",
        "--keep-checkout",
        "--codex-permission-profile",
        "f2",
        LANE_CODEX_ADD_DIRS=str(extra),
        LANE_CODEX_DENY_READ=str(secret_a),
    )
    assert code == 0, out
    assert "profile=f2 deny_read=on" in out
    assert wait_for_lane_file(home / "fenced.done") == "EXIT=0", (home / "fenced.log").read_text()

    log = (home / "fenced.log").read_text()
    assert "lane-codex-fence: self-test PASS (profile=f2" in log

    exec_args = json.loads((capture / "exec.args.json").read_text())
    assert "-s" not in exec_args and "--sandbox" not in exec_args
    assert "--add-dir" not in exec_args

    cfg = _parse_codex_c_overrides(exec_args)
    assert cfg["default_permissions"] == "f2"
    fs = cfg["permissions"]["f2"]["filesystem"]
    assert fs[":root"] == "read"
    worktree_real = str((repo / ".claude/worktrees/codex-fenced").resolve())
    assert fs[worktree_real] == "write"
    assert fs[str(extra.resolve())] == "write"
    assert fs[str((Path.home() / ".cache/uv").resolve())] == "write"
    assert fs["/private/tmp"] == "write"
    for denied in (secret_a, secret_b, secret_c):
        resolved = str(denied.resolve())
        assert fs[resolved] == "none"
        if os.path.isdir("/System/Volumes/Data"):
            assert fs["/System/Volumes/Data" + resolved] == "none"
    assert "network" not in cfg["permissions"]["f2"]

    meta = json.loads((home / "fenced.json").read_text())
    ws = meta["worker_settings"]
    assert ws["codex_profile"] == "f2"
    recorded_denials = set(ws["codex_deny_read"].split(":"))
    assert {str(secret_a), str(secret_b), str(secret_c)} <= recorded_denials

    # Resume: unsetting repo git config and exporting empty LANE_CODEX_DENY_READ MUST NOT drop denials!
    subprocess.run(["git", "-C", str(repo), "config", "--unset-all", "lane.denyRead"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--unset-all", "lane.codexDenyRead"], check=True)
    code, out = invoke("resume", "fenced", "--no-note", LANE_CODEX_DENY_READ="", LANE_DENY_READ=str(secret_d))
    assert code == 0, out
    assert wait_for_lane_file(home / "fenced.done") == "EXIT=0", (home / "fenced.log").read_text()

    resumed_args = json.loads((capture / "exec.args.json").read_text())
    resumed_fs = _parse_codex_c_overrides(resumed_args)["permissions"]["f2"]["filesystem"]
    for denied in (secret_a, secret_b, secret_c, secret_d):
        assert resumed_fs[str(denied.resolve())] == "none"

    # Resume attempting to clear recorded codex_profile MUST fail closed (exit 2).
    code, out = invoke("resume", "fenced", "--no-note", LANE_CODEX_PROFILE="")
    assert code == 2, out
    assert "cannot clear recorded codex_profile" in out


@pytest.mark.parametrize("sandbox_mode", ["leak", "silent-ok", "crash"])
def test_fail_closed_self_test_aborts_before_codex_exec(tmp_path: Path, codex_lane, sandbox_mode: str):
    invoke, home, repo, brief, capture = codex_lane
    secret = tmp_path / "secret.txt"
    secret_marker = "TOP_SECRET_MUST_NOT_LEAK_999"
    secret.write_text(secret_marker + "\n")

    code, out = invoke(
        "run",
        f"abort-{sandbox_mode}",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "codex",
        "--no-worktree",
        LANE_CODEX_DENY_READ=str(secret),
        FAKE_CODEX_SANDBOX_MODE=sandbox_mode,
    )
    assert code == 0, out
    done = home / f"abort-{sandbox_mode}.done"
    content = wait_for_lane_file(done)
    assert content == "EXIT=2\nFENCE_SELF_TEST_FAILED", content
    assert not (capture / "exec.args.json").exists(), "codex exec ran despite failed fence self-test!"

    state_code, state_out = invoke("state", f"abort-{sandbox_mode}")
    assert state_code == 0 and json.loads(state_out)["state"] == "DONE:2"

    log = (home / f"abort-{sandbox_mode}.log").read_text()
    assert secret_marker not in log, "secret marker leaked into log!"
    if sandbox_mode == "leak":
        assert "FENCE_BREACH_OPEN" in log
        assert "FENCE_BREACH_SYMLINK" in log
        assert "FENCE_BREACH_CAT" in log


def test_validation_and_conflict_refusals_write_done_marker(tmp_path: Path, codex_lane):
    invoke, home, repo, brief, capture = codex_lane
    secret = tmp_path / "secret.txt"
    secret.write_text("secret\n")

    # 1. danger-full-access + deny-read is refused before launch
    code, out = invoke(
        "run",
        "conflict",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "codex",
        "--no-worktree",
        LANE_CODEX_SANDBOX="danger-full-access",
        LANE_CODEX_DENY_READ=str(secret),
    )
    assert code == 2 and "cannot combine danger-full-access" in out
    assert (home / "conflict.done").read_text().startswith("EXIT=2\n")
    assert not (capture / "exec.args.json").exists()

    # 2. relative path in lane.denyRead is refused before launch
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", "relative/path"], check=True)
    code, out = invoke("run", "rel", "--repo", str(repo), "--brief", str(brief), "--worker", "codex", "--no-worktree")
    assert code == 2, out
    assert (home / "rel.done").read_text().startswith("EXIT=2\n")
    subprocess.run(["git", "-C", str(repo), "config", "--unset-all", "lane.denyRead"], check=True)

    # 3. invalid profile name (TOML injection attempt) is refused
    code, out = invoke(
        "run",
        "badprof",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "codex",
        "--no-worktree",
        "--codex-permission-profile",
        'f2"bad',
    )
    assert code == 2, out
    assert (home / "badprof.done").read_text().startswith("EXIT=2\n")

    # 4. --codex-permission-profile rejected for non-codex worker
    code, out = invoke(
        "run",
        "wrongworker",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "claude",
        "--no-worktree",
        "--codex-permission-profile",
        "f2",
    )
    assert code == 2 and "--codex-permission-profile applies only to --worker codex" in out


@pytest.mark.skipif(not shutil.which("codex"), reason="requires codex CLI")
def test_real_codex_sandbox_controls_and_network_isolation(tmp_path: Path):
    repo = tmp_path / "repo"
    secret_dir = tmp_path / "vault"
    secret_file = tmp_path / "creds.toml"
    missing = tmp_path / "future.sparsebundle"
    repo.mkdir()
    secret_dir.mkdir()
    (secret_dir / ".canary").write_text("CANARY_DATA\n")
    secret_file.write_text("TOKEN=secret\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(secret_dir)], check=True)

    # 1. Self-test passes on real codex sandbox (file + dir with .canary + missing + APFS firmlink)
    res = subprocess.run(
        [
            str(BIN / "lane-codex-fence"),
            "self-test",
            "--repo",
            str(repo),
            "--worktree",
            str(repo),
            "--sandbox",
            "workspace-write",
            "--network",
            "0",
            "--deny-read",
            f"{secret_file}:{missing}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert "self-test PASS" in res.stderr

    # 2. Verify network is blocked when network=0 and .git stays read-only while worktree writes succeed
    args_proc = subprocess.run(
        [
            str(BIN / "lane-codex-fence"),
            "args",
            "--repo",
            str(repo),
            "--worktree",
            str(repo),
            "--sandbox",
            "workspace-write",
            "--network",
            "0",
            "--deny-read",
            str(secret_file),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    c_args = [a for a in args_proc.stdout.split("\0") if a]
    probe = """
import pathlib, socket, sys
wt = pathlib.Path(sys.argv[1])
# worktree write allowed
p = wt / "probe_ok.txt"
p.write_text("ok")
p.unlink()
# .git write denied
try:
    (wt / ".git" / "probe_bad").write_text("no")
    sys.exit("GIT_WRITE_BREACH")
except PermissionError:
    pass
# network denied
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    s.connect(("127.0.0.1", 1))
    sys.exit("NET_BREACH")
except PermissionError:
    pass
print("CONTROLS_OK")
"""
    check_proc = subprocess.run(
        ["codex", "sandbox", *c_args, "-P", "lane_fenced", "--", os.path.realpath(sys.executable), "-S", "-c", probe, str(repo)],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0 and "CONTROLS_OK" in check_proc.stdout, check_proc.stderr + check_proc.stdout

    # 3. Unknown custom profile without deny-read fails closed
    bad = subprocess.run(
        [str(BIN / "lane-codex-fence"), "self-test", "--worktree", str(repo), "--profile", "no_such_profile_123"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2


def test_firmlink_parity_between_codex_fence_and_lane_agy(tmp_path: Path):
    """Ensure bin/lane-codex-fence and bin/lane-agy stay aligned on APFS firmlink expansion."""
    probe = tmp_path / "secret.txt"
    probe.write_text("x\n")
    args_proc = subprocess.run(
        [str(BIN / "lane-codex-fence"), "args", "--worktree", str(tmp_path), "--deny-read", str(probe)],
        capture_output=True,
        text=True,
        check=True,
    )
    c_args = [a for a in args_proc.stdout.split("\0") if a]
    codex_fs = _parse_codex_c_overrides(c_args)["permissions"]["lane_fenced"]["filesystem"]
    codex_none = {k for k, v in codex_fs.items() if v == "none"}

    # Check lane-agy produces the same resolved + APFS firmlink paths for the same target
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(probe)], check=True)
    py_check = f"""
import importlib.machinery, importlib.util, json
loader = importlib.machinery.SourceFileLoader("lane_agy", {str(BIN / "lane-agy")!r})
spec = importlib.util.spec_from_loader("lane_agy", loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)
print(json.dumps(sorted(str(p) for p in mod.read_denials({str(repo)!r}))))
"""
    agy_out = subprocess.check_output([sys.executable, "-c", py_check], text=True)
    agy_denials = set(json.loads(agy_out))
    assert codex_none <= agy_denials, f"codex_none={codex_none} not subset of agy_denials={agy_denials}"
