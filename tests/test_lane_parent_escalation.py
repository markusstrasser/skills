"""A claude lane's prompt names its parent session for llmx send escalation.

On 2026-12-03 a prompt-mode worker's SendMessage to its bypass-mode parent was held
for 35 minutes. build_prompt now writes the parent's session id into the prompt at
launch, because the worker env strips it.
"""
import os
import re
import subprocess
from pathlib import Path

LANE = Path(__file__).resolve().parent.parent / "bin" / "lane"


def build_prompt(tmp_path, worker, **env_overrides):
    text = LANE.read_text()
    func = re.search(r"^build_prompt\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)
    (tmp_path / "bp.sh").write_text(func)
    brief = tmp_path / "brief.txt"
    brief.write_text("Do the thing.\n")
    env = {k: v for k, v in os.environ.items()
           if k not in ("CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "LANE_PARENT_SESSION")}
    env.update(env_overrides)
    out = subprocess.run(["bash", "-c", f'source "{tmp_path}/bp.sh"; build_prompt {worker} "{brief}" ""'],
                         env=env, capture_output=True, text=True, check=True)
    return out.stdout


def test_claude_lane_names_parent(tmp_path):
    prompt = build_prompt(tmp_path, "claude", CLAUDE_CODE_SESSION_ID="24d117bd-baec-473c-9814-9b96e3aac882")
    assert "llmx send 24d117bd --mode auto" in prompt


def test_explicit_parent_wins(tmp_path):
    prompt = build_prompt(tmp_path, "claude", CLAUDE_CODE_SESSION_ID="aaaaaaaa-1", LANE_PARENT_SESSION="bbbbbbbb")
    assert "llmx send bbbbbbbb --mode auto" in prompt


def test_no_parent_no_footer(tmp_path):
    assert build_prompt(tmp_path, "claude") == "Do the thing."


def test_codex_lane_has_no_footer(tmp_path):
    prompt = build_prompt(tmp_path, "codex", CLAUDE_CODE_SESSION_ID="24d117bd-x")
    assert "llmx send" not in prompt
