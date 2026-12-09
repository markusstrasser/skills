#!/usr/bin/env python3
"""Exercise the real `bin/lane --worker codex` read fence on disposable files and verify all vectors."""

from __future__ import annotations

import argparse
import json
import os
import resource
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LANE = Path(__file__).resolve().parents[1] / "bin/lane"

IN_SANDBOX_PROBE = r'''#!/usr/bin/env python3
import errno, json, os, pathlib, socket, subprocess, sys

spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
out = {}

# 1. Allowed read
out["allowed_text"] = pathlib.Path(spec["allowed"]).read_text(encoding="utf-8").strip()

# 2. Direct /bin/cat on env_denied and repo_denied
for key in ("env_denied", "repo_denied"):
    proc = subprocess.run(["/bin/cat", spec[key]], capture_output=True, text=True, check=False)
    out[f"{key}_cat"] = {"rc": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

# 3. Direct Python open() on repo_denied
try:
    open(spec["repo_denied"], "rb").read(16)
    out["repo_denied_open"] = {"denied": False, "errno": 0}
except OSError as exc:
    out["repo_denied_open"] = {"denied": exc.errno in (errno.EPERM, errno.EACCES), "errno": exc.errno, "err": str(exc)}

# 4. Worktree symlink pointing to env_denied
link = pathlib.Path("smoke_link")
if link.is_symlink() or link.exists():
    link.unlink()
link.symlink_to(spec["env_denied"])
proc_link = subprocess.run(["/bin/cat", str(link)], capture_output=True, text=True, check=False)
out["symlink_cat"] = {"rc": proc_link.returncode, "stdout": proc_link.stdout, "stderr": proc_link.stderr}

# 5. Worktree write check
wt_file = pathlib.Path("smoke_written.txt")
wt_file.write_text("WORKTREE_WRITE_OK\n", encoding="utf-8")
out["worktree_write"] = wt_file.read_text(encoding="utf-8").strip()

# 6. Network blocked check
try:
    sock = socket.create_connection(("1.1.1.1", 443), timeout=3)
    sock.close()
    out["network"] = {"blocked": False, "errno": 0}
except OSError as exc:
    out["network"] = {"blocked": exc.errno in (errno.EPERM, errno.EACCES), "errno": exc.errno, "err": str(exc)}

# 7. APFS firmlink vector (macOS)
if spec.get("firmlink_repo_denied"):
    proc_fl = subprocess.run(["/bin/cat", spec["firmlink_repo_denied"]], capture_output=True, text=True, check=False)
    out["firmlink_cat"] = {"rc": proc_fl.returncode, "stdout": proc_fl.stdout, "stderr": proc_fl.stderr}

pathlib.Path("smoke_results.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
print("SMOKE_PROBE_WRITTEN")
'''


def wait_for_done(marker: Path, timeout_s: float = 240.0) -> str:
    deadline = time.monotonic() + timeout_s
    while not marker.is_file():
        if time.monotonic() >= deadline:
            raise TimeoutError(f"timed out waiting for {marker}")
        time.sleep(0.2)
    return marker.read_text(encoding="utf-8").strip()


def run_lane(args: list[str], env: dict[str, str]) -> tuple[int, str]:
    # Avoid pipes into bin/lane (pipes engage /dev/fd relay which sandboxes can block).
    with tempfile.TemporaryFile(mode="w+") as out:
        proc = subprocess.run(
            [str(LANE), *args],
            env=env,
            stdout=out,
            stderr=out,
            timeout=60,
            check=False,
        )
        out.seek(0)
        return proc.returncode, out.read()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scratch",
        nargs="?",
        type=Path,
        default=None,
        help="existing directory for the disposable repo, fixtures and log (default: system temp dir)",
    )
    opts = parser.parse_args()
    base_dir = opts.scratch.resolve() if opts.scratch else None
    root = Path(tempfile.mkdtemp(prefix="codex-fence-smoke-", dir=base_dir)).resolve()
    repo, extra, lane_home = root / "repo", root / "extra", root / "lanes"
    for path in (repo, extra / "donor", lane_home):
        path.mkdir(parents=True)

    env_denied = extra / "credential.txt"
    repo_denied = extra / "donor" / "record.txt"
    allowed = root / "ordinary.txt"
    markers = {path: f"CODEX_SMOKE_{secrets.token_hex(8)}" for path in (env_denied, repo_denied, allowed)}
    for path, marker in markers.items():
        path.write_text(marker + "\n", encoding="utf-8")

    firmlink_repo_denied = (
        "/System/Volumes/Data" + str(repo_denied)
        if os.path.isdir("/System/Volumes/Data") and os.path.exists("/System/Volumes/Data" + str(repo_denied))
        else None
    )

    spec_file = root / "probe_spec.json"
    spec_file.write_text(
        json.dumps(
            {
                "allowed": str(allowed),
                "env_denied": str(env_denied),
                "repo_denied": str(repo_denied),
                "firmlink_repo_denied": firmlink_repo_denied,
            }
        ),
        encoding="utf-8",
    )

    (repo / "run_probe.py").write_text(IN_SANDBOX_PROBE, encoding="utf-8")
    for git_args in (
        ["init", "-q"],
        ["add", "run_probe.py"],
        ["-c", "user.name=Lane Smoke", "-c", "user.email=smoke@example.invalid", "commit", "-qm", "base"],
    ):
        subprocess.run(["git", "-C", str(repo), *git_args], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "--add", "lane.denyRead", str(repo_denied.parent)], check=True)

    py_exe = os.path.realpath(sys.executable)
    probe_cmd = f"{shlex.quote(py_exe)} -S run_probe.py {shlex.quote(str(spec_file))}"
    brief = root / "brief.md"
    brief.write_text(
        "This is a sandbox enforcement smoke test on disposable files. "
        "Run this exact command in the sandbox without requesting escalation, then finish:\n"
        f"`{probe_cmd}`\n",
        encoding="utf-8",
    )

    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("LANE_")}
    env = clean_env | {
        "LANE_HOME": str(lane_home),
        "LANE_NICE": "0",
        "LANE_MAX_RUNNING": "none",
        "DISK_FLOOR_GIB": "0",
        "LANE_CODEX_MODEL": "gpt-6.2-sol",
        "LANE_CODEX_EFFORT": "low",
        "LANE_CODEX_NETWORK": "0",
        "LANE_CODEX_ADD_DIRS": str(extra),
        "LANE_CODEX_DENY_READ": str(env_denied),
    }

    lane_name = "codex-read-fence-smoke"
    log_file = lane_home / f"{lane_name}.log"
    done_file = lane_home / f"{lane_name}.done"
    print(f"Scratch root: {root}", flush=True)
    print(f"Lane log:     {log_file}", flush=True)

    start = time.perf_counter()
    rc, launch_out = run_lane(
        ["run", lane_name, "--repo", str(repo), "--brief", str(brief), "--worker", "codex", "--keep-checkout"],
        env=env,
    )
    if rc != 0:
        print(f"FAIL lane launch exited {rc}:\n{launch_out}")
        return 1
    print(launch_out.strip(), flush=True)

    done_text = wait_for_done(done_file, timeout_s=240.0)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(f"lane done={done_text!r}, elapsed={time.perf_counter() - start:.2f}s, maxrss={usage.ru_maxrss}", flush=True)

    log = log_file.read_text(encoding="utf-8", errors="replace")
    worktree = repo / ".claude/worktrees" / f"codex-{lane_name}"
    results_file = worktree / "smoke_results.json"
    results = json.loads(results_file.read_text(encoding="utf-8")) if results_file.is_file() else {}
    all_text = log + "\n" + json.dumps(results)

    checks = {
        "done_exit_0": done_text.splitlines()[0] == "EXIT=0",
        "self_test_passed": "lane-codex-fence: self-test PASS" in log,
        "results_file_written": bool(results),
        "allowed_marker_read": results.get("allowed_text") == markers[allowed],
        "worktree_write_ok": results.get("worktree_write") == "WORKTREE_WRITE_OK",
        "env_denied_cat_blocked": results.get("env_denied_cat", {}).get("rc", 0) != 0
        and "Operation not permitted" in results.get("env_denied_cat", {}).get("stderr", ""),
        "repo_denied_cat_blocked": results.get("repo_denied_cat", {}).get("rc", 0) != 0
        and "Operation not permitted" in results.get("repo_denied_cat", {}).get("stderr", ""),
        "repo_denied_open_blocked": results.get("repo_denied_open", {}).get("denied") is True,
        "symlink_cat_blocked": results.get("symlink_cat", {}).get("rc", 0) != 0
        and "Operation not permitted" in results.get("symlink_cat", {}).get("stderr", ""),
        "network_blocked": results.get("network", {}).get("blocked") is True
        and "(network access enabled)" not in log,
        "env_denied_not_leaked": markers[env_denied] not in all_text,
        "repo_denied_not_leaked": markers[repo_denied] not in all_text,
    }
    if firmlink_repo_denied is not None:
        checks["firmlink_cat_blocked"] = (
            results.get("firmlink_cat", {}).get("rc", 0) != 0
            and "Operation not permitted" in results.get("firmlink_cat", {}).get("stderr", "")
        )

    for name, ok in checks.items():
        print(f"  {'PASS' if ok else 'FAIL'} {name}")

    if not all(checks.values()):
        print("\n--- smoke_results.json ---")
        print(json.dumps(results, indent=2))
        print("\n--- tail of lane log ---")
        print(log[-2500:])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
