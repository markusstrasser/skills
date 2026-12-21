"""A skill must not change the effort of the session that opens it.

`effort:` in SKILL.md frontmatter overrides the session effort for the rest of the turn
(code.claude.com/docs/en/skills). Commit f2ad6bf (2026-03-23) added it to 22 skills to save
cost; by 2026-12-21 /overnight started unattended work at medium, and /model-guide dropped
the task that consulted it to low. The ten skills on `high` lowered an xhigh session, so the
field is refused at every level. A forked skill sets only its own subagent's effort.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def forced_effort(text: str) -> str | None:
    """The effort this SKILL.md would force on its caller, if any."""
    match = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    if match is None:
        return None
    header = match.group(1)
    if re.search(r"(?m)^context:\s*fork\b", header):
        return None
    found = re.search(r"(?m)^effort:\s*[\"']?(\w+)", header)
    return found.group(1) if found else None


def test_detects_a_forced_effort():
    assert forced_effort("---\nname: x\neffort: medium\n---\nbody") == "medium"
    assert forced_effort("---\nname: x\neffort: 'low'  # cheap\n---\n") == "low"
    assert forced_effort("---\nname: x\neffort: high\n---\n") == "high"
    assert forced_effort("---\nname: x\n---\neffort: low\n") is None
    assert forced_effort("---\nname: x\ncontext: fork\neffort: low\n---\n") is None


def test_no_skill_forces_the_session_effort():
    skills = sorted(ROOT.glob("*/SKILL.md"))
    assert skills
    forced = {path.parent.name: forced_effort(path.read_text()) for path in skills}
    assert {name: effort for name, effort in forced.items() if effort} == {}
