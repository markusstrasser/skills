import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from test_lane_scripts import wait_for_lane_file

BIN = Path(__file__).resolve().parent.parent / "bin"


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    for name in ("GOALS.md", "SEED.md", "DESIGN.md", "PROVIDED.md"):
        (repo / "docs" / name).write_text("Project input\n")
    for args in [("init", "-q"), ("add", "docs"),
                 ("-c", "user.name=Lane Test", "-c", "user.email=lane@example.invalid", "commit", "-qm", "base")]:
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    return repo


@pytest.fixture
def lane(tmp_path):
    home = tmp_path / "lanes"
    env = {key: value for key, value in os.environ.items() if not key.startswith("LANE_")}
    env.update(LANE_HOME=str(home), LANE_NICE="0", LANE_MAX_RUNNING="none", DISK_FLOOR_GIB="0")

    def invoke(*args, **overrides):
        # Match the AGY test harness. Pipes trigger lane's relay, which /dev/fd sandboxing blocks.
        with tempfile.TemporaryFile(mode="w+") as out:
            result = subprocess.run([BIN / "lane", *args], env=env | overrides,
                                    stdout=out, stderr=out, timeout=25, check=False)
            out.seek(0)
            return result.returncode, out.read()

    return invoke, home


@pytest.mark.parametrize("present", [False, True])
def test_cited_path_must_exist_in_checkout(tmp_path, repo, present):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    if present:
        shutil.copytree(repo / "docs", checkout / "docs")
    brief = tmp_path / "brief.md"
    brief.write_text("Overview\nRead (`docs/GOALS.md`), then see [the goals](docs/GOALS.md).\n")
    result = subprocess.run([BIN / "lane-brief-paths", "--repo", repo, "--checkout", checkout, brief],
                            capture_output=True, text=True, check=False)
    assert result.returncode == (0 if present else 3), result.stderr
    assert result.stdout.splitlines() == [
        *([] if present else [f"MISSING docs/GOALS.md  (cited at {brief}:2)"]),
        f"lane-brief-paths: 1 candidate paths, {0 if present else 1} missing, 1 files scanned",
    ]


def test_outputs_globs_placeholders_urls_and_absolute_paths(tmp_path, repo):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    brief = tmp_path / "brief.md"
    brief.write_text(
        "Write output/new.md. Ignore docs/*.md docs/GOALS.md* docs/[GS]*.md docs/<name>.md\n"
        "<docs/GOALS.md> docs/{GOALS,SEED}.md $ROOT/docs/GOALS.md $(docs/GOALS.md)\n"
        "https://example.com/(docs/GOALS.md) https://example.com/'docs/GOALS.md\n"
        "file:///docs/GOALS.md /docs/GOALS.md\n"
    )
    result = subprocess.run([BIN / "lane-brief-paths", "--repo", repo, "--checkout", checkout, brief],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "lane-brief-paths: 1 candidate paths, 0 missing, 1 files scanned\n"


def test_lane_refuses_before_worker_launch_and_warn_allows_it(tmp_path, repo, lane):
    # The same clone-and-seed hook and fake worker as the shell suite, with docs filtered out.
    hook = tmp_path / "checkout-hook"
    hook.write_text('''#!/bin/bash
set -eu
[ -z "${LANE_TEST_HOOK_REFUSAL:-}" ] || exit 17
[ "$1" != --verify ] || exit 0
git clone -q --no-local --no-checkout "$LANE_REPO" "$1"
git -C "$1" checkout -q --detach "$2"
rm -r "$1/docs"
git -C "$1" apply "$LANE_SEED_PATCH"
while IFS= read -r seed; do cp "$seed" "$1/"; done <<<"$LANE_SEED_FILES"
''')
    hook.chmod(0o755)
    subprocess.run(["git", "-C", repo, "config", "lane.checkout", hook], check=True)
    brief, seed = tmp_path / "brief.md", tmp_path / "seed.md"
    brief.write_text("Read docs/GOALS.md and docs/PROVIDED.md.\n")
    seed.write_text("Read docs/SEED.md.\n")
    (tmp_path / "added note.md").write_text("Read docs/DESIGN.md.\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/PROVIDED.md").write_text("Restored input\n")
    patch = tmp_path / "seed.patch"
    with patch.open("w") as out:
        for path in ("added note.md", "docs/PROVIDED.md"):
            result = subprocess.run(
                ["git", "diff", "--no-index", "--no-ext-diff", "--no-color", "--default-prefix", "--", "/dev/null", path],
                cwd=tmp_path, stdout=out, check=False,
            )
            assert result.returncode == 1

    invoke, home = lane
    args = ["--repo", repo, "--brief", brief, "--worker", "fake", "--keep-checkout",
            "--seed-file", seed, "--seed-patch", patch]
    code, output = invoke("run", "refused", *args)
    assert code == 2, output
    assert f"MISSING docs/GOALS.md  (cited at {brief}:1)" in output
    assert f"MISSING docs/SEED.md  (cited at {seed}:1)" in output
    added_note = (home / "checkouts/refused/added note.md").resolve()
    assert f"MISSING docs/DESIGN.md  (cited at {added_note}:1)" in output
    assert "MISSING docs/PROVIDED.md" not in output
    marker = home / "refused.done"
    assert marker.is_file(), "preflight refusal left no done marker for a waiter"
    assert marker.read_text().splitlines()[0] == "EXIT=2"
    assert f"MISSING docs/GOALS.md  (cited at {brief}:1)" in marker.read_text()
    code, output = invoke("state", "refused")
    assert code == 0 and json.loads(output)["state"] == "DONE:2", output
    for suffix in ("supervisor", "log"):
        assert not (home / f"refused.{suffix}").exists()

    code, output = invoke("run", "warned", *args, LANE_BRIEF_PATHS="warn")
    assert code == 0, output
    assert "warning: cited repo paths" in output and "MISSING docs/GOALS.md" in output
    assert wait_for_lane_file(home / "warned.done") == "EXIT=0"
    assert "hi" in (home / "warned.log").read_text().splitlines()

    note = tmp_path / "resume.md"
    note.write_text("Continue with docs/GOALS.md.\n")
    code, output = invoke("resume", "warned", "--note", note, LANE_BRIEF_PATHS="1")
    assert code == 2 and "MISSING docs/GOALS.md" in output, output
    assert list(home.glob("warned.resume-note*.md")) == [home / "warned.resume-note.md"]
    # A refused resume keeps the finished run's marker: an EXIT=2 over it made the next --no-note resume re-send the note.
    assert (home / "warned.done").read_text().splitlines() == ["EXIT=0"]

    code, output = invoke("resume", "warned", "--note", note, LANE_BRIEF_PATHS="warn")
    assert code == 0 and "warning: cited repo paths" in output, output
    assert wait_for_lane_file(home / "warned.done") == "EXIT=0"
    assert note.read_text().strip() in (home / "warned.log").read_text()

    code, output = invoke("resume", "refused", "--no-note")
    assert code == 2 and "MISSING docs/GOALS.md" in output, output
    brief.write_text("Read docs/PROVIDED.md.\n")
    code, output = invoke("resume", "refused", "--no-note")
    assert code == 0, output
    assert wait_for_lane_file(marker) == "EXIT=0"

    code, output = invoke("run", "hook-refusal", *args, LANE_TEST_HOOK_REFUSAL="1")
    reason = f"checkout hook {hook} failed (rc=17)"
    assert code == 2 and reason in output, output
    assert (home / "hook-refusal.done").read_text().startswith(f"EXIT=2\nlane: {reason}")

    code, output = invoke("resume", "refused", "--no-note", LANE_TEST_HOOK_REFUSAL="1")
    reason = f"checkout hook {hook} refused to resume"
    assert code == 2 and reason in output, output
    assert marker.read_text() == "EXIT=0\n"


@pytest.mark.parametrize(("worker", "env", "reason"), [
    ("fake", {"LANE_MAX_RUNNING": "many"}, "lane.maxRunning must be a whole number or none, not many"),
    ("fake", {"LANE_MAX_RUNNING": "0", "LANE_SLOT_POLL_S": "bad"}, "LANE_SLOT_POLL_S must be a whole number"),
    ("codex", {"CODEX_API_KEY": "test-key", "LANE_CODEX_API_DAILY_USD": "bad"},
     "LANE_CODEX_API_DAILY_USD must be a dollar amount: bad"),
])
def test_refusals_before_checkout_write_marker(tmp_path, repo, lane, worker, env, reason):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md.\n")
    code, output = invoke("run", "refused", "--repo", repo, "--brief", brief, "--worker", worker, **env)
    assert code == 2 and reason in output, output
    assert (home / "refused.done").read_text().startswith(f"EXIT=2\nlane: {reason}")
    assert not (home / "refused.json").exists()
    code, output = invoke("state", "refused")
    assert code == 0 and json.loads(output)["state"] == "DONE:2", output


def test_refused_resume_leaves_live_workers_marker_to_the_worker(tmp_path, repo, lane):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md.\n")
    note = tmp_path / "resume.md"
    (repo / "docs/LIVE_ONLY.md").write_text("Untracked input\n")
    note.write_text("Read docs/LIVE_ONLY.md.\n")
    release = tmp_path / "release"
    marker = home / "live.done"
    code, output = invoke("run", "live", "--repo", repo, "--brief", brief, "--worker", "fake", "--keep-checkout",
                          LANE_FAKE_HOLD=str(release))
    try:
        assert code == 0, output
        code, output = invoke("resume", "live", "--note", note)
        assert code == 2 and "MISSING docs/LIVE_ONLY.md" in output, output
        assert not marker.exists()
    finally:
        release.touch()
    assert wait_for_lane_file(marker) == "EXIT=0"


def start_done_waiter(marker):
    """The waiter callers arm on a launch: a poll on <name>.done, as a Monitor until-loop or bgrun watch does."""
    return subprocess.Popen(["bash", "-c", 'until [ -f "$1" ]; do sleep 0.05; done', "waiter", marker])


def assert_refused_to_waiters(invoke, home, name, waiter, reason):
    marker = home / f"{name}.done"
    assert marker.read_text().startswith(f"EXIT=2\nlane: {reason}"), "a refused launch left no EXIT=2 marker"
    assert waiter.wait(timeout=10) == 0, "the done-file wait did not return"
    code, output = invoke("state", name)
    assert code == 0 and json.loads(output)["state"] == "DONE:2", output
    assert not list(home.glob(".launch-*.lock")) and not list(home.glob(".slot-*.lock"))


# Each refusal came before lane claimed the name and left no marker: `unknown run option: --worktree` behind
# bgrun --launchd hung its waiter on 2026-12-09, after the claimed-launch refusals were fixed.
@pytest.mark.parametrize("case", ["cited-path", "unknown-option", "missing-brief", "not-a-repo"])
def test_run_refusals_write_marker_and_release_waiters(tmp_path, repo, lane, case):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md and docs/UNTRACKED.md.\n")
    (repo / "docs/UNTRACKED.md").write_text("Only in the main checkout\n")
    args = ["--repo", repo, "--brief", brief, "--worker", "fake"]
    reason = {
        "cited-path": "cited repo paths are missing from",
        "unknown-option": "unknown run option: --worktree",
        "missing-brief": f"brief does not exist: {tmp_path / 'absent.md'}",
        "not-a-repo": f"not a git repository: {tmp_path}",
    }[case]
    if case == "unknown-option":
        args.append("--worktree")
    elif case == "missing-brief":
        args[3] = tmp_path / "absent.md"
    elif case == "not-a-repo":
        args[1] = tmp_path
    waiter = start_done_waiter(home / "refused.done")
    try:
        code, output = invoke("run", "refused", *args)
        assert code == 2 and reason in output, output
        if case == "cited-path":
            assert f"MISSING docs/UNTRACKED.md  (cited at {brief}:1)" in output
        assert_refused_to_waiters(invoke, home, "refused", waiter, reason)
    finally:
        waiter.kill()


def test_resume_refusal_before_its_options_write_marker(tmp_path, repo, lane):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md.\n")
    code, output = invoke("run", "stopped", "--repo", repo, "--brief", brief, "--worker", "fake", "--keep-checkout",
                          LANE_FAKE_HOLD=str(tmp_path / "never"))
    assert code == 0, output
    code, output = invoke("stop", "stopped")
    assert code == 0 and not (home / "stopped.done").exists(), output
    waiter = start_done_waiter(home / "stopped.done")
    try:
        code, output = invoke("resume", "stopped", "--note", tmp_path / "absent.md")
        reason = f"resume note does not exist: {tmp_path / 'absent.md'}"
        assert code == 2 and reason in output, output
        assert_refused_to_waiters(invoke, home, "stopped", waiter, reason)
    finally:
        waiter.kill()


def test_launch_killed_in_slot_wait_writes_marker(tmp_path, repo, lane):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md.\n")
    env = {key: value for key, value in os.environ.items() if not key.startswith("LANE_")}
    env.update(LANE_HOME=str(home), LANE_NICE="0", LANE_MAX_RUNNING="0", LANE_SLOT_POLL_S="1", DISK_FLOOR_GIB="0")
    waiter = start_done_waiter(home / "held.done")
    with tempfile.TemporaryFile(mode="w+") as out:
        launch = subprocess.Popen([BIN / "lane", "run", "held", "--repo", repo, "--brief", brief, "--worker", "fake"],
                                  env=env, stdout=out, stderr=out)
        try:
            deadline = time.monotonic() + 15
            while True:
                out.seek(0)
                text = out.read()
                if "holds new lanes (lane.maxRunning 0); held waits" in text:
                    break
                assert launch.poll() is None and time.monotonic() < deadline, text
                time.sleep(0.05)
            launch.send_signal(signal.SIGTERM)
            launch.wait(timeout=10)
            assert_refused_to_waiters(invoke, home, "held", waiter, "stopped by a signal before the worker started")
        finally:
            launch.kill()
            waiter.kill()


def test_refusals_while_the_name_is_held_leave_its_marker_alone(tmp_path, repo, lane):
    invoke, home = lane
    brief = tmp_path / "brief.md"
    brief.write_text("Read docs/GOALS.md.\n")
    release = tmp_path / "release"
    args = ["--repo", repo, "--brief", brief, "--worker", "fake"]
    code, output = invoke("run", "live", *args, "--keep-checkout", LANE_FAKE_HOLD=str(release))
    try:
        assert code == 0, output
        for refused in (["run", "live", *args], ["run", "live", "--worktree"],
                        ["resume", "live", "--note", tmp_path / "absent.md"]):
            code, output = invoke(*refused)
            assert code == 2, output
            assert not (home / "live.done").exists(), f"{refused[0]} wrote EXIT=2 over a running lane: {output}"
            code, state = invoke("state", "live")
            assert json.loads(state)["state"] == "RUNNING", state
    finally:
        release.touch()
    assert wait_for_lane_file(home / "live.done") == "EXIT=0"
    # Another launch of the name holds its lock and writes the marker itself.
    (home / ".launch-locked.lock").mkdir()
    (home / ".launch-locked.lock/pid").write_text(f"{os.getpid()}\n")
    for refused in (["run", "locked", *args], ["run", "locked", "--worktree"]):
        code, output = invoke(*refused)
        assert code == 2, output
        assert not (home / "locked.done").exists(), f"a launch wrote EXIT=2 under another's lock: {output}"
    assert "another launch of locked holds" in invoke("run", "locked", *args)[1]
