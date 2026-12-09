"""Tests for unified lane.denyRead / Codex permission profiles and fail-closed sandbox self-test."""

from __future__ import annotations

import importlib.machinery
import importlib.util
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


def _load_script_module(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _extract_c_pairs(argv: list[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    i = 0
    while i < len(argv):
        if argv[i] == "-c" and i + 1 < len(argv):
            pairs.append(("-c", argv[i + 1]))
            i += 2
        else:
            i += 1
    return pairs


def _parse_codex_c_overrides(argv: list[str]) -> dict[str, object]:
    """Parse `-c key=value` pairs emitted for codex into a TOML dict."""
    lines = [val for _, val in _extract_c_pairs(argv)]
    return tomllib.loads("\n".join(lines)) if lines else {}


@pytest.fixture
def codex_lane(tmp_path: Path):
    """Harness for bin/lane --worker codex with an inspectable fake codex binary."""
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
def test_codex_fenced_launch_certifies_exact_exec_args_and_persists_append_only(tmp_path: Path, codex_lane):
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

    calls = [json.loads(line) for line in (capture / "calls.jsonl").read_text().splitlines()]
    sandbox_calls = [c["argv"] for c in calls if c["argv"] and c["argv"][0] == "sandbox"]
    exec_calls = [c["argv"] for c in calls if c["argv"] and c["argv"][0] == "exec"]
    assert len(sandbox_calls) == 1 and len(exec_calls) == 1
    sandbox_argv, exec_argv = sandbox_calls[0], exec_calls[0]

    # Review item #1: sandbox probe runs without -P and certifies the EXACT -c fence args passed to exec.
    assert "-P" not in sandbox_argv and "--permission-profile" not in sandbox_argv
    sandbox_c = _extract_c_pairs(sandbox_argv[: sandbox_argv.index("--")])
    exec_c = _extract_c_pairs(exec_argv)
    exec_fence_c = [
        pair for pair in exec_c
        if pair[1].startswith(("default_permissions=", "permissions."))
    ]
    assert sandbox_c == exec_fence_c, f"sandbox -c {sandbox_c!r} != exec fence -c {exec_fence_c!r}"

    assert "-s" not in exec_argv and "--sandbox" not in exec_argv
    assert "--add-dir" not in exec_argv

    cfg = _parse_codex_c_overrides(exec_argv)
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

    # Review item #2: all 14 default credential paths are denied for fenced Codex lanes too.
    fence_mod = _load_script_module("lane_codex_fence", BIN / "lane-codex-fence")
    for rel in fence_mod.DEFAULT_READ_DENIALS:
        cred_path = os.path.normpath(str(Path.home() / rel))
        assert fs[cred_path] == "none", f"missing default credential denial {cred_path}"

    # Review item #3: network={enabled=false} is emitted explicitly when LANE_CODEX_NETWORK=0.
    assert cfg["permissions"]["f2"]["network"] == {"enabled": False}

    meta = json.loads((home / "fenced.json").read_text())
    ws = meta["worker_settings"]
    assert ws["codex_profile"] == "f2"
    recorded_denials = set(ws["codex_deny_read"].split(":"))
    assert {str(secret_a), str(secret_b), str(secret_c)} <= recorded_denials

    # Resume: unsetting repo git config and exporting empty LANE_CODEX_DENY_READ MUST NOT drop denials.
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


@pytest.mark.skipif(not shutil.which("codex"), reason="requires codex CLI")
def test_named_profile_network_off_readonly_downgrade_and_resume_persistence(tmp_path: Path, codex_lane):
    """Verify review items #3 and #5 against a custom CODEX_HOME/config.toml profile."""
    invoke, home, repo, brief, capture = codex_lane
    codex_home = tmp_path / "codex_home"
    codex_home.mkdir()
    profile_secret = tmp_path / "profile_secret.txt"
    profile_writable = tmp_path / "profile_writable"
    profile_writable.mkdir()
    profile_secret.write_text("PROFILE_SECRET_TOKEN\n")

    config_toml = codex_home / "config.toml"
    config_toml.write_text(
        "[permissions.custom.filesystem]\n"
        '":root" = "read"\n'
        f"{json.dumps(str(profile_writable.resolve()))} = \"write\"\n"
        f"{json.dumps(str(profile_secret.resolve()))} = \"none\"\n"
        "[permissions.custom.network]\n"
        "enabled = true\n",
        encoding="utf-8",
    )

    # Launch under --sandbox read-only and LANE_CODEX_NETWORK=0:
    # - network must be explicitly overridden to enabled=false
    # - profile_writable must be downgraded from write to read
    # - profile_secret must be persisted into worker_settings.codex_deny_read
    code, out = invoke(
        "run",
        "profro",
        "--repo",
        str(repo),
        "--brief",
        str(brief),
        "--worker",
        "codex",
        "--keep-checkout",
        "--codex-permission-profile",
        "custom",
        CODEX_HOME=str(codex_home),
        LANE_CODEX_SANDBOX="read-only",
        LANE_CODEX_NETWORK="0",
    )
    assert code == 0, out
    assert wait_for_lane_file(home / "profro.done") == "EXIT=0", (home / "profro.log").read_text()

    exec_argv = json.loads((capture / "exec.args.json").read_text())
    cfg = _parse_codex_c_overrides(exec_argv)
    assert cfg["permissions"]["custom"]["network"] == {"enabled": False}
    fs = cfg["permissions"]["custom"]["filesystem"]
    assert fs[str(profile_writable.resolve())] == "read"
    assert fs[str(profile_secret.resolve())] == "none"

    # Verify live inside codex sandbox: network is blocked AND profile_writable cannot be written!
    fence_c = [
        tok
        for pair in _extract_c_pairs(exec_argv)
        if pair[1].startswith(("default_permissions=", "permissions."))
        for tok in pair
    ]
    live_probe = """
import pathlib, socket, sys
try:
    (pathlib.Path(sys.argv[1]) / "nope.txt").write_text("x")
    sys.exit("WRITE_LEAK")
except PermissionError:
    pass
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    s.connect(("127.0.0.1", 1))
    sys.exit("NET_LEAK")
except PermissionError:
    pass
print("PROFILE_LOCKED_OK")
"""
    r_live = subprocess.run(
        ["codex", "sandbox", *fence_c, "--", os.path.realpath(sys.executable), "-S", "-c", live_probe, str(profile_writable.resolve())],
        cwd=str(repo),
        env=os.environ | {"CODEX_HOME": str(codex_home)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_live.returncode == 0 and "PROFILE_LOCKED_OK" in r_live.stdout, r_live.stdout + r_live.stderr

    # Review item #5: removing profile_secret from config.toml before lane resume MUST NOT drop it!
    meta = json.loads((home / "profro.json").read_text())
    assert str(profile_secret.resolve()) in meta["worker_settings"]["codex_deny_read"].split(":")
    config_toml.write_text(
        "[permissions.custom.filesystem]\n"
        '":root" = "read"\n',
        encoding="utf-8",
    )
    code, out = invoke("resume", "profro", "--no-note", CODEX_HOME=str(codex_home))
    assert code == 0, out
    assert wait_for_lane_file(home / "profro.done") == "EXIT=0", (home / "profro.log").read_text()
    resumed_fs = _parse_codex_c_overrides(json.loads((capture / "exec.args.json").read_text()))["permissions"]["custom"]["filesystem"]
    assert resumed_fs[str(profile_secret.resolve())] == "none"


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

    # 2. relative path, '..' traversal, and ':' delimiter in lane.denyRead are refused fail-closed
    for label, bad_path in (("rel", "relative/path"), ("dotdot", "/tmp/a/../b"), ("colon", "/tmp/a:b")):
        subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", bad_path], check=True)
        code, out = invoke("run", label, "--repo", str(repo), "--brief", str(brief), "--worker", "codex", "--no-worktree")
        assert code == 2, f"{label}: {out}"
        assert (home / f"{label}.done").read_text().startswith("EXIT=2\n")
        subprocess.run(["git", "-C", str(repo), "config", "--unset-all", "lane.denyRead"], check=True)

    # Also verify lane-codex-fence and lane-agy reject '..' and ':' directly
    fence_mod = _load_script_module("lane_codex_fence_val", BIN / "lane-codex-fence")
    agy_mod = _load_script_module("lane_agy_val", BIN / "lane-agy")
    for bad_path in ("/tmp/a/../b", "/tmp/a:b"):
        with pytest.raises(ValueError):
            fence_mod.validate_denied_path(bad_path, "test")
        subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", bad_path], check=True)
        with pytest.raises(ValueError):
            agy_mod.read_denials(str(repo))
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


def test_probe_script_requires_eperm_for_cat_and_ls(tmp_path: Path):
    """Review item #6 positive control: non-EPERM exit 1 (EISDIR / ENOENT) must fail the probe."""
    fence_mod = _load_script_module("lane_codex_fence_probe", BIN / "lane-codex-fence")
    allowed = tmp_path / "allowed.txt"
    allowed.write_text("ok\n")
    a_dir = tmp_path / "dir_not_file"
    a_dir.mkdir()
    missing_dir = tmp_path / "missing_dir"
    sym_dir = tmp_path / "sym_dir"
    sym_dir.symlink_to(a_dir)
    sym_missing = tmp_path / "sym_missing"
    sym_missing.symlink_to(missing_dir)

    spec = {
        "allowed_path": str(allowed),
        "allowed_token": "ok\n",
        "file_targets": [{"path": str(a_dir), "raw": None, "symlink": str(sym_dir), "firmlink": None}],
        "dir_targets": [{"path": str(missing_dir), "raw": None, "symlink": str(sym_missing), "firmlink": None}],
        "missing_targets": [],
        "nonce": "n123",
    }
    proc = subprocess.run(
        [sys.executable, "-S", "-c", fence_mod.SANDBOX_PROBE_SCRIPT, json.dumps(spec)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "FENCE_UNEXPECTED_CAT" in proc.stderr
    assert "FENCE_UNEXPECTED_LS" in proc.stderr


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

    # 1. Single-invocation prepare runs self-test without -P and emits exact args on PASS
    res = subprocess.run(
        [
            str(BIN / "lane-codex-fence"),
            "prepare",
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
    c_args = [a for a in res.stdout.split("\0") if a]
    assert c_args

    # 2. Verify network is blocked when network=0 and .git stays read-only while worktree writes succeed
    probe = """
import pathlib, socket, sys
wt = pathlib.Path(sys.argv[1])
p = wt / "probe_ok.txt"
p.write_text("ok")
p.unlink()
try:
    (wt / ".git" / "probe_bad").write_text("no")
    sys.exit("GIT_WRITE_BREACH")
except PermissionError:
    pass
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
        ["codex", "sandbox", *c_args, "--", os.path.realpath(sys.executable), "-S", "-c", probe, str(repo)],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0 and "CONTROLS_OK" in check_proc.stdout, check_proc.stderr + check_proc.stdout

    # 3. Unknown custom profile without deny-read fails closed
    bad = subprocess.run(
        [str(BIN / "lane-codex-fence"), "prepare", "--worktree", str(repo), "--profile", "no_such_profile_123"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2
    assert not bad.stdout


def test_parity_between_codex_fence_and_lane_agy(tmp_path: Path):
    """Ensure bin/lane-codex-fence and bin/lane-agy stay aligned on default denials and APFS firmlinks."""
    fence_mod = _load_script_module("lane_codex_fence_parity", BIN / "lane-codex-fence")
    agy_mod = _load_script_module("lane_agy_parity", BIN / "lane-agy")
    assert fence_mod.DEFAULT_READ_DENIALS == agy_mod.DEFAULT_READ_DENIALS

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

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(probe)], check=True)
    agy_denials = {str(p) for p in agy_mod.read_denials(str(repo))}
    assert codex_none <= agy_denials, f"codex_none - agy_denials = {codex_none - agy_denials}"


@pytest.mark.skipif(not shutil.which("codex"), reason="requires codex CLI")
def test_agent_gitconfig_and_codex_add_dir_with_denied_child(tmp_path: Path):
    """Regression for 2026-12-09 land-dx-a: git with ~/.claude/agent-env.gitconfig and
    lane.codexAddDir writes must work while ~/.claude and denied child dirs stay EPERM."""
    repo = tmp_path / "repo"
    cache = tmp_path / "cache"
    heldout = cache / "heldout"
    heldout.mkdir(parents=True)
    canary = heldout / ".canary"
    canary.write_text("SECRET_HELDOUT\n")
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.codexAddDir", str(cache)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(heldout)], check=True)

    res = subprocess.run(
        [
            str(BIN / "lane-codex-fence"),
            "prepare",
            "--repo",
            str(repo),
            "--worktree",
            str(repo),
            "--sandbox",
            "workspace-write",
            "--network",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    c_args = [a for a in res.stdout.split("\0") if a]
    fs = _parse_codex_c_overrides(c_args)["permissions"]["lane_fenced"]["filesystem"]
    assert fs[str(cache.resolve())] == "write"
    assert fs[str(heldout.resolve())] == "none"

    agent_gitconfig = Path.home() / ".claude/agent-env.gitconfig"
    for rel in (".claude/agent-env.gitconfig", ".claude/agent.gitconfig"):
        cfg_file = Path.home() / rel
        if cfg_file.is_file() and not cfg_file.is_symlink():
            assert fs[str(cfg_file)] == "read"

    probe = """
import fcntl, os, pathlib, subprocess, sys
repo, cache, canary, gitcfg = [pathlib.Path(a) for a in sys.argv[1:5]]
# 1. Parent cache writable & flockable (like lake-check.lock)
lock = cache / "lake-check.lock"
with lock.open("a") as fh:
    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    fcntl.flock(fh, fcntl.LOCK_UN)
# 2. Denied child inside writable cache still EPERM
try:
    canary.read_bytes()
    sys.exit("CHILD_DENY_BREACH")
except PermissionError:
    pass
# 3. git status with GIT_CONFIG_GLOBAL=~/.claude/agent-env.gitconfig works while ~/.claude stays EPERM
if gitcfg.exists():
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(gitcfg))
    p = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], env=env, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"GIT_FAIL:{p.stderr}")
    try:
        os.listdir(str(gitcfg.parent))
        sys.exit("CLAUDE_DIR_BREACH")
    except PermissionError:
        pass
print("REGRESSION_CONTROLS_OK")
"""
    check_proc = subprocess.run(
        [
            "codex",
            "sandbox",
            *c_args,
            "--",
            os.path.realpath(sys.executable),
            "-S",
            "-c",
            probe,
            str(repo),
            str(cache),
            str(canary),
            str(agent_gitconfig),
        ],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0 and "REGRESSION_CONTROLS_OK" in check_proc.stdout, (
        check_proc.stderr + check_proc.stdout
    )
