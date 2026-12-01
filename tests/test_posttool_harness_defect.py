"""Positive and negative controls for hooks/posttool-harness-defect.sh."""
import json
import os
import subprocess
import uuid
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "posttool-harness-defect.sh"


def run(stdout, owner, command="tail land.log"):
    event = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": owner,
             "tool_input": {"command": command}, "tool_response": {"stdout": stdout, "exit_code": 0}}
    env = dict(os.environ, CLAUDE_SESSION_ID=owner)
    out = subprocess.run(["bash", str(HOOK)], input=json.dumps(event), capture_output=True, text=True, env=env, timeout=20)
    assert out.returncode == 0
    return out.stdout.strip()


def test_requeue_line_fires_once(tmp_path):
    owner = f"test-harness-defect-{uuid.uuid4().hex}"
    line = "ratchet: [DEGRADED] workspace failure did not reproduce; batch requeued"
    first = run("PASS [ 0.1s] a\n" + line + "\n", owner)
    assert "Harness defect" in json.loads(first)["hookSpecificOutput"]["additionalContext"]
    assert run(line + "\n", owner) == ""


def test_nextest_flaky_and_timeout_lines_fire(tmp_path):
    for i, line in enumerate(["   FLAKY 2/3 [ 2.1s] arena-server::all malformed::connection_cap",
                              "   TRY 2 FAIL [ 2.1s] arena-server::all malformed::connection_cap",
                              "   TIMEOUT [ 600.0s] arena-env::all mask_dating::a_mages_x"]):
        assert "Harness defect" in run(line + "\n", f"test-harness-defect-{uuid.uuid4().hex}-{i}")


def test_green_output_is_silent(tmp_path):
    green = "\n".join([
        "     Summary [ 21.3s] 6992 tests run: 6992 passed (2 slow), 0 skipped",
        "        PASS [   0.016s] (6768/6992) arena-trace hud_tree::tests::header_failures_refuse",
        "ratchet: outcome wheel-guard-fix3: /x/outcomes/wheel-guard-fix3.json",
        "the retry policy says FLAKY tests are logged",  # prose mention mid-line, not a nextest status
        "- Use the principal check. Silent fallback is forbidden; report `[DEGRADED]`.",  # fired live on CLAUDE.md prose
    ])
    assert run(green, f"test-harness-defect-{uuid.uuid4().hex}") == ""


def test_reading_source_that_quotes_a_requeue_is_silent(tmp_path):
    # Unique text: the hook dedupes per owner, and under pytest the owner can fall back to the shared parent pid.
    line = f"ratchet: workspace failure did not reproduce; batch requeued ({uuid.uuid4().hex})"
    owner = f"test-harness-defect-{uuid.uuid4().hex}"
    assert run(line + "\n", owner, command="sed -n 1,40p hooks/posttool-harness-defect.sh") == ""
    assert "Harness defect" in run(line + "\n", owner + "-log", command="tail -5 /tmp/bgrun/land-batch.log")
