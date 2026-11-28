"""Tests for the lean pretool-subagent-gate.sh checks (Check 13, MODEL-GUARD, BACKGROUND-GUARD)."""

import glob
import json
import os
import subprocess
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parent / "pretool-subagent-gate.sh"


@pytest.fixture(autouse=True)
def own_gate_state():
    yield
    for path in glob.glob(f"/tmp/claude-*-{os.getpid()}"):
        os.unlink(path)


def gate(prompt, stype="researcher", description="Read one paper", cwd=None):
    envelope = {
        "tool_name": "Agent",
        "session_id": "s",
        "tool_input": {"description": description, "subagent_type": stype, "prompt": prompt, "model": "opus"},
    }
    env = dict(os.environ, HOOK_TRIGGER_LOG=os.devnull, SUBAGENT_MEMORY_BLOCK_MB="0", SUBAGENT_MEMORY_WARN_MB="0")
    proc = subprocess.run(["bash", str(GATE)], input=json.dumps(envelope), capture_output=True, text=True, env=env, cwd=cwd)
    if proc.returncode == 2:
        pytest.skip(f"machine-state block, not under test: {proc.stdout[:80]}")
    assert proc.returncode == 0, proc.stderr
    if not proc.stdout.strip():
        return "", ""
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    injected = out.get("updatedInput", {}).get("prompt", prompt)[len(prompt):]
    return out.get("additionalContext", ""), injected


def gate_output(tool_input, cwd=None):
    envelope = {"tool_name": "Agent", "session_id": "s", "tool_input": tool_input}
    env = dict(os.environ, HOOK_TRIGGER_LOG=os.devnull, SUBAGENT_MEMORY_BLOCK_MB="0", SUBAGENT_MEMORY_WARN_MB="0")
    proc = subprocess.run(["bash", str(GATE)], input=json.dumps(envelope), capture_output=True, text=True, env=env, cwd=cwd)
    if proc.returncode == 2:
        pytest.skip(f"machine-state block, not under test: {proc.stdout[:80]}")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}


def test_normal_dispatch_does_not_mutate_prompt():
    advisory, injected = gate("Inspect scripts/foo.py and summarize the bug.", stype="general-purpose", description="Inspect foo")
    assert advisory == ""
    assert injected == ""


def test_a_refused_report_basename_is_named(tmp_path):
    brief = tmp_path / "BRIEF.md"
    brief.write_text("Write FC/claude/out_NN.jsonl, then write FC/claude/summary_NN.md with the verdict.\n")
    context, _ = gate(
        f"Read {brief} and follow it; write your results to the files it names.",
        stype="general-purpose",
        description="Fact-check batch",
    )
    assert "BLOCKED FILENAME: 'summary_NN.md'" in context


def test_an_ordinary_result_name_is_not_flagged():
    context, _ = gate(
        "Write your result to out/result_01.md, first line **Verdict:**, then reply with its path.",
        stype="general-purpose",
        description="Fact-check batch",
    )
    assert "BLOCKED FILENAME" not in context


LANE_CHILD = {
    "description": "Measure SR baselines",
    "subagent_type": "general-purpose",
    "model": "opus",
    "prompt": "Run the probe, write results to out/result_01.md, first line **Verdict:**.",
}


@pytest.mark.parametrize("value, expected", [("true", True), ("True", True), ("false", False)])
def test_a_string_background_flag_becomes_the_boolean_it_names(value, expected):
    out = gate_output(dict(LANE_CHILD, run_in_background=value))
    assert out["updatedInput"]["run_in_background"] is expected
    assert "BACKGROUND-GUARD" in out["additionalContext"]


def test_a_boolean_background_flag_is_left_alone():
    out = gate_output(dict(LANE_CHILD, run_in_background=True))
    assert out.get("updatedInput", {}).get("run_in_background", True) is True
    assert "BACKGROUND-GUARD" not in out.get("additionalContext", "")


UNPINNED_CHILD = {key: value for key, value in LANE_CHILD.items() if key != "model"}


def test_an_agent_definition_model_pin_is_not_overridden(tmp_path):
    agents = tmp_path / ".claude/agents"
    agents.mkdir(parents=True)
    (agents / "pinned-check.md").write_text("---\nname: pinned-check\nmodel: fable\neffort: low\n---\n\nBody.\n")
    out = gate_output(dict(UNPINNED_CHILD, subagent_type="pinned-check"), cwd=tmp_path)
    assert "model" not in out.get("updatedInput", {})
    assert "MODEL-GUARD" not in out.get("additionalContext", "")


@pytest.mark.parametrize("definition", [None, "---\nname: plain\n---\n\nmodel: fable is only body text.\n"])
def test_a_dispatch_with_no_model_pin_still_gets_opus(tmp_path, definition):
    if definition is not None:
        agents = tmp_path / ".claude/agents"
        agents.mkdir(parents=True)
        (agents / "plain.md").write_text(definition)
    out = gate_output(dict(UNPINNED_CHILD, subagent_type="plain"), cwd=tmp_path)
    assert out["updatedInput"]["model"] == "opus"
    assert "MODEL-GUARD" in out["additionalContext"]
