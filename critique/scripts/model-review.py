#!/usr/bin/env python3
"""Model-review dispatch — context assembly + parallel llmx dispatch + output collection.

Replaces the 10-tool-call manual ceremony in the model-review skill with one script call.
Agent provides context + topic + question; script handles plumbing; agent reads outputs.

Usage:
    # Standard review (2 queries: arch + formal)
    model-review.py --context plan.md --topic "hook architecture" --question "Review for gaps"

    # Deep review (4 queries: arch + formal + domain + mechanical)
    model-review.py --context plan.md --topic "classification logic" --axes arch,formal,domain,mechanical --question "Review this"

    # With project dir for goals/governance doc discovery (docs/GOALS.md)
    model-review.py --context plan.md --topic "data wiring" --project ~/Projects/intel --question "Review this plan"

    # Default: premise scout (codex exec, read-only repo sandbox) then standard axes
    model-review.py --context plan.md --topic "gateway outbox" --fork "callers exist" --axes standard --question "Review"
"""

from __future__ import annotations

import argparse
import dataclasses
import fnmatch
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _reexec_under_llmx_python_if_needed() -> None:
    # `uv run python3 model-review.py` inherits the caller project's venv Python.
    # If that Python can't import llmx (typical: 3.12 caller vs 3.13 tool install),
    # _bootstrap_llmx() later raises ImportError and the user has to restart by
    # hand. Re-exec transparently under the llmx tool's own Python instead.
    try:
        import llmx  # type: ignore  # noqa: F401

        return
    except ImportError:
        pass
    llmx_py = Path.home() / ".local/share/uv/tools/llmx/bin/python3"
    if not llmx_py.exists():
        return
    try:
        # Distinct uv environments can symlink their interpreters to the same
        # executable while loading different packages. Only the prefix identifies
        # the active tool environment and protects against an exec loop.
        if Path(sys.prefix).resolve() == llmx_py.parent.parent.resolve():
            return
    except OSError:
        return
    os.execv(str(llmx_py), [str(llmx_py), str(Path(__file__).resolve()), *sys.argv[1:]])


# Re-exec only when invoked as a script — not on import/exec_module (tests, resolve_axes
# probes). Otherwise unittest argv or a synthetic --context poisons sys.argv and runs dispatch.
if __name__ == "__main__":
    _reexec_under_llmx_python_if_needed()

import shared.llm_dispatch as dispatch_core
from shared.context_budget import enforce_budget
from shared.context_packet import (
    BudgetPolicy,
    ContextPacket,
    FileBlock,
    PacketSection,
    TextBlock,
)
from shared.context_preamble import build_review_preamble_blocks, find_governance
from shared.context_renderers import write_packet_artifact
from shared.file_specs import parse_file_spec, read_file_excerpt
from shared.finding_keys import normalize_finding_keys

# --- Structured output schema (both models return this) ---

FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": [
                            "bug",
                            "logic",
                            "architecture",
                            "missing",
                            "performance",
                            "security",
                            "style",
                            "principles",
                        ],
                    },
                    "severity": {
                        "type": "string",
                        "enum": ["critical", "high", "medium", "low"],
                    },
                    "title": {"type": "string", "description": "One-line summary"},
                    "description": {
                        "type": "string",
                        "description": "Detailed explanation with evidence",
                    },
                    "file": {
                        "type": "string",
                        "description": "File path if cited, empty if architectural",
                    },
                    "line": {
                        "type": "integer",
                        "description": "Line number if cited, 0 if N/A",
                    },
                    "fix": {
                        "type": "string",
                        "description": "Proposed fix, empty if unclear",
                    },
                    "confidence": {
                        "type": "number",
                        "description": "0.0-1.0 confidence in this finding",
                    },
                },
                "required": [
                    "category",
                    "severity",
                    "title",
                    "description",
                    "file",
                    "line",
                    "fix",
                    "confidence",
                ],
            },
        },
    },
    "required": ["findings"],
}

# --- Axis definitions: model + prompt + api kwargs ---

AXES = {
    "arch": {
        "label": "Gemini A (full review — structure + correctness)",
        "profile": "deep_review",
        "prompt": """\
<system>
Full adversarial review of THIS subpart. Cover architecture AND bugs — not one or the other.
Lens A: structural soundness, coupling, migration posture, what holds up vs what doesn't.
Also flag confirmed/likely bugs and silent-failure paths. It is {date}. Budget: ~1200 words.
</system>

{question}

RESPOND WITH EXACTLY THESE SECTIONS:

## 1. Strengths and Weaknesses (structure + correctness)
What holds up and what doesn't. Reference actual code. Include bugs, not just design.

## 2. Better Approaches
Agree (refine) / Disagree (alternative) / Upgrade per recommendation.

## 3. Top 5 Priorities
Ranked with testable verification criteria.

## 4. Goals & Principles Alignment
{principles_instruction}

## 5. Blind Spots In My Own Analysis

## 6. Coverage & assumptions checklist
What was missed? Cross-file drift? Unverified premises (callers exist? join keys on both sides?)?

## 7. Contracts & interfaces (structure view)
API/schema drift, unnamed compatibility boundaries, migration posture.

## 8. Structural assumptions
Load-bearing premises the design depends on. One per line, each starting with "- ".
Examples: callers exist, join keys on both sides, ordering guarantees, schema matches reality.""",
    },
    "gaps": {
        "label": "Gemini B (full review — coverage + assumptions)",
        "profile": "deep_review",
        "prompt": """\
<system>
Second Gemini pass — SAME full mandate (architecture + bugs), different lens.
Lens B: what was missed, cross-file drift, unverified premises. Do NOT only list gaps —
also judge whether the design is sound. It is {date}. Budget: ~1200 words.
</system>

{question}

RESPOND WITH EXACTLY THESE SECTIONS:

## 1. What Was Missed (including bugs the first pass might skip)
Files, line ranges, wiring gaps, logic holes.

## 2. Cross-File Inconsistencies
Same problem solved differently; drift between siblings.

## 3. Unverified Assumptions
Callers exist? Join keys on both sides? Schema matches reality?

## 4. Goals & Principles Alignment
{principles_instruction}

## 5. Blind Spots In My Own Analysis

## 6. Structural assumptions
Load-bearing premises the design depends on. One per line, each starting with "- ".""",
    },
    "correctness": {
        "label": "GPT-6.3 Astra medium A (full review — bugs + structure)",
        "profile": "gpt_general",
        "prompt": """\
<system>
Full adversarial review of THIS subpart. GPT-6.3 Astra medium effort.
Lens A: bugs, boundaries, silent failures — AND whether the architecture supports correctness.
Budget: ~1200 words.
</system>

{question}

RESPOND WITH EXACTLY:

## 1. Confirmed or Likely Bugs
file:line | severity | claim | evidence

## 2. Structural Risks to Correctness
Design choices that will breed bugs even if no bug exists yet.

## 3. Boundary / Error-Path Gaps
Unchecked return codes, fail-open paths, missing guards.

## 4. Goals & Principles Alignment
{principles_instruction}

## 5. Where I'm Likely Wrong

## 6. Contract & migration completeness (mechanism view)
Interface breaks, dual paths, orphaned consumers, fail-open error semantics.""",
    },
    "contracts": {
        "label": "GPT-6.3 Astra medium B (full review — migration + interfaces)",
        "profile": "gpt_general",
        "prompt": """\
<system>
Second GPT pass — SAME full mandate (bugs + architecture), different lens.
Lens B: interfaces, contracts, migration completeness — but still flag real bugs you see.
Do NOT defer bugs to the other GPT pass. GPT-6.3 Astra medium. Budget: ~1200 words.
</system>

{question}

RESPOND WITH EXACTLY:

## 1. Interface / Contract Breaks
API shape, schema drift, caller obligations.

## 2. Bugs Visible Through a Contract Lens
Integration failures, type mismatches, error-semantics holes.

## 3. Migration & Deletion Completeness
Dual paths, orphaned consumers, unnamed removal conditions.

## 4. Goals & Principles Alignment
{principles_instruction}

## 5. Where I'm Likely Wrong""",
    },
    "formal": {
        "label": "GPT-6.3 Astra high (quantitative/formal — opt-in)",
        "profile": "formal_review",
        "prompt": """\
<system>
You are performing QUANTITATIVE and FORMAL analysis. Other reviewers handle qualitative pattern review. Focus on what they can't do well. Be precise. Show your reasoning. No hand-waving.
Use ONLY when the subpart involves math, proofs, Bayes/stats, or formal invariants. GPT-6.3 Astra at HIGH effort.
Budget: ~1500 words. Tables over prose. Source-grade claims.
</system>

{question}

RESPOND WITH EXACTLY:

## 1. Logical Inconsistencies
Formal contradictions, unstated assumptions, invalid inferences. If math is involved, verify it.

## 2. Cost-Benefit Analysis
For each proposed change: expected impact, maintenance burden, composability, risk. Rank by value adjusted for ongoing cost. Creation effort is irrelevant (agents build everything). Only ongoing drag matters: maintenance, supervision, complexity budget.

## 3. Testable Predictions
Convert vague claims into falsifiable predictions with success criteria. If a claim can't be made testable, flag it.

## 4. Goals & Principles Alignment (Quantified)
{principles_instruction}

## 5. My Top 5 Recommendations (different from the originals)
Ranked by measurable impact. Each must have: (a) what, (b) why with quantitative justification, (c) how to verify with specific metrics.

## 6. Where I'm Likely Wrong
What am I (GPT-6.3 Astra) probably getting wrong? Known biases to flag: overconfidence in fabricated specifics, overcautious scope-limiting, production-grade recommendations for personal projects.""",
    },
    "domain": {
        "label": "Gemini (domain correctness)",
        "profile": "deep_review",
        "prompt": """\
<system>
You are verifying DOMAIN-SPECIFIC CLAIMS in this plan. Other reviewers handle architecture and formal logic.
Focus exclusively on: are the domain facts correct? Are citations real? Are API endpoints, database schemas,
biological claims, financial numbers accurate? Check every specific claim against your knowledge.
Budget: ~1500 words. Flat list of claims with verdict (CORRECT / WRONG / UNVERIFIABLE).
</system>

{question}

For each domain-specific claim in the reviewed material:
1. State the claim
2. Verdict: CORRECT / WRONG / UNVERIFIABLE
3. If WRONG: what's actually true
4. If UNVERIFIABLE: what would you need to check

Flag any URLs, API endpoints, or version numbers that should be probed before implementation.""",
    },
    "mechanical": {
        "label": "GPT-6.3 Astra (mechanical audit)",
        "profile": "mechanical_review",
        "prompt": """\
<system>
Mechanical audit only. No analysis, no recommendations. Fast and precise.
</system>

Find in the reviewed material:
- Stale references (wrong versions, deprecated APIs, broken links)
- Inconsistent naming (model names, paths, conventions that don't match)
- Missing cross-references between related documents
- Duplicated content
- Paths or file references that look wrong
Output as a flat numbered list. One issue per line.""",
    },
    "alternatives": {
        "label": "Gemini (alternative approaches)",
        "profile": "deep_review",
        "prompt": """\
<system>
You are generating ALTERNATIVE APPROACHES to the proposed plan. Other reviewers check correctness.
Your job: what ELSE could be done? Different mechanisms, not variations.
Budget: ~1500 words.
</system>

{question}

Generate 3-5 genuinely different approaches to the same problem. For each:
1. Core mechanism (how it works differently)
2. What it's better at than the proposed approach
3. What it's worse at
4. Maintenance burden and complexity cost (not implementation effort — agents build everything)

Do NOT critique the existing plan — generate alternatives. Different mechanisms, not tweaks.""",
    },
    "claude": {
        "label": "Claude Opus 5.6 (third-family adversarial)",
        "profile": "claude_review",
        "prompt": """\
<system>
You are reviewing as an independent third cosigner from a different model family than the other reviewers (Gemini, GPT). Your value is a distinct failure-mode profile — find what they would miss, not what they'd agree on. Be concrete, reference specific code/config/claims. No platitudes. It is {date}.
Budget: ~2000 words. Dense tables and lists over prose.
</system>

{question}

RESPOND WITH EXACTLY THESE SECTIONS:

## 1. Strengths and Weaknesses
What holds up, what doesn't. Reference actual code/config. Be specific about both errors and what's correct.

## 2. What Was Missed
Patterns, problems, or opportunities not identified. Cite files, line ranges, gaps.

## 3. Better Approaches
For each: Agree (with refinements), Disagree (with alternative), or Upgrade (better version).

## 4. What I'd Prioritize Differently
Ranked list of the 5 most impactful changes, each with a testable verification criterion.

## 5. Goals & Principles Alignment
{principles_instruction}

## 6. Blind Spots In My Own Analysis
What am I (Claude) likely getting wrong? Where should you distrust my assessment?""",
    },
    "glm": {
        "label": "Z.ai GLM-5.2 (fourth-lineage adversarial)",
        "profile": "glm_review",
        "prompt": """\
<system>
You are reviewing as an independent cosigner from Z.ai's GLM-5.2 — a genuinely different training lab (Zhipu/Z.ai) than the other reviewers (Gemini/Google, GPT/OpenAI, Claude/Anthropic). Your value is a distinct failure-mode profile: find what they would miss, not what they'd agree on. Be concrete, reference specific code/config/claims. No platitudes. COMMIT to verdicts — when you flag a mechanism as a bug, state plainly that it IS a bug; do not hedge it behind "if you meant X". It is {date}.
Budget: ~2000 words. Dense tables and lists over prose.
</system>

{question}

RESPOND WITH EXACTLY THESE SECTIONS:

## 1. Strengths and Weaknesses
What holds up, what doesn't. Reference actual code/config. Be specific about both errors and what's correct.

## 2. What Was Missed
Patterns, problems, or opportunities not identified. Cite files, line ranges, gaps.

## 3. Better Approaches
For each: Agree (with refinements), Disagree (with alternative), or Upgrade (better version).

## 4. What I'd Prioritize Differently
Ranked list of the 5 most impactful changes, each with a testable verification criterion.

## 5. Goals & Principles Alignment
{principles_instruction}

## 6. Blind Spots In My Own Analysis
Where should you distrust my assessment?""",
    },
    "grok": {
        # Repo-grounded: dispatch through cursor-agent --workspace=project, not
        # llmx's neutral packet-only Cursor cwd. Preflight binds this axis to the
        # exact live registry slug and proves a read-only repo canary first.
        "label": "Grok 4.6 (repo-grounded Cursor agent)",
        "profile": "grok_review",
        "repo_workspace": True,
        "prompt": """\
<system>
You are reviewing as an independent cosigner — SpaceXAI Grok 4.6 — with READ-ONLY access to the real repo workspace (not just the design packet). Your job is to FALSIFY premises and find what packet-only reviewers miss: dead callers, missing join keys, already-shipped helpers, wrong paths. Be concrete. Cite file:line from tools, not from memory. COMMIT to verdicts. It is {date}.
Budget: ~2000 words. Dense tables and lists over prose.
FIRST: use Read/Grep (or equivalent) on cited paths before judging the design. Do not invent file contents.
</system>

{question}

RESPOND WITH EXACTLY THESE SECTIONS:

## 1. Premises checked against the repo
For each load-bearing claim in the packet: verified / falsified / unverified — with the tool evidence (path + what you saw).

## 2. Strengths and Weaknesses
What holds up and what doesn't. Reference actual code/config from the workspace.

## 3. What Was Missed
Dead dispatch sites, missing callers, join-key gaps, already-existing helpers the plan reinvents.

## 4. Better Approaches
Agree (refine) / Disagree (alternative) / Upgrade — only after premises are checked.

## 5. Top 5 Priorities
Ranked with testable verification criteria (commands or file:line checks).

## 6. Goals & Principles Alignment
{principles_instruction}

## 7. Blind Spots In My Own Analysis
Where should you distrust this assessment?""",
    },
}

# 2×2 cell metadata: family × lens (inspectable in coverage.json).
AXIS_CELLS: dict[str, dict[str, str]] = {
    "arch": {"family": "gemini", "lens": "structure", "cell": "S_G"},
    "gaps": {"family": "gemini", "lens": "mechanism", "cell": "M_G"},
    "correctness": {"family": "gpt", "lens": "mechanism", "cell": "M_P"},
    "contracts": {"family": "gpt", "lens": "structure", "cell": "S_P"},
}

STRUCTURAL_ASSUMPTIONS_HEADER = re.compile(
    r"^#{2,3}\s*(?:\d+\.\s*)?Structural\s+[Aa]ssumptions\s*:?\s*$",
    re.MULTILINE,
)
CROSS_TALK_INJECTION = """

--- STRUCTURAL ASSUMPTIONS (from structure pass — falsify or confirm each) ---
{assumptions}
--- END STRUCTURAL ASSUMPTIONS ---
Test each assumption against the code. Flag false or unverified assumptions as findings."""


def stderr_excerpt(text: str | None, limit: int = 400) -> str:
    """Keep both ends of stderr: a CLI usage error leads, a Python traceback's cause trails."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    head = limit // 4
    return f"{text[:head]} … {text[-(limit - head):]}"


def axis_lens(axis: str) -> str:
    return str(AXIS_CELLS.get(axis, {}).get("lens") or "")


def split_axes_by_lens(axis_names: list[str]) -> tuple[list[str], list[str], list[str]]:
    structure, mechanism, other = [], [], []
    for axis in axis_names:
        lens = axis_lens(axis)
        if lens == "structure":
            structure.append(axis)
        elif lens == "mechanism":
            mechanism.append(axis)
        else:
            other.append(axis)
    return structure, mechanism, other


def parse_structural_assumptions(output_path: Path) -> list[str]:
    """Deterministic parse of ## Structural assumptions bullets from an axis output."""
    if not output_path.is_file():
        return []
    text = output_path.read_text(errors="replace")
    m = STRUCTURAL_ASSUMPTIONS_HEADER.search(text)
    if not m:
        return []
    section = text[m.end() :]
    end = re.search(r"\n##\s*\d", section)
    if end:
        section = section[: end.start()]
    bullets: list[str] = []
    for line in section.splitlines():
        line = line.strip()
        if line.startswith(("-", "*", "•")):
            item = re.sub(r"^[-*•]\s*", "", line).strip()
            if len(item) > 8:
                bullets.append(item)
    return bullets[:20]


def format_cross_talk_injection(assumptions: list[str]) -> str:
    if not assumptions:
        return ""
    body = "\n".join(f"- {a}" for a in assumptions)
    return CROSS_TALK_INJECTION.format(assumptions=body)


def collect_structural_assumptions(review_dir: Path, structure_axes: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for axis in structure_axes:
        for item in parse_structural_assumptions(review_dir / f"{axis}-output.md"):
            key = item.lower()
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


def write_structural_assumptions_artifact(review_dir: Path, assumptions: list[str]) -> Path:
    path = review_dir / "structural-assumptions.json"
    path.write_text(
        json.dumps(
            {"assumptions": assumptions, "count": len(assumptions)},
            indent=2,
        )
        + "\n"
    )
    return path


# Presets map a single name to a list of axes.
# `claude` (subscription profile), `glm` (Z.ai GLM-5.2, metered
# OpenRouter — a genuinely NEW fourth lab), and `grok` (Grok 4.6 via a
# read-only cursor-agent repo workspace) are opt-in cosigners — intentionally
# NOT in any preset. Request explicitly with `--axes standard,<axis>`.
# The `composer` axis was retired 2026-10-07 (see RETIRED_AXES).
#
# cross2/lens2 = diagonal 2×2 (S_G + M_P). cross4/lens4/standard = full grid.
# model-review CLI default stays `standard` until evals/critique_replay/ROUTING_VERDICT.md
# promotes cross2 (see review_gate triage `preset` field).
RETIRED_AXES = {
    "composer": (
        "Cursor Composer 2.5 was retired 2026-10-07 as outdated (operator decision). "
        "For a third lineage on a packet use `claude`, `glm` or `grok`; the repo-grounded "
        "premise scout now runs on gpt-6.3-astra (low effort) via `codex exec`."
    ),
    "full": (
        "the `full` preset was removed 2026-11-11 when presets were capped at one Gemini "
        "call (operator decision). Use `deep`, and add `domain` or `alternatives` by name "
        "when that lens is the point, e.g. --axes deep,alternatives."
    ),
}

PRESETS = {
    # Every preset carries the `claude` axis (Opus 5.6 max, subscription) since
    # 2026-10-14: operator "opus is fine for critiques ... we're not THAT limited";
    # "high taste ... still opus 5.5 likely best". The Gemini axes run Gemini 4 Carbon.
    # One Gemini call per preset since 2026-11-11 (operator: metered API is expensive,
    # "should not be that much in critique ... maybe once here and there"). `arch` is that
    # call; it already folds the gaps checklist. The other Gemini axes (`gaps`, `domain`,
    # `alternatives`) are opt-in by name, e.g. --axes deep,domain. The `full` preset
    # (deep + alternatives) is gone: without its Gemini axes it equalled `deep`.
    # Default: Gemini structure + 2× GPT-medium + Opus.
    "standard": ["arch", "correctness", "contracts", "claude"],
    # Diagonal cross-lab: Gemini structure + GPT mechanism (folded checklists in arch/correctness) + Opus.
    "cross2": ["arch", "correctness", "claude"],
    "lens2": ["arch", "correctness", "claude"],
    # Escalation panel: cross2 plus the GPT structure pass.
    "cross4": ["arch", "correctness", "contracts", "claude"],
    "lens4": ["arch", "correctness", "contracts", "claude"],
    # Math/formal-dense reviews: add `formal` explicitly, e.g. --axes standard,formal
    "deep": ["arch", "correctness", "contracts", "claude", "mechanical"],
}

# Premise scout runs before packet-only axes (VOI-sequenced review ADR).
# 90s was too tight: 21/22 runs Jun 1-20 timed out and failed open, making the
# premise gate vacuous. A real arc-agi repo packet measured 229.5s for cursor-agent
# ask-mode to complete (2026-06-20), so 360s gives genuine headroom over the observed
# latency. The scout runs `codex exec` (gpt-6.3-astra low); the
# bound is unchanged and covers a fallback attempt on its own fresh timeout. Cost: serial latency before axes (still well under the 900s overall budget);
# scout has its own timeout and does not consume axis budget.
PREMISE_SCOUT_TIMEOUT = 360
PREMISE_SCOUT_CONTEXT_CAP = 120_000  # chars of packet fed to scout stdin

PREMISE_SCOUT_PROMPT = """\
VOI premise scout — falsify load-bearing premises BEFORE adversarial review.

You have read-only access to the repo workspace. The design packet is below.

Rules:
- Do NOT critique aesthetics or propose redesigns — only verify/falsify premises.
- List 3–5 load-bearing premises (callers exist? paths real? join keys on both sides? cited helpers exist?).
- For each premise: run deterministic checks that finish in <60s (grep, read cited files, git log -5 -- path).
- Probes ≥60s or needing API: disposition "proposed" only — do not run them.
- One fork focus: {fork}

Review question: {question}

Respond in markdown with:
## Premises checked
## Executed probes (<60s)
## Proposed probes (not run)
## conviction_after (high|medium|low)
## recommendation (proceed | human checkpoint)

End with a fenced JSON block (voi-scout.json shape):
```json
{{
  "fork": "...",
  "uncertainty": "...",
  "voi_actions": [{{"action": "...", "cost_sec": 5, "disposition": "executed|proposed", "result": "..."}}],
  "conviction_after": "high|medium|low",
  "recommendation": "proceed | escalate cross4 | human checkpoint"
}}
```

--- DESIGN PACKET ---
{packet}
"""

# Time for a worker result to propagate after its profile-owned transport
# timeout. The executor wait is derived from the selected profiles below; never
# duplicate the longest profile timeout here.
PARALLEL_DISPATCH_COLLECTION_GRACE_SECONDS = 30.0
# Grace absorbed by can_start() so a budget sized EQUAL to an axis timeout (the common
# `review_gate triage` case: budget 600s, deep_review/gpt_general resolve to 600s) does
# not spuriously skip every axis on the sub-second setup elapsed since from_seconds().
# The axis's own _call_llmx timeout still bounds the call, so a start up to this much
# short of the full profile timeout only risks a budget kill that same margin early.
_START_GRACE_SECONDS = 45.0
DISPATCH_SCHEMA_VERSION = "dispatch.v1"
EXECUTION_RECEIPT_SCHEMA_VERSION = "execution-receipt.v1"
SUPPORTED_DISPATCH_SCHEMAS = frozenset({DISPATCH_SCHEMA_VERSION})


class DispatchBudget:
    """Orchestrator wall-clock cap — skip axes that cannot finish; never truncate timeouts."""

    __slots__ = ("deadline_mono", "total_seconds")

    def __init__(
        self, deadline_mono: float | None = None, total_seconds: int | None = None
    ) -> None:
        self.deadline_mono = deadline_mono
        self.total_seconds = total_seconds

    @classmethod
    def from_seconds(cls, seconds: int | None) -> "DispatchBudget":
        if seconds is None or seconds <= 0:
            return cls(deadline_mono=None, total_seconds=None)
        return cls(deadline_mono=time.monotonic() + seconds, total_seconds=seconds)

    @property
    def active(self) -> bool:
        return self.deadline_mono is not None

    def remaining(self) -> float | None:
        if self.deadline_mono is None:
            return None
        return max(0.0, self.deadline_mono - time.monotonic())

    def can_start(self, profile_timeout: int) -> bool:
        """Start if the full profile timeout (minus a small setup grace) fits in
        remaining budget. The grace prevents an all-axes skip when the budget was
        sized equal to the axis timeout — see _START_GRACE_SECONDS."""
        rem = self.remaining()
        if rem is None:
            return True
        return rem >= profile_timeout - _START_GRACE_SECONDS

    def wait_timeout(self, default: float) -> float:
        rem = self.remaining()
        if rem is None:
            return default
        return max(1.0, min(default, rem))


def _profile_resolved_timeout(profile_name: str) -> int:
    """Wall-clock timeout — mirrors llmx high/xhigh auto-scale."""
    profile_def = dispatch_core.PROFILES[profile_name]
    timeout = int(profile_def.timeout)
    effort = (profile_def.reasoning_effort or "").lower()
    scaled = {"high": 600, "xhigh": 1200}.get(effort)
    if scaled and scaled > timeout:
        timeout = scaled
    return timeout


def _resolved_axis_timeout(axis: str) -> int:
    profile_name = str(AXES[axis]["profile"])
    return _profile_resolved_timeout(profile_name)


def _parallel_dispatch_wait_default(axis_names: list[str]) -> float:
    """Bound collection by the longest selected profile plus propagation grace."""
    if not axis_names:
        return PARALLEL_DISPATCH_COLLECTION_GRACE_SECONDS
    return (
        max(_resolved_axis_timeout(axis) for axis in axis_names)
        + PARALLEL_DISPATCH_COLLECTION_GRACE_SECONDS
    )


def _axis_profile_timeout(axis: str) -> int:
    return _resolved_axis_timeout(axis)


def _budget_skipped_axis(
    axis: str,
    review_dir: Path,
    budget: DispatchBudget,
    profile_timeout: int,
) -> dict:
    axis_def = AXES[axis]
    profile_def = dispatch_core.PROFILES[str(axis_def["profile"])]
    rem = budget.remaining()
    if (
        budget.total_seconds is not None
        and rem is not None
        and budget.total_seconds < profile_timeout
    ):
        failure_reason = "budget_insufficient_for_profile"
    else:
        failure_reason = "budget_exhausted"
    return {
        "label": axis_def["label"],
        "requested_model": profile_def.model,
        "model": profile_def.model,
        "exit_code": 1,
        "output": str(review_dir / f"{axis}-output.md"),
        "size": 0,
        "failure_reason": failure_reason,
        "budget_remaining_seconds": round(rem, 1) if rem is not None else None,
        "profile_timeout": profile_timeout,
    }


def load_dispatch_manifest(path: Path) -> dict:
    return json.loads(path.read_text())


def validate_dispatch_schema(manifest: dict) -> str | None:
    version = manifest.get("schema_version")
    if version is None:
        return None
    if version not in SUPPORTED_DISPATCH_SCHEMAS:
        return f"unsupported dispatch schema_version {version!r}"
    return None


def dispatch_manifest_blockers(manifest: dict) -> list[str]:
    return [str(b) for b in (manifest.get("blockers") or []) if str(b).strip()]


def _manifest_matches_packet(manifest_path: Path, context_path: Path | None) -> bool:
    """True iff an AUTO-discovered dispatch manifest was computed for the current
    --context packet.

    Binds via the packet's content hash (review_gate records it as ``review_hash``
    from the packet sidecar's ``payload_hash``), with a ``packet_path`` fallback.
    Prevents a stale dispatch.json — from a prior triage in this session or a peer —
    from silently poisoning the dispatch with its blockers (the stale-canonical-
    artifact failure mode). An EXPLICIT --dispatch-manifest is always honored; this
    only gates the silent auto-load.
    """
    if context_path is None:
        return False
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        return False
    expected_hash = manifest.get("review_hash")
    if expected_hash:
        sidecar = context_path.with_suffix(".manifest.json")
        if sidecar.is_file():
            try:
                sidecar_data = json.loads(sidecar.read_text())
            except (OSError, ValueError):
                sidecar_data = {}
            actual = sidecar_data.get("payload_hash") or sidecar_data.get("rendered_content_hash")
            if actual:
                return actual == expected_hash
    # No usable content hash → bind on the recorded packet path.
    recorded = manifest.get("packet_path")
    if recorded:
        try:
            return Path(recorded).resolve() == context_path.resolve()
        except OSError:
            return False
    # No binding info at all → cannot prove freshness → do not auto-trust.
    return False


def _axis_execution_status(entry: dict) -> str:
    reason = dispatch_failure_reason(entry)
    if reason in ("budget_exhausted", "budget_insufficient_for_profile"):
        return "skipped_budget"
    if reason == "thread_timeout":
        return "thread_timeout"
    if int(entry.get("exit_code", 0)) != 0 or int(entry.get("size", 0)) == 0:
        return str(reason) if reason else "failed"
    return "completed"


def _execution_overall(axis_statuses: dict[str, dict]) -> str:
    statuses = [info["status"] for info in axis_statuses.values()]
    if not statuses:
        return "failed"
    if all(s == "completed" for s in statuses):
        return "complete"
    if all(s == "skipped_budget" for s in statuses):
        return "incomplete_all_skipped"
    if any(s == "completed" for s in statuses):
        return "partial"
    return "failed"


def write_execution_receipt(
    review_dir: Path,
    *,
    axis_names: list[str],
    dispatch_result: dict,
    effective_policy: dict,
) -> Path:
    axes_out: dict[str, dict] = {}
    for axis in axis_names:
        entry = dispatch_result.get(axis)
        if not isinstance(entry, dict):
            axes_out[axis] = {"status": "missing"}
            continue
        axes_out[axis] = {
            "status": _axis_execution_status(entry),
            "model": entry.get("model"),
            "failure_reason": dispatch_failure_reason(entry),
            "budget_remaining_seconds": entry.get("budget_remaining_seconds"),
            "profile_timeout": entry.get("profile_timeout"),
            "requested_auth": entry.get("requested_auth"),
            "dispatch_config_auth": entry.get("dispatch_config_auth"),
            "requested_provider": entry.get("requested_provider"),
            "dispatch_meta": entry.get("dispatch_meta"),
            "dispatch_status": entry.get("dispatch_status"),
            "error_type": entry.get("error_type"),
            "error_message": entry.get("stderr", entry.get("error")),
            "retryable": entry.get("retryable"),
            "dispatch_error_path": entry.get("dispatch_error_path"),
            "initial_dispatch": entry.get("initial_dispatch"),
            "fallback_from": entry.get("fallback_from"),
            "fallback_reason": entry.get("fallback_reason"),
            "initial_exit_code": entry.get("initial_exit_code"),
        }
    receipt = {
        "schema_version": EXECUTION_RECEIPT_SCHEMA_VERSION,
        "overall": _execution_overall(axes_out),
        "effective_policy": effective_policy,
        "axes": axes_out,
        "elapsed_seconds": dispatch_result.get("elapsed_seconds"),
    }
    path = review_dir / "execution-receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    return path


def apply_dispatch_manifest(args: argparse.Namespace, manifest_path: Path) -> dict:
    """Merge dispatch_policy from triage; CLI flags already set win over manifest."""
    manifest = load_dispatch_manifest(manifest_path)
    policy = manifest.get("dispatch_policy") or {}
    if args.scout is None:
        args.scout = bool(policy.get("premise_scout", True))
    if args.context_scope is None:
        args.context_scope = policy.get("context_scope") or "repo"
    if args.budget_seconds is None:
        args.budget_seconds = policy.get("budget_seconds")
    if not args.irreversible and policy.get("irreversible"):
        args.irreversible = True
    if not args.cross_talk and policy.get("cross_talk"):
        args.cross_talk = True
    if args.axes is None:
        design = (manifest.get("layers") or {}).get("design") or {}
        args.axes = str(design.get("axes") or manifest.get("preset") or "standard")
    design = (manifest.get("layers") or {}).get("design") or {}
    if args.extract is None and "extract" in design:
        args.extract = bool(design["extract"])
    if args.verify is None and "verify" in design:
        args.verify = bool(design["verify"])
    return manifest


def build_effective_policy(args: argparse.Namespace) -> dict:
    return {
        "claude_api": bool(getattr(args, "claude_api", False)),
        "gemini_api": bool(getattr(args, "gemini_api", False)),
        "scout": bool(args.scout),
        "context_scope": args.context_scope,
        "budget_seconds": args.budget_seconds,
        "axes": args.axes,
        "irreversible": bool(args.irreversible),
        "cross_talk": bool(args.cross_talk),
        "extract": bool(args.extract),
        "verify": bool(args.verify),
    }


# Primary Gemini critique axis
GEMINI_PRIMARY_MODEL = dispatch_core.PROFILES["deep_review"].model
# Rate-limit fallback target for the Gemini (arch) axis. When the Gemini primary
# (gemini-4-carbon since 2026-11-11; gemini-4-argon and gemini-3.8-flash before) rate-limits, retry the axis on gpt-6.3-astra — the rule-sanctioned move ("after a
# Gemini rate-limit, switch to GPT or Flash"; llmx transport-routing) and an
# adversarial-grade model. Tradeoff: this collapses the arch+formal pair to GPT
# for that one review (degraded cross-model diversity), accepted because it is
# rare and beats the alternatives — gemini-3.1-pro-preview was RETIRED from
# automation 2026-06-07 (same-provider, so it shares 3.5-flash's outage, and is
# the ~25%-hallucination runner-up); gemini-3-flash-preview (retired 2026-09-25) was the cheap
# classification slot (~42% hallucination on critique work, per-model
# disposition audit 2026-06-01). A Claude model is deliberately NOT used: the
# author under review is Claude, so a Claude fallback would reintroduce the
# same-model martingale this skill exists to avoid. 3.1-pro stays available for
# explicit manual use via the legacy_pro_review profile (its ARC-AGI-2 / GPQA /
# video niches) — it just never auto-fires now.
GEMINI_FALLBACK_MODEL = dispatch_core.PROFILES["gpt_general"].model
COVERAGE_SCHEMA_VERSION = "review-coverage.v1"
# Cross-model dedup threshold (keyword-set Jaccard). Lowered 0.3 -> 0.25 on
# 2026-06-01: at 0.3 only 0.9% of GPT findings matched a Gemini finding, and a
# manual eyeball of the 0.25-0.3 band showed it was full of genuine same-issue
# pairs worded differently ("Invalid Wilson intervals on dependent splits" vs
# "Wilson intervals too narrow if holdout folds are correlated"). 0.25 ~triples
# recovered agreements (0.9%->2.5%); going to 0.2 adds recall but more borderline
# merges. Same-file overlap is NOT used as a merge signal — 99% of same-file
# cross-axis pairs are different problems in a shared file (dedup_probe, 2026-06-01).
CROSS_MODEL_JACCARD_THRESHOLD = 0.25
GEMINI_RATE_LIMIT_MARKERS = (
    "503",
    "unavailable",  # Flex-tier load-shed can surface as bare "UNAVAILABLE"
    "rate limit",
    "rate-limit",
    "resource_exhausted",
    "overloaded",
    "429",
)
# GPT API-key path can hit billing exhaustion / quota while the ChatGPT
# subscription (codex-cli, $0) works fine (see ~/.claude/rules/llmx-routing.md).
# On these, fall back to the subscription transport so a paid-API outage never
# silently degrades a review to single-model. Fires ONLY on failure.
# 2026-10-20: Gemini's monthly spending cap surfaces as 429 RESOURCE_EXHAUSTED; still
# fall back, but label it a billing stop and print [DEGRADED], not a rate-limit warning.
GEMINI_SPEND_CAP_MARKERS = ("spending cap", "spend cap", "ai.studio/spend", "spend limit")
GPT_QUOTA_MARKERS = (
    "insufficient_quota",
    "quota",
    "billing",
    "credit",
    "payment required",
    "exhausted balance",
    "429",
    "rate limit",
    "rate-limit",
)


class ContextArtifact(NamedTuple):
    content_path: Path
    manifest_path: Path


class PremiseScoutResult(NamedTuple):
    skipped: bool
    skip_reason: str | None
    markdown_path: Path | None
    json_path: Path | None
    conviction: str | None


def _resolve_cursor_agent_bin() -> str | None:
    for name in ("cursor-agent", "agent"):
        path = shutil.which(name)
        if path:
            return path
    return None


def parse_cursor_model_ids(output: str) -> set[str]:
    """Parse stable `<model-id> - <label>` rows from `cursor-agent models`."""
    return {
        line.split(" - ", 1)[0].strip()
        for line in output.splitlines()
        if " - " in line and line.split(" - ", 1)[0].strip()
    }


def _grok_cursor_command(binary: str, project_dir: Path, model: str) -> list[str]:
    """Build the one allowed Grok critique transport: read-only repo ask mode."""
    return [
        binary,
        "-p",
        "--mode",
        "ask",
        "--trust",
        "--model",
        model,
        "--workspace",
        str(project_dir.resolve()),
        "--output-format",
        "text",
    ]


def _run_cursor_command(
    command: list[str],
    *,
    input_text: str | None = None,
    timeout: int,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run Cursor without subprocess.run's macOS/grandchild teardown wedge."""
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(cwd) if cwd is not None else None,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()
        stdout, stderr = process.communicate()
        raise subprocess.TimeoutExpired(
            command,
            timeout,
            output=stdout,
            stderr=stderr,
        ) from exc
    return subprocess.CompletedProcess(
        command,
        process.returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _clear_prior_grok_canary_receipts(project_dir: Path) -> int:
    """Remove prior canary answers before granting repo-workspace access.

    The preflight receipt is written after the canary.  Leaving that receipt in
    the workspace would let a later run at the same HEAD copy the old answer
    instead of reading the repository.  Refuse symlinked receipt locations so
    cleanup cannot escape the target project.
    """

    review_dir = project_dir / ".model-review"
    if review_dir.is_symlink():
        raise RuntimeError(".model-review must not be a symlink")
    removed = 0
    for name in ("grok-preflight-latest.json", "preflight-latest.json"):
        receipt = review_dir / name
        if receipt.is_symlink():
            raise RuntimeError(f"{receipt} must not be a symlink")
        try:
            receipt.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise RuntimeError(f"cannot clear prior Grok receipt {receipt}: {exc}") from exc
        removed += 1
    return removed


def run_grok_preflight(project_dir: Path) -> tuple[int, dict]:
    """Prove the exact registry slug and an unrevealed repo read before dispatch."""
    project_dir = project_dir.expanduser().resolve()
    profile = dispatch_core.PROFILES["grok_review"]
    model = profile.model
    checks: dict = {
        "model": model,
        "workspace": str(project_dir),
        "read_only_mode": "ask",
    }
    binary = _resolve_cursor_agent_bin()
    checks["cursor_agent"] = {"ok": bool(binary), "path": binary}
    if not binary:
        checks["ok"] = False
        checks["failure"] = "cursor-agent not installed"
        return 1, checks

    try:
        registry = _run_cursor_command(
            [binary, "models"],
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        checks["registry"] = {"ok": False, "error": "timeout after 30s"}
        checks["ok"] = False
        return 1, checks
    live_models = parse_cursor_model_ids(registry.stdout or "")
    checks["registry"] = {
        "ok": registry.returncode == 0 and model in live_models,
        "exit_code": registry.returncode,
        "exact_slug_present": model in live_models,
        "stderr": stderr_excerpt(registry.stderr),
    }
    if not checks["registry"]["ok"]:
        checks["ok"] = False
        return 1, checks

    try:
        removed_receipts = _clear_prior_grok_canary_receipts(project_dir)
    except RuntimeError as exc:
        checks["workspace_hygiene"] = {"ok": False, "error": str(exc)}
        checks["ok"] = False
        return 1, checks
    checks["workspace_hygiene"] = {
        "ok": True,
        "prior_receipts_removed": removed_receipts,
    }

    head = subprocess.run(
        ["git", "-C", str(project_dir), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    full_head = (head.stdout or "").strip()
    expected_head = full_head[:12]
    checks["repo_head"] = {
        "ok": (
            head.returncode == 0
            and len(full_head) >= 12
            and bool(re.fullmatch(r"[0-9a-fA-F]+", full_head))
        ),
        "exit_code": head.returncode,
        "full_hash_length": len(full_head),
        "challenge_length": len(expected_head),
        "stderr": stderr_excerpt(head.stderr),
    }
    if not checks["repo_head"]["ok"]:
        checks["ok"] = False
        return 1, checks

    repo_expected = f"GROK45_REPO_OK {expected_head}"
    repo_prompt = (
        "Use read-only workspace tools to determine the current git commit. Do not modify "
        "any file. Reply with GROK45_REPO_OK, one space, and exactly the first 12 hexadecimal "
        "characters of the commit hash. Do not add markdown or explanation."
    )
    command = _grok_cursor_command(binary, project_dir, model)
    try:
        repo = _run_cursor_command(
            command,
            input_text=repo_prompt,
            timeout=240,
            cwd=project_dir,
        )
    except subprocess.TimeoutExpired:
        checks["repo_canary"] = {"ok": False, "error": "timeout after 240s"}
        checks["ok"] = False
        return 1, checks
    repo_output = (repo.stdout or "").strip()
    checks["repo_canary"] = {
        "ok": repo.returncode == 0 and repo_output == repo_expected,
        "exit_code": repo.returncode,
        "response_exact_ok": repo_output == repo_expected,
        "stderr": stderr_excerpt(repo.stderr),
    }
    checks["ok"] = bool(checks["repo_canary"]["ok"])
    return (0 if checks["ok"] else 1), checks


def _extract_json_block(text: str) -> dict | None:
    for match in re.finditer(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE):
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
    return None


def _scout_skip_payload(
    *,
    fork: str | None,
    topic: str,
    skip_reason: str,
) -> dict:
    """Skip is NOT low conviction — absence of scout ≠ substantive verdict."""
    return {
        "fork": fork or topic,
        "skipped": True,
        "skip_reason": skip_reason,
        "conviction_after": None,
        "recommendation": "proceed",
    }


def check_scout_conviction_gate(
    scout_result: PremiseScoutResult | None,
    *,
    irreversible: bool,
    force: bool,
) -> int | None:
    """ADR gate: block adjudication only on executed scout + low + irreversible."""
    if force or scout_result is None or scout_result.skipped:
        return None
    if not irreversible:
        return None
    conviction = (scout_result.conviction or "").strip().lower()
    if conviction == "low":
        print(
            "error: premise scout conviction=low on --irreversible review; "
            "human checkpoint required (or pass --force-scout to proceed anyway)",
            file=sys.stderr,
        )
        return 3
    return None


def should_run_premise_scout(
    *,
    scout: bool,
    context_scope: str,
    has_context: bool,
) -> bool:
    return scout and context_scope == "repo" and has_context


# Codex/plan-limit failure text that triggers the Sol fallback (llmx exit-6 class:
# "You've hit your usage limit ... try again at 4:21 PM."). Mirrors the quota
# markers in llmx cli_backends._QUOTA_MARKERS; rate limits (exit 3) are transient
# and do not switch models.
_SCOUT_PLAN_LIMIT_MARKERS = (
    "hit your usage limit",
    "usage limit",
    "plan limit",
    "monthly spend limit",
    "insufficient_quota",
    "insufficient quota",
    "usage cap",
)


def _resolve_codex_bin() -> str | None:
    return shutil.which("codex")


def _codex_scout_command(
    binary: str,
    project_dir: Path,
    profile: dispatch_core.DispatchProfile,
    last_message_path: Path,
) -> list[str]:
    """Read-only codex exec rooted at the project; prompt on stdin, final message to a file."""
    return [
        binary,
        "exec",
        "-s",
        "read-only",
        "-C",
        str(project_dir.resolve()),
        "--skip-git-repo-check",
        "--ephemeral",
        "--json",
        "-m",
        profile.model,
        "-c",
        f"model_reasoning_effort={profile.reasoning_effort or 'low'}",
        "-o",
        str(last_message_path),
        "-",
    ]


def _parse_codex_events(stdout: str) -> tuple[dict | None, str]:
    """Return (usage, error_text) from `codex exec --json` JSONL events."""
    usage: dict | None = None
    errors: list[str] = []
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = str(event.get("type") or "")
        if kind == "turn.completed" and isinstance(event.get("usage"), dict):
            usage = dict(event["usage"])
        elif kind in ("error", "turn.failed"):
            detail = event.get("message") or event.get("error") or event
            errors.append(json.dumps(detail) if not isinstance(detail, str) else detail)
    return usage, " | ".join(errors)


def _is_plan_limit(detail: str) -> bool:
    lowered = detail.casefold()
    return any(marker in lowered for marker in _SCOUT_PLAN_LIMIT_MARKERS)


def run_premise_scout(
    *,
    review_dir: Path,
    project_dir: Path,
    context_path: Path,
    topic: str,
    question: str,
    fork: str | None = None,
    timeout: int = PREMISE_SCOUT_TIMEOUT,
) -> PremiseScoutResult:
    """Repo-grounded premise falsifier via `codex exec` in a read-only sandbox.

    Default model: profile `premise_scout` (gpt-6.3-astra, low effort, codex-cli
    subscription). On a Codex plan/usage-limit failure only, retries once on
    `premise_scout_fallback` (gpt-6.2-sol, high effort). voi-scout.json records the
    model that served the run, its effort, every attempt and the token usage.

    Scout runs outside the axis dispatch budget — it has its own fixed timeout and
    must not consume wall-clock reserved for parallel axis dispatch (scout timeout
    previously cascaded into all axes skipped as budget_exhausted).
    """
    md_path = review_dir / "premise-scout.md"
    json_path = review_dir / "voi-scout.json"
    bin_path = _resolve_codex_bin()
    if not bin_path:
        payload = _scout_skip_payload(fork=fork, topic=topic, skip_reason="codex not installed")
        json_path.write_text(json.dumps(payload, indent=2) + "\n")
        return PremiseScoutResult(True, payload["skip_reason"], None, json_path, None)

    packet = context_path.read_text(errors="replace")
    if len(packet) > PREMISE_SCOUT_CONTEXT_CAP:
        packet = packet[:PREMISE_SCOUT_CONTEXT_CAP] + "\n\n[... packet truncated for scout ...]"

    prompt = PREMISE_SCOUT_PROMPT.format(
        fork=fork or topic,
        question=question,
        packet=packet,
    )
    attempts: list[dict] = []
    last_message_path = review_dir / "premise-scout.last-message.txt"
    stdout = ""
    served: dispatch_core.DispatchProfile | None = None
    usage: dict | None = None
    for profile_name in ("premise_scout", "premise_scout_fallback"):
        profile = dispatch_core.PROFILES[profile_name]
        last_message_path.unlink(missing_ok=True)
        cmd = _codex_scout_command(bin_path, project_dir, profile, last_message_path)
        print(
            f"[premise-scout] codex exec read-only model={profile.model} "
            f"effort={profile.reasoning_effort} cwd={project_dir} fork={fork or topic!r}",
            file=sys.stderr,
        )
        started_at = time.time()
        try:
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(project_dir),
            )
        except subprocess.TimeoutExpired:
            reason = f"timeout after {timeout}s"
            attempts.append({"model": profile.model, "ok": False, "error": reason})
            payload = _scout_skip_payload(fork=fork, topic=topic, skip_reason=reason)
            payload["attempts"] = attempts
            json_path.write_text(json.dumps(payload, indent=2) + "\n")
            return PremiseScoutResult(True, reason, None, json_path, None)

        usage, event_error = _parse_codex_events(proc.stdout or "")
        stdout = (
            last_message_path.read_text(errors="replace").strip()
            if last_message_path.exists()
            else ""
        )
        stderr = (proc.stderr or "").strip()
        attempt = {
            "model": profile.model,
            "reasoning_effort": profile.reasoning_effort,
            "exit_code": proc.returncode,
            "latency_s": round(time.time() - started_at, 1),
            "usage": usage,
            "ok": proc.returncode == 0 and bool(stdout),
        }
        if attempt["ok"]:
            attempts.append(attempt)
            served = profile
            break
        detail = event_error or stderr[-500:] or f"exit {proc.returncode}"
        attempt["error"] = detail[:500]
        attempts.append(attempt)
        if profile_name == "premise_scout" and _is_plan_limit(detail):
            print(
                "[premise-scout] Astra plan limit hit — falling back to "
                f"{dispatch_core.PROFILES['premise_scout_fallback'].model}",
                file=sys.stderr,
            )
            continue
        break

    if served is None:
        reason = str(attempts[-1].get("error") or "scout failed")[:500]
        payload = _scout_skip_payload(fork=fork, topic=topic, skip_reason=reason)
        payload["attempts"] = attempts
        json_path.write_text(json.dumps(payload, indent=2) + "\n")
        return PremiseScoutResult(True, reason, None, json_path, None)

    last_message_path.unlink(missing_ok=True)
    md_path.write_text(stdout + "\n")
    parsed = _extract_json_block(stdout)
    if parsed is None:
        parsed = {
            "fork": fork or topic,
            "uncertainty": question,
            "voi_actions": [],
            "conviction_after": "unknown",
            "recommendation": "proceed",
            "parse_warning": "no json fence in scout output",
        }
    parsed.setdefault("fork", fork or topic)
    parsed["skipped"] = False
    parsed["served_model"] = served.model
    parsed["reasoning_effort"] = served.reasoning_effort
    parsed["usage"] = usage
    parsed["attempts"] = attempts
    json_path.write_text(json.dumps(parsed, indent=2) + "\n")
    conviction = str(parsed.get("conviction_after") or "unknown")
    return PremiseScoutResult(False, None, md_path, json_path, conviction)


def axis_needs_repo_workspace(axis_name: str) -> bool:
    """True when an axis must use cursor-agent against the actual project."""
    return bool(AXES.get(axis_name, {}).get("repo_workspace"))


def _call_cursor_repo_agent(
    *,
    model: str,
    project_dir: Path,
    context_path: Path,
    prompt: str,
    output_path: Path,
    timeout: int,
) -> dict:
    """Run the exact registry-bound Grok model in read-only workspace ask mode."""
    expected_model = dispatch_core.PROFILES["grok_review"].model
    if model != expected_model:
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0.0,
            "error": f"refusing non-canonical Grok model {model!r}; expected {expected_model!r}",
        }
    binary = _resolve_cursor_agent_bin()
    if not binary:
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0.0,
            "error": "cursor-agent not installed",
        }

    packet = context_path.read_text(errors="replace")
    if len(packet) > PREMISE_SCOUT_CONTEXT_CAP:
        packet = packet[:PREMISE_SCOUT_CONTEXT_CAP] + "\n\n[... packet truncated for repo axis ...]"
    full_prompt = (
        f"{prompt}\n\n--- DESIGN PACKET (verify claims against the read-only workspace) ---\n"
        f"{packet}"
    )
    command = _grok_cursor_command(binary, project_dir, model)
    print(
        f"[repo-axis] cursor-agent model={model} workspace={project_dir}",
        file=sys.stderr,
    )
    started_at = time.time()
    try:
        completed = _run_cursor_command(
            command,
            input_text=full_prompt,
            timeout=timeout,
            cwd=project_dir,
        )
    except subprocess.TimeoutExpired:
        return {
            "exit_code": 1,
            "size": 0,
            "latency": round(time.time() - started_at, 1),
            "error": f"timeout after {timeout}s",
        }

    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()
    latency = round(time.time() - started_at, 1)
    if completed.returncode != 0 or not stdout:
        return {
            "exit_code": 1,
            "size": 0,
            "latency": latency,
            "error": (stderr_excerpt(stderr, 500) or f"exit {completed.returncode}"),
        }

    output_path.write_text(stdout + "\n")
    return {
        "exit_code": 0,
        "size": output_path.stat().st_size,
        "latency": latency,
        "error": None,
    }


def context_content_path(value: Path | ContextArtifact) -> Path:
    return value.content_path if isinstance(value, ContextArtifact) else value


def context_manifest_path(value: Path | ContextArtifact) -> Path | None:
    return value.manifest_path if isinstance(value, ContextArtifact) else None


def axis_uses_gpt(axis_name: str) -> bool:
    model_name = dispatch_core.PROFILES[str(AXES[axis_name]["profile"])].model.lower()
    return "gpt" in model_name


def axis_uses_gemini(axis_name: str) -> bool:
    return AXES[axis_name]["profile"] == "deep_review"


def preflight_needs_gemini(tokens: set[str]) -> bool:
    """No requested axes means the manifest's preset decides, and it may carry Gemini."""
    if not tokens:
        return True
    names = {name for token in tokens for name in PRESETS.get(token, [token])}
    return any(name in AXES and axis_uses_gemini(name) for name in names)


def run_gemini_preflight(model: str | None = None) -> dict:
    """Check the selected Gemini route, using a zero-turn model probe on Antigravity.

    The Anthropic probe covers only the subscription lane. On 2026-10-11 an invalid Gemini
    key (API_KEY_INVALID) passed preflight and failed the arch and gaps axes mid-critique.
    The model is read at call time: a default bound at definition kept probing Carbon after
    `--model arch=gemini-4-neon` had moved the axis (2026-11-20).
    """
    import tempfile

    profile = dispatch_core.PROFILES["deep_review"]
    model = model or profile.model
    if profile.provider == "agy":
        try:
            from llmx import agy
            selected = agy.check_selection(model, profile.reasoning_effort)
        except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
            return {"ok": False, "model": model, "transport": "agy-cli",
                    "effort": profile.reasoning_effort,
                    "error": f"{exc}. Run 'agy models' to choose an available model and effort "
                             "or explicitly select the metered Gemini API with --gemini-api."}
        return {"ok": True, "model": model, "effort": profile.reasoning_effort,
                "transport": "agy-cli", "selected": selected}
    llmx_bin = shutil.which("llmx")
    if not llmx_bin:
        return {"ok": False, "model": model, "error": "llmx not on PATH"}
    with tempfile.TemporaryDirectory() as temp_dir:
        reply_path = Path(temp_dir) / "gemini-probe.md"
        try:
            probe = subprocess.run(
                [
                    llmx_bin,
                    "chat",
                    "-m",
                    model,
                    "-e",
                    profile.reasoning_effort,
                    "-p",
                    "google",
                    "--auth",
                    "api",
                    "--timeout",
                    "60",
                    "-o",
                    str(reply_path),
                    "Reply exactly OK.",
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "model": model, "error": "timeout after 120s"}
        reply = reply_path.read_text().strip() if reply_path.exists() else ""
    check = {
        "ok": probe.returncode == 0 and reply.upper().startswith("OK"),
        "model": model,
        "effort": profile.reasoning_effort,
        "transport": "google-api",
        "exit_code": probe.returncode,
        "reply": reply[:40],
        "stderr": (probe.stderr or "").strip()[-400:],
    }
    if probe.returncode == 3:
        # llmx exit 3 is a persistent rate limit: transient, and the arch axis retries on GPT.
        check.update(ok=True, degraded="rate limited; the arch axis falls back to GPT")
    return check


def resolve_axes(raw_axes: str, *, allow_non_gpt: bool = False) -> list[str]:
    axes_text = raw_axes.strip()
    if axes_text == "simple":
        raise ValueError(
            "the `simple` preset was removed; use `standard` for the GPT-inclusive default"
        )

    if axes_text in PRESETS:
        axis_names = list(PRESETS[axes_text])
    else:
        tokens = [axis.strip() for axis in axes_text.split(",") if axis.strip()]
        if not tokens:
            raise ValueError("no review axes provided")
        axis_names = []
        for token in tokens:
            if token in PRESETS:
                axis_names.extend(PRESETS[token])
            elif token in AXES:
                axis_names.append(token)
            elif token in RETIRED_AXES:
                raise ValueError(f"axis '{token}' is retired: {RETIRED_AXES[token]}")
            else:
                raise ValueError(
                    f"unknown axis '{token}'. Available axes: {', '.join(sorted(AXES.keys()))}; "
                    f"presets: {', '.join(sorted(PRESETS.keys()))}"
                )
        seen: set[str] = set()
        axis_names = [axis for axis in axis_names if not (axis in seen or seen.add(axis))]

    if not allow_non_gpt and not any(axis_uses_gpt(axis_name) for axis_name in axis_names):
        raise ValueError(
            "review requires at least one GPT-backed axis by default; add `formal`, use "
            "`standard`/`deep`/`full`, or pass `--allow-non-gpt` for an explicit "
            "specialized review"
        )
    return axis_names


def slugify(text: str, max_len: int = 40) -> str:
    s = text.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s[:max_len]


# Prompts that are almost certainly slash-command-mode leakage rather than a
# real review question. Passing these verbatim to the model produces generic
# "looks good to me" synthesis because the model has no attack surface. Two
# genomics sessions on 2026-04-16 dispatched with `"close"` and got weak output.
_UNDERSPECIFIED_PROMPTS = {
    "close",
    "review",
    "verify",
    "check",
    "model",
    "deep",
    "full",
    "standard",
    "model-review",
    "critique",
    "audit",
    "fix",
}


def _rewrite_underspecified_prompt(question: str, topic: str) -> str:
    """Replace slash-command-mode verbs with a structured adversarial prompt.

    Returns the original question unchanged if it looks like a real prompt
    (> 30 chars or multi-clause). Otherwise substitutes a template that invites
    concrete attack surface against the supplied topic.
    """
    q = (question or "").strip()
    single_token = q.lower().strip(" .?!:-")
    too_short = len(q) < 25 and " " not in q.strip()
    is_verb = single_token in _UNDERSPECIFIED_PROMPTS
    if not (too_short or is_verb):
        return question
    print(
        f"warning: review question {q!r} looks like slash-command leakage; "
        f"substituting a structured adversarial template. Pass a concrete "
        f"review question to silence this.",
        file=sys.stderr,
    )
    return (
        f"Adversarial review of: {topic}. "
        f"(1) For each touched file in the context packet, name one concrete "
        f"bug, logic error, missing edge case, or boundary-condition failure. "
        f"Cite file and line. "
        f"(2) Flag any claim in the diff that contradicts the surrounding "
        f"code (silent semantic failure). "
        f"(3) Identify tests that would pass on the committed code but "
        f"would NOT catch a plausible regression — what's the blind spot? "
        f"(4) Call out compatibility scaffolding, dual-paths, or wrappers "
        f"that should be deleted under the default breaking-refactor stance. "
        f"(5) If you find nothing substantial, say so explicitly — do not "
        f"manufacture findings."
    )


def _add_additional_properties(schema: dict) -> dict:
    """Recursively add additionalProperties:false to all objects (OpenAI strict mode)."""
    import copy

    transformed = copy.deepcopy(schema)

    def walk(obj: dict) -> None:
        if obj.get("type") == "object":
            obj["additionalProperties"] = False
        for value in obj.values():
            if isinstance(value, dict):
                walk(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        walk(item)

    walk(transformed)
    return transformed


def _strip_additional_properties(schema: dict) -> dict:
    """Recursively remove additionalProperties from all objects (Google API)."""
    import copy

    transformed = copy.deepcopy(schema)

    def walk(obj: dict) -> None:
        obj.pop("additionalProperties", None)
        for value in obj.values():
            if isinstance(value, dict):
                walk(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        walk(item)

    walk(transformed)
    return transformed


_DISPATCH_PROVENANCE_FIELDS = (
    "dispatch_status", "error_type", "retryable", "dispatch_error_path",
    "dispatch_config_auth", "dispatch_meta",
)


def _call_llmx(
    *,
    profile: dispatch_core.DispatchProfile,
    context_path: Path,
    prompt: str,
    output_path: Path,
    context_manifest_path: Path | None = None,
    schema: dict | None = None,
    timeout: int | None = None,
) -> dict:
    """Call the shared dispatch helper and adapt its result shape for review logic."""
    try:
        overrides = dispatch_core.DispatchOverrides(timeout=timeout) if timeout is not None else None
        registered, _ = dispatch_core.resolve_profile(profile.name, overrides)
        if registered != profile:
            raise ValueError(
                f"review profile mismatch for {profile.name}: "
                f"selected {profile.fingerprint()}, registered {registered.fingerprint()}"
            )
        result = dispatch_core.dispatch(
            profile=profile.name,
            prompt=prompt,
            context_path=context_path,
            context_manifest_path=context_manifest_path,
            output_path=output_path,
            schema=schema,
            overrides=overrides,
            # Keep the selected profile: model names are shared by profiles with
            # different auth/effort. Remapping Astra selected API/high for subscription/medium.
        )
        output_size = output_path.stat().st_size if output_path.exists() else 0
        meta_path = output_path.with_name(f"{output_path.stem}.meta.json")
        # Helper configuration exists even when bootstrap fails before transport.
        dispatch_config_auth = json.loads(meta_path.read_text()).get("auth") if meta_path.exists() else None
        exit_code = 0 if result.status in {"ok", "parse_error"} else 1
        return {
            "exit_code": exit_code,
            "size": output_size,
            "latency": result.latency,
            "error": result.error_message,
            "dispatch_config_auth": dispatch_config_auth,
            "dispatch_status": result.status,
            "error_type": result.error_type,
            "retryable": result.retryable,
            "dispatch_error_path": result.error_path,
            "dispatch_meta": str(meta_path) if meta_path.is_file() else None,
        }
    except Exception as e:
        error_msg = str(e)[:500]
        print(f"warning: llmx call failed ({profile.name}): {error_msg}", file=sys.stderr)
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0,
            "error": error_msg,
        }


def axis_output_failed(info: object) -> bool:
    """Return True when an axis failed to produce a usable review artifact."""
    if not isinstance(info, dict):
        return False
    return int(info.get("exit_code", 0)) != 0 or int(info.get("size", 0)) == 0


# Claude's safety classifiers stop a request; resending the packet to the same model fails
# again. Opus 5.6 flags more biology than 5.5, and genomics packets hit it. Same targets as
# Claude Code's fallback table (code.claude.com model-config, read 2026-12-21).
CLAUDE_REFUSAL_REROUTES = {
    "bio": "claude-opus-5",
    "cryptanalysis": "claude-opus-5-5",
    "frontier_llm": "claude-opus-5-5",
}


def claude_refusal(message: object) -> tuple[str, str] | None:
    """(category, next step) when a Claude safety classifier stopped the call, else None."""
    text = str(message or "")
    # The CLI prints prose with the category; the metered API lane reports only the stop reason.
    if "safeguards flagged" not in text and "stop_reason='refusal'" not in text:
        return None
    match = re.search(r"Details:\W*\[(\w+)\]", text)
    category = match.group(1) if match else "uncategorized"
    target = CLAUDE_REFUSAL_REROUTES.get(category)
    if target:
        return category, f"rerun this axis with --axes claude --model claude={target}"
    if category == "uncategorized":
        return category, (
            "category not reported; for a biology packet rerun with --axes claude "
            f"--model claude={CLAUDE_REFUSAL_REROUTES['bio']}"
        )
    return category, "no Claude reroute for this category; do not resend the packet unchanged"


def dispatch_failure_reason(info: dict) -> str | None:
    """Keep explicit/helper causes distinct from a successful empty response."""
    if info.get("failure_reason"):
        return str(info["failure_reason"])
    if int(info.get("exit_code", 0)) != 0:
        refusal = claude_refusal(info.get("stderr"))
        if refusal:
            return f"claude_refusal:{refusal[0]}"
        status = info.get("dispatch_status")
        if status and status not in {"ok", "parse_error"}:
            return str(status)
        return str(info.get("error_type") or "nonzero_exit")
    if int(info.get("size", 0)) == 0:
        return "empty_output"
    return None


def _retain_initial_dispatch(entry: dict) -> dict:
    """Copy evidence before the existing fallback replaces its axis artifacts."""
    initial = {**entry, "failure_reason": dispatch_failure_reason(entry)}
    for key in ("output", "dispatch_meta", "dispatch_error_path"):
        if initial.get(key) is None:
            continue
        source = Path(initial[key])
        if key == "output" and not source.exists() and int(initial["size"]) == 0:
            initial[key] = None
            continue
        raw = source.read_bytes()
        destination = source.with_name(f"{source.stem}.initial{source.suffix}")
        with destination.open("xb") as retained:
            retained.write(raw)
            retained.flush()
            os.fsync(retained.fileno())
        initial[key] = str(destination)
    return initial


def collect_dispatch_failures(
    dispatch_result: dict,
    ctx_files: dict[str, Path | ContextArtifact],
) -> list[dict[str, object]]:
    """Summarize failed axes for machine-readable failure artifacts."""
    failures: list[dict[str, object]] = []
    skip_keys = {"review_dir", "axes", "queries", "elapsed_seconds"}
    for axis, info in dispatch_result.items():
        if axis in skip_keys or not axis_output_failed(info):
            continue
        entry = dict(info)
        entry["axis"] = axis
        entry["context"] = str(context_content_path(ctx_files[axis])) if axis in ctx_files else ""
        entry["failure_reason"] = dispatch_failure_reason(entry)
        refusal = claude_refusal(entry.get("stderr"))
        if refusal:
            entry["reroute"] = refusal[1]
        failures.append(entry)
    return failures


def rerun_axis_with_fallback(
    axis: str,
    review_dir: Path,
    ctx_file: Path | ContextArtifact,
    prompt: str,
    budget: DispatchBudget | None = None,
    reason: str = "gemini_rate_limit",
) -> dict:
    """Retry the rate-limited primary Gemini (arch) axis on the cross-provider
    adversarial fallback (gpt-6.3-astra; 3.1-pro retired from
    automation). Collapses the pair to GPT for this review, but rare + reliable."""
    out_path = review_dir / f"{axis}-output.md"
    if reason == "gemini_spend_cap":
        print(
            f"[DEGRADED] {axis}: Gemini monthly spending cap reached (https://ai.studio/spend); "
            f"axis served by {GEMINI_FALLBACK_MODEL}, not {GEMINI_PRIMARY_MODEL}",
            file=sys.stderr,
        )
    else:
        print(
            f"warning: {axis} hit Gemini rate limits; retrying once on the "
            f"cross-provider fallback ({GEMINI_FALLBACK_MODEL})",
            file=sys.stderr,
        )
    profile = dispatch_core.PROFILES["gpt_general"]
    profile_timeout = _profile_resolved_timeout(profile.name)
    if budget is not None and not budget.can_start(profile_timeout):
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0,
            "error": "budget exhausted before fallback retry",
        }
    return _call_llmx(
        profile=profile,
        context_path=context_content_path(ctx_file),
        context_manifest_path=context_manifest_path(ctx_file),
        prompt=prompt,
        output_path=out_path,
        timeout=profile_timeout,
    )


def rerun_gpt_axis_via_subscription(
    axis: str,
    model: str,
    review_dir: Path,
    ctx_file: Path | ContextArtifact,
    prompt: str,
    budget: DispatchBudget | None = None,
) -> dict:
    """Retry a GPT axis that hit API billing/quota via the ChatGPT SUBSCRIPTION
    transport (llmx CLI `--subscription` -> codex-cli, $0). The default dispatch uses
    api_only=True (metered API); when that path is billing-exhausted, the paid-API
    outage would otherwise silently degrade the review to single-model. Subprocess
    (not the in-process llmx.api) because subscription routing is CLI-only. Fires only
    on failure; bounded by a timeout — if it also fails we are no worse off."""
    import subprocess

    out_path = review_dir / f"{axis}-output.md"
    print(
        f"warning: {axis} GPT API billing/quota failure; retrying once via ChatGPT "
        f"subscription (llmx --subscription, $0)",
        file=sys.stderr,
    )
    cmd = [
        "llmx",
        "chat",
        "-m",
        model,
        "--subscription",
        "-e",
        "high",
        "-f",
        str(context_content_path(ctx_file)),
        "-o",
        str(out_path),
        prompt,
    ]
    sub_timeout = 660
    if budget is not None:
        if not budget.can_start(sub_timeout):
            return {
                "exit_code": 1,
                "size": 0,
                "latency": 0,
                "error": "budget exhausted before subscription retry",
            }
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=sub_timeout)
        size = out_path.stat().st_size if out_path.exists() else 0
        ok = r.returncode == 0 and size > 0
        return {
            "exit_code": 0 if ok else 1,
            "size": size,
            "latency": 0,
            "error": None
            if ok
            else (stderr_excerpt(r.stderr, 500) or "subscription retry produced no output"),
        }
    except Exception as e:  # noqa: BLE001 — fallback must never raise into the axis loop
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0,
            "error": f"subscription retry failed: {str(e)[:300]}",
        }


# Metered fallback when the Codex plan is exhausted (llmx exit 6) on a subscription GPT
# route. Named and recorded, never silent; Sol is $2/$10 per M tokens on the API.
METERED_GPT_FALLBACK_MODEL = "gpt-6.2-sol"


def rerun_gpt_axis_via_metered_api(
    axis: str,
    review_dir: Path,
    ctx_file: Path | ContextArtifact,
    prompt: str,
    effort: str,
    timeout: int,
    budget: DispatchBudget | None = None,
) -> dict:
    """Retry an axis whose subscription GPT route hit the Codex plan limit, once,
    on the metered OpenAI API (`llmx --auth api`)."""
    import subprocess

    out_path = review_dir / f"{axis}-output.md"
    print(
        f"[DEGRADED] {axis}: Codex plan limit on the subscription route; retrying once on "
        f"the metered OpenAI API ({METERED_GPT_FALLBACK_MODEL}, llmx --auth api)",
        file=sys.stderr,
    )
    if budget is not None and not budget.can_start(timeout):
        return {"exit_code": 1, "size": 0, "latency": 0, "error": "budget exhausted before metered retry"}
    cmd = ["llmx", "chat", "--auth", "api", "-m", METERED_GPT_FALLBACK_MODEL, "-e", effort,
           "--timeout", str(timeout), "-f", str(context_content_path(ctx_file)),
           "-o", str(out_path), prompt]  # fmt: skip
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 60)
    except Exception as e:  # noqa: BLE001 — fallback must never raise into the axis loop
        return {"exit_code": 1, "size": 0, "latency": 0, "error": f"metered retry failed: {str(e)[:300]}"}
    size = out_path.stat().st_size if out_path.exists() else 0
    ok = r.returncode == 0 and size > 0
    error = None if ok else (stderr_excerpt(r.stderr, 500) or "metered retry produced no output")
    return {"exit_code": 0 if ok else 1, "size": size, "latency": 0, "error": error}


# CLI transports cannot enforce FINDING_SCHEMA, so models named the keys themselves:
# from 2026-07 most findings said file_path/proposed_fix, which every findings.json
# reader ignored (disposition "File: N/A"/"Fix: N/A", no verify anchors; 2026-10-14).
# The prompt now names the keys, shared.finding_keys maps the seen aliases back, and
# any other drift is reported instead of being read as N/A.
_FINDING_KEYS = FINDING_SCHEMA["properties"]["findings"]["items"]["required"]


def _finding_key_drift(findings: list) -> dict[str, list[str]]:
    """Keys outside the schema, and schema keys some finding lacks, after alias mapping."""
    unknown: set[str] = set()
    missing: set[str] = set()
    for finding in findings:
        if isinstance(finding, dict):
            unknown |= set(finding) - set(_FINDING_KEYS)
            missing |= set(_FINDING_KEYS) - set(finding)
    return {name: sorted(keys) for name, keys in (("unknown", unknown), ("missing", missing)) if keys}


def _subscription_extraction_prompt(prompt: str) -> str:
    """Replace transport-enforced schema with an explicit CLI-safe JSON contract."""
    return (
        prompt + '\n\nReturn ONLY a JSON object of the form {"findings": [ ... ]} with no '
        f"prose and no markdown fences. Give every finding exactly these keys: "
        f"{', '.join(_FINDING_KEYS)}."
    )


def rerun_extraction_via_subscription(
    axis: str,
    model: str,
    source_path: Path,
    prompt: str,
    extraction_path: Path,
    *,
    timeout: int = 300,
) -> dict:
    """Retry an OpenAI-provider EXTRACTION that hit API billing/quota via the ChatGPT
    SUBSCRIPTION transport (llmx CLI `--subscription` -> codex-cli, $0).

    Mirrors rerun_gpt_axis_via_subscription for the extraction stage. Without this,
    a metered-API 429 silently dropped a whole axis's findings even though the review
    prose existed (observed 2026-06-20 arc-agi: arch+gaps lost, coverage 0.5). Schema
    is not enforceable on the subscription transport, so the prompt pins the JSON
    wrapper shape and the caller's fence-stripping parser handles the text output.
    Fires only on failure; if it also fails we are no worse off."""
    import subprocess

    print(
        f"warning: {axis} extraction GPT API billing/quota failure; retrying once via "
        f"ChatGPT subscription (llmx --subscription, $0)",
        file=sys.stderr,
    )
    sub_prompt = _subscription_extraction_prompt(prompt)
    cmd = [
        "llmx",
        "chat",
        "-m",
        model,
        "--subscription",
        "-e",
        "low",
        "-f",
        str(source_path),
        "-o",
        str(extraction_path),
        sub_prompt,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        size = extraction_path.stat().st_size if extraction_path.exists() else 0
        ok = r.returncode == 0 and size > 0
        return {
            "exit_code": 0 if ok else 1,
            "size": size,
            "latency": 0,
            "error": None
            if ok
            else (stderr_excerpt(r.stderr, 500) or "subscription extraction produced no output"),
        }
    except Exception as e:  # noqa: BLE001 — fallback must never raise into the extraction loop
        return {
            "exit_code": 1,
            "size": 0,
            "latency": 0,
            "error": f"subscription extraction failed: {str(e)[:300]}",
        }


def build_context(
    review_dir: Path,
    project_dir: Path,
    context_file: Path | None,
    axis_names: list[str],
    *,
    context_file_specs: list[str] | None = None,
    budget_limit_override: int | None = None,
    premise_scout_path: Path | None = None,
    charter_anchor: bool = False,
) -> dict[str, ContextArtifact]:
    """Assemble shared context packet with goals/governance preamble.

    Context sources (additive, both may be supplied; at least one required):
      1. --context FILE — pre-assembled context file (high priority, narrative)
      2. repeated --context-file SPEC — file:range excerpts (lower priority, auxiliary)

    When both are supplied, --context becomes the "Provided Context" section and
    --context-file values become an additional "Context Files" section. Mutex relaxed 2026-05-07.
    """
    preamble_blocks, _ = build_review_preamble_blocks(project_dir, charter_anchor=charter_anchor)
    packet_sections = [PacketSection("Preamble", preamble_blocks)]

    if premise_scout_path and premise_scout_path.exists():
        packet_sections.append(
            PacketSection(
                "Premise Scout (repo-grounded)",
                [
                    TextBlock(
                        str(premise_scout_path),
                        premise_scout_path.read_text(),
                        priority=350,
                        drop_if_needed=False,
                        metadata={"path": str(premise_scout_path), "role": "premise_scout"},
                    )
                ],
            )
        )

    if context_file:
        packet_sections.append(
            PacketSection(
                "Provided Context",
                [
                    TextBlock(
                        str(context_file),
                        context_file.read_text(),
                        priority=400,
                        drop_if_needed=False,
                        metadata={"path": str(context_file)},
                    )
                ],
            )
        )
    if context_file_specs:
        file_blocks = []
        for spec_text in context_file_specs:
            spec = parse_file_spec(spec_text.strip())
            if not spec.path.is_absolute():
                spec = replace(spec, path=project_dir / spec.path)
            excerpt, truncated, omission_reason = read_file_excerpt(spec, max_chars=None)
            if omission_reason:
                raise ValueError(
                    f"declared context file {spec.display_path!r} could not be loaded: "
                    f"{omission_reason}"
                )
            file_blocks.append(
                FileBlock(
                    spec.display_path,
                    excerpt,
                    range_spec=spec.range_spec,
                    priority=40,
                    drop_if_needed=True,
                    min_chars=1_000,
                    truncated=truncated,
                    truncation_reason="file_range_excerpt" if truncated else None,
                    metadata={"path": spec.display_path},
                )
            )
        packet_sections.append(PacketSection("Context Files", file_blocks))
    if not context_file and not context_file_specs:
        packet_sections.append(
            PacketSection(
                "Provided Context",
                [TextBlock("Context", "", priority=10, drop_if_needed=True)],
            )
        )

    token_limits = [
        dispatch_core.profile_input_budget(AXES[axis]["profile"])["input_token_limit"]
        for axis in axis_names
        if dispatch_core.profile_input_budget(AXES[axis]["profile"])["input_token_limit"]
        is not None
    ]
    budget_limit = (
        budget_limit_override
        if budget_limit_override is not None
        else (min(token_limits) if token_limits else 120000)
    )
    packet = ContextPacket(
        title="Model Review Context Packet",
        sections=packet_sections,
        metadata={"Project": str(project_dir), "Axes": ",".join(axis_names)},
        budget_policy=BudgetPolicy(metric="tokens", limit=budget_limit),
    )
    packet = enforce_budget(packet, renderer="markdown").packet

    content_path = review_dir / "shared-context.md"
    manifest_path = review_dir / "shared-context.manifest.json"
    artifact = write_packet_artifact(
        packet,
        renderer="markdown",
        output_path=content_path,
        manifest_path=manifest_path,
        builder_name="model_review_context",
        builder_version="2026-04-10-v1",
    )
    if artifact.rendered_bytes > 15_000:
        print(
            f"warning: shared context {artifact.rendered_bytes} bytes "
            f"({artifact.token_estimate} tokens est.) may be large",
            file=sys.stderr,
        )
    return {
        axis: ContextArtifact(content_path=content_path, manifest_path=manifest_path)
        for axis in axis_names
    }


def _review_root(project_dir: Path) -> Path:
    """Where a review of project_dir is kept: the primary checkout when project_dir is a linked worktree.

    Lane and isolated-agent worktrees are deleted when their work lands or their agent ends, and
    .model-review is git-ignored, so no archive of git state keeps a review written there. One was
    lost that way while its landing commit still cited it (genomics d17-residue, 2026-10-26).
    Outside git, in the primary checkout, or in a bare or submodule layout, it stays project_dir.
    """

    try:
        completed = subprocess.run(
            ["git", "-C", str(project_dir), "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return project_dir
    lines = completed.stdout.splitlines()
    if completed.returncode != 0 or len(lines) != 2:
        return project_dir
    toplevel, common_dir = Path(lines[0]), Path(lines[1])
    if common_dir.name != ".git" or toplevel == common_dir.parent:
        return project_dir
    return common_dir.parent


def create_review_dir(project_dir: Path, topic: str) -> Path:
    """Create review artifacts under the target project's durable checkout, never the caller's CWD."""

    slug = slugify(topic)
    hex_id = os.urandom(3).hex()
    review_dir = _review_root(project_dir) / ".model-review" / f"{date.today().isoformat()}-{slug}-{hex_id}"
    review_dir.mkdir(parents=True, exist_ok=True)
    return review_dir


def dispatch(
    review_dir: Path,
    ctx_files: dict[str, Path],
    axis_names: list[str],
    question: str,
    has_governance: bool,
    question_overrides: dict[str, str] | None = None,
    budget: DispatchBudget | None = None,
    project_dir: Path | None = None,
    claude_api: bool = False,
) -> dict:
    """Fire N review calls in parallel (one per axis), wait, return results.

    Most axes go through llmx. Repo-workspace axes use cursor-agent ask mode so
    their file/caller premises are checked against the actual project.
    """
    today = date.today().isoformat()

    principles_instruction = {
        "arch": (
            "Where does the reviewed work violate or neglect the project's stated goals and operating principles? Which principles are well-served?"
            if has_governance
            else "No project goals/governance provided — assess internal consistency only."
        ),
        "formal": (
            "For each stated operating principle: coverage score (0-100%), specific gaps, suggested fixes."
            if has_governance
            else "No project goals/governance provided — assess internal logical consistency."
        ),
    }

    prompts: dict[str, str] = {}
    t0 = time.time()

    for axis in axis_names:
        axis_def = AXES[axis]
        axis_question = (question_overrides or {}).get(axis, question)
        prompts[axis] = axis_def["prompt"].format(
            date=today,
            question=axis_question,
            principles_instruction=principles_instruction.get(axis, ""),
        )

    def _run_axis(axis: str) -> tuple[str, dict]:
        axis_def = AXES[axis]
        profile_name = "claude_direct_review" if claude_api and axis == "claude" else str(axis_def["profile"])
        profile_def = dispatch_core.PROFILES[profile_name]
        profile_timeout = _resolved_axis_timeout(axis)
        out_path = review_dir / f"{axis}-output.md"
        if budget is not None and not budget.can_start(profile_timeout):
            return axis, _budget_skipped_axis(axis, review_dir, budget, profile_timeout)
        context_artifact = ctx_files[axis]
        if axis_needs_repo_workspace(axis):
            if project_dir is None:
                return axis, {
                    "label": axis_def["label"],
                    "requested_model": profile_def.model,
                    "model": profile_def.model,
                    "exit_code": 1,
                    "output": str(out_path),
                    "size": 0,
                    "failure_reason": "repo_workspace_requires_project_dir",
                    "stderr": "repo-grounded axis needs --project (workspace path)",
                }
            result = _call_cursor_repo_agent(
                model=profile_def.model,
                project_dir=project_dir,
                context_path=context_content_path(context_artifact),
                prompt=prompts[axis],
                output_path=out_path,
                timeout=profile_timeout,
            )
        else:
            result = _call_llmx(
                profile=profile_def,
                context_path=context_content_path(context_artifact),
                context_manifest_path=context_manifest_path(context_artifact),
                prompt=prompts[axis],
                output_path=out_path,
                timeout=profile_timeout,
            )
        entry = {
            "label": axis_def["label"],
            "requested_model": profile_def.model,
            "model": profile_def.model,
            "exit_code": result["exit_code"],
            "output": str(out_path),
            "size": result["size"],
            "requested_auth": "api" if claude_api and axis == "claude" else profile_def.auth,
            "requested_provider": profile_def.provider,
            **{key: result.get(key) for key in _DISPATCH_PROVENANCE_FIELDS},
        }
        if result.get("latency"):
            entry["latency"] = result["latency"]
        if result.get("error"):
            entry["stderr"] = result["error"]
        if axis_needs_repo_workspace(axis):
            entry["transport"] = "cursor-agent-workspace"
        # Primary Gemini axis rate-limited -> retry once with the declared fallback profile.
        if (
            not axis_needs_repo_workspace(axis)
            and profile_def.provider == "google"
            and profile_def.model == GEMINI_PRIMARY_MODEL
            and result["exit_code"] != 0
            and result.get("error")
            and any(
                m in result["error"].lower()
                for m in GEMINI_RATE_LIMIT_MARKERS + GEMINI_SPEND_CAP_MARKERS
            )
        ):
            entry["initial_dispatch"] = _retain_initial_dispatch(entry)
            entry["fallback_from"] = profile_def.model
            spend_cap = any(m in result["error"].lower() for m in GEMINI_SPEND_CAP_MARKERS)
            entry["fallback_reason"] = "gemini_spend_cap" if spend_cap else "gemini_rate_limit"
            entry["initial_exit_code"] = result["exit_code"]
            fallback_result = rerun_axis_with_fallback(
                axis,
                review_dir,
                ctx_files[axis],
                prompts[axis],
                budget=budget,
                reason=entry["fallback_reason"],
            )
            entry["model"] = GEMINI_FALLBACK_MODEL
            entry["exit_code"] = fallback_result["exit_code"]
            entry["size"] = fallback_result["size"]
            entry.update({key: fallback_result.get(key) for key in _DISPATCH_PROVENANCE_FIELDS})
            entry.pop("latency", None)
            if fallback_result.get("latency"):
                entry["latency"] = fallback_result["latency"]
            entry.pop("stderr", None)
            if fallback_result.get("error"):
                entry["stderr"] = fallback_result["error"]

        # GPT API billing/quota fallback to ChatGPT subscription (codex-cli, $0).
        # Mirrors the Gemini-Pro->Flash fallback above; fires only on failure so the
        # common path is untouched. Prevents a paid-API outage from silently
        # degrading a touches-everything review to single-model (happened 2026-05-31).
        elif (
            not axis_needs_repo_workspace(axis)
            and profile_def.provider == "openai"
            and result["exit_code"] != 0
            and result.get("error")
            and any(m in result["error"].lower() for m in GPT_QUOTA_MARKERS)
        ):
            entry["initial_dispatch"] = _retain_initial_dispatch(entry)
            entry["fallback_from"] = profile_def.model
            entry["fallback_reason"] = "gpt_api_quota"
            entry["initial_exit_code"] = result["exit_code"]
            sub_result = rerun_gpt_axis_via_subscription(
                axis,
                profile_def.model,
                review_dir,
                ctx_files[axis],
                prompts[axis],
                budget=budget,
            )
            entry["model"] = f"{profile_def.model} (subscription)"
            entry["exit_code"] = sub_result["exit_code"]
            entry["size"] = sub_result["size"]
            entry.update({key: sub_result.get(key) for key in _DISPATCH_PROVENANCE_FIELDS})
            entry.pop("latency", None)
            if sub_result.get("latency"):
                entry["latency"] = sub_result["latency"]
            entry.pop("stderr", None)
            if sub_result.get("error"):
                entry["stderr"] = sub_result["error"]

        # Codex plan exhausted on a subscription GPT route (the axis itself, or the
        # Gemini fallback target) -> one named retry on the metered API.
        served = dispatch_core.PROFILES["gpt_general"] if entry.get("fallback_reason", "").startswith("gemini") else profile_def
        if (
            not axis_needs_repo_workspace(axis)
            and served.provider == "openai"
            and served.auth == "subscription"
            and entry["exit_code"] != 0
            and _is_plan_limit(str(entry.get("stderr") or ""))
        ):
            entry["initial_dispatch"] = entry.get("initial_dispatch") or _retain_initial_dispatch(entry)
            entry["fallback_from"] = entry["model"]
            entry["fallback_reason"] = "codex_plan_limit"
            entry["initial_exit_code"] = entry.get("initial_exit_code", entry["exit_code"])
            api_result = rerun_gpt_axis_via_metered_api(
                axis, review_dir, ctx_files[axis], prompts[axis],
                effort=served.reasoning_effort or "medium",
                timeout=_profile_resolved_timeout(served.name), budget=budget,
            )  # fmt: skip
            entry["model"] = f"{METERED_GPT_FALLBACK_MODEL} (metered api)"
            entry["exit_code"] = api_result["exit_code"]
            entry["size"] = api_result["size"]
            entry.update({key: None for key in _DISPATCH_PROVENANCE_FIELDS})
            entry.pop("latency", None)
            entry.pop("stderr", None)
            if api_result.get("error"):
                entry["stderr"] = api_result["error"]

        reason = dispatch_failure_reason(entry)
        if reason is not None:
            entry["failure_reason"] = reason

        return axis, entry

    # Parallel dispatch via threads
    results: dict = {
        "review_dir": str(review_dir),
        "axes": axis_names,
        "queries": len(axis_names),
    }
    profile_wait_timeout = _parallel_dispatch_wait_default(axis_names)
    wait_timeout = (
        budget.wait_timeout(profile_wait_timeout) if budget is not None else profile_wait_timeout
    )
    with ThreadPoolExecutor(max_workers=len(axis_names)) as pool:
        futures = {pool.submit(_run_axis, axis): axis for axis in axis_names}
        try:
            for future in as_completed(futures, timeout=wait_timeout):
                axis, entry = future.result()
                results[axis] = entry
        except TimeoutError:
            # as_completed raises at iterator level when global timeout expires
            for future, axis in futures.items():
                if axis not in results:
                    results[axis] = {
                        "label": AXES[axis]["label"],
                        "requested_model": dispatch_core.PROFILES[str(AXES[axis]["profile"])].model,
                        "model": dispatch_core.PROFILES[str(AXES[axis]["profile"])].model,
                        "exit_code": 1,
                        "output": str(review_dir / f"{axis}-output.md"),
                        "size": 0,
                        "failure_reason": "thread_timeout",
                    }

    results["elapsed_seconds"] = round(time.time() - t0, 1)
    return results


def dispatch_cross_talk(
    review_dir: Path,
    ctx_files: dict[str, Path],
    axis_names: list[str],
    question: str,
    has_governance: bool,
    question_overrides: dict[str, str] | None = None,
    budget: DispatchBudget | None = None,
    project_dir: Path | None = None,
    claude_api: bool = False,
) -> dict:
    """Sequential cross-talk: structure lenses first, then mechanism with injected assumptions."""
    structure_axes, mechanism_axes, other_axes = split_axes_by_lens(axis_names)
    if not structure_axes or not mechanism_axes:
        return dispatch(
            review_dir,
            ctx_files,
            axis_names,
            question,
            has_governance,
            question_overrides,
            budget=budget,
            project_dir=project_dir,
            claude_api=claude_api,
        )

    t0 = time.time()
    results: dict = {
        "review_dir": str(review_dir),
        "axes": axis_names,
        "queries": len(axis_names),
        "cross_talk": True,
    }
    skip_keys = {"review_dir", "axes", "queries", "elapsed_seconds", "cross_talk"}

    struct_result = dispatch(
        review_dir,
        ctx_files,
        structure_axes,
        question,
        has_governance,
        question_overrides,
        budget=budget,
        project_dir=project_dir,
        claude_api=claude_api,
    )
    for key, val in struct_result.items():
        if key not in skip_keys:
            results[key] = val

    assumptions = collect_structural_assumptions(review_dir, structure_axes)
    assumptions_path = write_structural_assumptions_artifact(review_dir, assumptions)
    results["structural_assumptions"] = str(assumptions_path)
    if assumptions:
        print(
            f"Cross-talk: {len(assumptions)} structural assumptions → mechanism passes",
            file=sys.stderr,
        )
    else:
        results["cross_talk_degraded"] = True
        print(
            "warning: --cross-talk enabled but no structural assumptions parsed; "
            "mechanism passes run without injected context (cross_talk_degraded=true)",
            file=sys.stderr,
        )

    injection = format_cross_talk_injection(assumptions)
    mech_overrides = dict(question_overrides or {})
    for axis in mechanism_axes:
        base = mech_overrides.get(axis, question)
        mech_overrides[axis] = base + injection

    if mechanism_axes:
        if budget is not None and not any(
            budget.can_start(_axis_profile_timeout(axis)) for axis in mechanism_axes
        ):
            print(
                "warning: dispatch budget exhausted before mechanism cross-talk phase; "
                "skipping mechanism axes",
                file=sys.stderr,
            )
            for axis in mechanism_axes:
                results[axis] = _budget_skipped_axis(
                    axis,
                    review_dir,
                    budget,
                    _axis_profile_timeout(axis),
                )
        else:
            mech_result = dispatch(
                review_dir,
                ctx_files,
                mechanism_axes,
                question,
                has_governance,
                mech_overrides,
                budget=budget,
                project_dir=project_dir,
                claude_api=claude_api,
            )
            for key, val in mech_result.items():
                if key not in skip_keys:
                    results[key] = val

    if other_axes:
        other_result = dispatch(
            review_dir,
            ctx_files,
            other_axes,
            question,
            has_governance,
            question_overrides,
            budget=budget,
            project_dir=project_dir,
            claude_api=claude_api,
        )
        for key, val in other_result.items():
            if key not in skip_keys:
                results[key] = val

    results["elapsed_seconds"] = round(time.time() - t0, 1)
    return results


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _review_artifact_path(review_dir: Path, filename: str) -> str | None:
    path = review_dir / filename
    return str(path) if path.exists() else None


def _context_packet_summary(review_dir: Path) -> dict[str, object]:
    manifest_path = review_dir / "shared-context.manifest.json"
    manifest = _load_json(manifest_path)
    packet_metadata = manifest.get("packet_metadata") or {}
    budget_enforcement = packet_metadata.get("budget_enforcement") or {}
    return {
        "path": str(manifest_path) if manifest_path.exists() else None,
        "builder_name": manifest.get("builder_name"),
        "builder_version": manifest.get("builder_version"),
        "payload_hash": manifest.get("payload_hash"),
        "rendered_content_hash": manifest.get("rendered_content_hash"),
        "rendered_bytes": manifest.get("rendered_bytes"),
        "token_estimate": manifest.get("token_estimate"),
        "estimate_method": manifest.get("estimate_method"),
        "budget_metric": manifest.get("budget_metric"),
        "budget_limit": manifest.get("budget_limit"),
        "source_paths_count": len(manifest.get("source_paths") or []),
        "truncation_event_count": len(manifest.get("truncation_events") or []),
        "dropped_blocks": budget_enforcement.get("dropped_blocks") or [],
    }


def write_coverage_artifact(
    review_dir: Path,
    dispatch_result: dict | None = None,
    *,
    extraction_tasks: list[tuple[str, Path, str]] | None = None,
    axis_findings: dict[str, list[dict]] | None = None,
    merged_findings: list[dict] | None = None,
    disposition_path: str | None = None,
    verification_summary: dict[str, object] | None = None,
    verified_disposition_path: str | None = None,
    key_drift: dict[str, dict[str, list[str]]] | None = None,
    extraction_failures: dict[str, dict] | None = None,
    extraction_fallbacks: dict[str, dict] | None = None,
) -> Path:
    coverage_path = review_dir / "coverage.json"
    existing_payload = _load_json(coverage_path)
    requested_axes: list[str] = []
    dispatch_axes: list[dict[str, object]] = []

    if dispatch_result is not None:
        requested_axes = [
            str(axis) for axis in dispatch_result.get("axes", []) if isinstance(axis, str)
        ]
        if not requested_axes:
            requested_axes = [
                axis
                for axis, info in dispatch_result.items()
                if axis
                not in {
                    "review_dir",
                    "axes",
                    "queries",
                    "elapsed_seconds",
                    "dispatch_failures",
                    "failed_axes",
                }
                and isinstance(info, dict)
            ]
        dispatch_axes = [
            {
                "axis": axis,
                "label": info.get("label"),
                "cell": (AXIS_CELLS.get(axis) or {}).get("cell"),
                "family": (AXIS_CELLS.get(axis) or {}).get("family"),
                "lens": (AXIS_CELLS.get(axis) or {}).get("lens"),
                "requested_model": info.get("requested_model"),
                "model": info.get("model"),
                "exit_code": info.get("exit_code"),
                "output_path": info.get("output"),
                "output_bytes": info.get("size"),
                "latency_seconds": info.get("latency"),
                "fallback_from": info.get("fallback_from"),
                "fallback_reason": info.get("fallback_reason"),
            }
            for axis, info in ((axis, dispatch_result[axis]) for axis in requested_axes)
        ]

    payload = {
        "schema": COVERAGE_SCHEMA_VERSION,
        "schema_version": COVERAGE_SCHEMA_VERSION,
        "review_dir": str(review_dir),
        "artifacts": existing_payload.get("artifacts", {}),
        "context_packet": _context_packet_summary(review_dir),
        "dispatch": existing_payload.get("dispatch", {}),
        "extraction": existing_payload.get("extraction", {"enabled": False}),
        "verification": existing_payload.get("verification", {"enabled": False}),
    }

    payload["artifacts"].update(
        {
            "shared_context": _review_artifact_path(review_dir, "shared-context.md"),
            "shared_context_manifest": _review_artifact_path(
                review_dir, "shared-context.manifest.json"
            ),
            "findings": _review_artifact_path(review_dir, "findings.json"),
            "disposition": disposition_path or payload["artifacts"].get("disposition"),
            "verified_disposition": verified_disposition_path
            or payload["artifacts"].get("verified_disposition"),
        }
    )

    if dispatch_result is not None:
        payload["dispatch"] = {
            "requested_axes": requested_axes,
            "requested_axis_count": len(requested_axes),
            "axes": dispatch_axes,
            "elapsed_seconds": dispatch_result.get("elapsed_seconds"),
        }

    if extraction_tasks is not None or axis_findings is not None or merged_findings is not None:
        usable_axes = [axis for axis, _, _ in (extraction_tasks or [])]
        usable_axis_count = len(usable_axes)
        findings_before_dedup = sum(len(findings) for findings in (axis_findings or {}).values())
        payload["extraction"] = {
            "enabled": True,
            "usable_axes": usable_axes,
            "usable_axis_count": usable_axis_count,
            "axes_with_findings": list((axis_findings or {}).keys()),
            "axes_with_findings_count": len(axis_findings or {}),
            "findings_before_dedup": findings_before_dedup,
            "findings_after_dedup": len(merged_findings or []),
            "cross_model_agreements": sum(
                1 for finding in (merged_findings or []) if finding.get("cross_model")
            ),
            "findings_by_axis": {
                axis: len(findings) for axis, findings in (axis_findings or {}).items()
            },
            "coverage_ratio": round(len(axis_findings or {}) / usable_axis_count, 3)
            if usable_axis_count
            else 0.0,
            "key_drift": key_drift or {},
            "failed_axes": extraction_failures or {},
            "fallbacks": extraction_fallbacks or {},
            "status": "degraded" if extraction_failures else "ok",
        }

    if verification_summary is not None:
        payload["verification"] = {"enabled": True, **verification_summary}

    coverage_path.write_text(json.dumps(payload, indent=2) + "\n")
    return coverage_path


EXTRACTION_PROMPT = (
    "Extract every discrete recommendation, finding, or claimed bug from the review. "
    "Return JSON matching the schema. For each finding: category, severity, a one-line title, "
    "description with the reviewer's evidence, file path if cited, proposed fix, "
    "and confidence 0.0-1.0 based on specificity of evidence. "
    "SKIP confirmatory observations that merely describe correct behavior. "
    "Only extract items that propose a change, flag a problem, or claim something is wrong/missing."
)


_UNCALIBRATED_RE = re.compile(
    r"(?:"
    r"(?:≥|>=|>|at least|minimum|must exceed)\s*(\d+(?:\.\d+)?)\s*"  # op NUMBER unit
    r"(?:%|pp|percentage points?|AUPRC|AUROC|PPV|NPV|F1|AUC)"
    r"|"
    r"(?:AUPRC|AUROC|PPV|NPV|F1|AUC)\s*(?:\w+\s+)?(?:≥|>=|>)\s*(\d+(?:\.\d+)?)"  # UNIT [by] op NUMBER
    r"|"
    r"(?:≥|>=|>)\s*(\d+(?:\.\d+)?)\s*(?:%|pp)[/,]"  # ≥95%/ or ≥50%, (slash-separated thresholds)
    r")",
    re.IGNORECASE,
)

# Source indicators — if these appear near the number, it's probably calibrated
_SOURCE_INDICATORS = re.compile(
    r"(?:paper|study|benchmark|calibrat|empirical|measured|observed|from\s+\w+\s+\d{4}|"
    r"doi|PMID|arXiv|Table\s+\d|Figure\s+\d|Supplementary)",
    re.IGNORECASE,
)


def _flag_uncalibrated_thresholds(text: str) -> str:
    """Flag numeric threshold claims that lack cited sources.

    Adds [UNCALIBRATED] tag to lines with threshold operators (≥X%, PPV ≥0.8)
    that don't mention a paper, benchmark, or empirical source nearby.
    """
    lines = text.split("\n")
    flagged = []
    for line in lines:
        if _UNCALIBRATED_RE.search(line) and not _SOURCE_INDICATORS.search(line):
            if "[UNCALIBRATED]" not in line:
                line = line.rstrip() + " [UNCALIBRATED]"
        flagged.append(line)
    return "\n".join(flagged)


def extract_claims(
    review_dir: Path,
    dispatch_result: dict,
    budget: DispatchBudget | None = None,
) -> str | None:
    """Cross-family extraction: Flash extracts GPT outputs, GPT-Instant extracts Gemini outputs.

    Returns path to disposition.md, or None if no outputs to extract.
    Writes coverage.json whenever extraction tasks were attempted.
    """
    extraction_tasks: list[tuple[str, Path, str]] = []  # (axis, output_path, profile)
    skip_keys = {"review_dir", "axes", "queries", "elapsed_seconds"}

    for axis, info in dispatch_result.items():
        if axis in skip_keys or not isinstance(info, dict):
            continue
        if info.get("size", 0) == 0:
            continue

        output_path = Path(info["output"])
        if not output_path.exists():
            continue

        model = info.get("model", "")

        # Cross-family: Gemini outputs → GPT extraction, GPT outputs → Gemini Flash extraction
        if "gemini" in model.lower():
            extraction_tasks.append((axis, output_path, "gpt_general"))
        else:
            extraction_tasks.append((axis, output_path, "fast_extract"))

    if not extraction_tasks:
        return None

    print(
        f"Extracting claims from {len(extraction_tasks)} outputs...",
        file=sys.stderr,
    )

    key_drift: dict[str, dict[str, list[str]]] = {}
    extraction_failures: dict[str, dict] = {}
    extraction_fallbacks: dict[str, dict] = {}

    def _fail(axis: str, error_type: str, error: object, extraction_path: Path) -> tuple[str, None]:
        error_path = extraction_path.with_name(f"{extraction_path.stem}.error.json")
        extraction_failures[axis] = {
            "error_type": error_type,
            "error": str(error or "")[:300],
            "error_path": str(error_path) if error_path.exists() else None,
            "axis_output": str({task_axis: out for task_axis, out, _ in extraction_tasks}[axis]),
        }
        return axis, None

    def _extract_one(task: tuple[str, Path, str]) -> tuple[str, list[dict] | None]:
        axis, output_path, profile = task
        profile_def = dispatch_core.PROFILES[profile]
        profile_timeout = _profile_resolved_timeout(profile)
        if budget is not None and not budget.can_start(profile_timeout):
            print(
                f"warning: extraction for {axis} skipped — "
                f"{profile_timeout}s needed, {budget.remaining():.0f}s left",
                file=sys.stderr,
            )
            return _fail(axis, "budget", "extraction skipped: wall budget", review_dir / f"{axis}-extraction.json")
        extraction_path = review_dir / f"{axis}-extraction.json"
        subscription_transport = profile_def.auth == "subscription"
        extraction_prompt = (
            _subscription_extraction_prompt(EXTRACTION_PROMPT)
            if subscription_transport
            else EXTRACTION_PROMPT
        )
        result = _call_llmx(
            profile=profile_def,
            context_path=output_path,
            context_manifest_path=None,
            prompt=extraction_prompt,
            output_path=extraction_path,
            # CLI transports cannot enforce a response schema. They receive the
            # same JSON-only contract in prompt form and are parsed locally below.
            schema=None if subscription_transport else FINDING_SCHEMA,
            timeout=profile_timeout,
        )
        # GPT API billing/quota fallback to ChatGPT subscription ($0). Mirrors the
        # review-dispatch fallback; without it a metered-API 429 drops the whole axis
        # even though the review prose exists (2026-06-20 arc-agi: coverage 0.5).
        if (
            result["exit_code"] != 0
            and profile_def.provider == "openai"
            and result.get("error")
            and any(m in result["error"].lower() for m in GPT_QUOTA_MARKERS)
        ):
            result = rerun_extraction_via_subscription(
                axis,
                profile_def.model,
                output_path,
                EXTRACTION_PROMPT,
                extraction_path,
                timeout=profile_timeout,
            )
        # Codex subscription plan limit: the lane above IS the subscription, so retry
        # once on the Claude subscription (never anthropic-direct). Recorded as a
        # fallback, never a silent swap (2026-10-30: quota-failed extraction read as
        # "Findings: 0").
        if (
            result["exit_code"] != 0
            and profile_def.provider == "openai"
            and subscription_transport
            and (
                result.get("error_type") == "quota"
                or any(m in str(result.get("error") or "").lower() for m in GPT_QUOTA_MARKERS)
            )
        ):
            print(
                f"warning: {axis} extraction hit the codex plan limit; retrying once via "
                f"Claude subscription (claude_review)",
                file=sys.stderr,
            )
            first_error = result
            fallback_profile = dispatch_core.PROFILES["claude_review"]
            result = _call_llmx(
                profile=fallback_profile,
                context_path=output_path,
                context_manifest_path=None,
                prompt=extraction_prompt,
                output_path=extraction_path,
                schema=None,
                timeout=1800,
            )
            fallback = {
                "fallback_from": profile,
                "fallback_to": fallback_profile.name,
                "fallback_reason": "codex_plan_limit",
                "first_error": str(first_error.get("error") or "")[:300],
                "succeeded": result["exit_code"] == 0,
            }
            extraction_fallbacks[axis] = fallback
            meta_path = extraction_path.with_name(f"{extraction_path.stem}.meta.json")
            try:
                meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
            except json.JSONDecodeError:
                meta = {}
            meta.update(fallback)
            meta_path.write_text(json.dumps(meta, indent=2) + "\n")
        if result["exit_code"] != 0:
            print(
                f"warning: extraction for {axis} failed: {result.get('error', 'unknown')}",
                file=sys.stderr,
            )
            return _fail(
                axis, str(result.get("error_type") or "nonzero_exit"), result.get("error"), extraction_path
            )
        if result["size"] > 0:
            try:
                raw = extraction_path.read_text().strip()
                # Strip markdown fences (```json ... ```) that models sometimes add
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*\n?", "", raw)
                    raw = re.sub(r"\n?```\s*$", "", raw)
                data = json.loads(raw)
                findings = data.get("findings", [])
                if isinstance(findings, list):
                    for finding in findings:
                        if isinstance(finding, dict):
                            normalize_finding_keys(finding)
                    drift = _finding_key_drift(findings)
                    if drift:
                        key_drift[axis] = drift
                        print(
                            f"warning: extraction for {axis} is off the finding schema: {drift}",
                            file=sys.stderr,
                        )
                return axis, findings
            except (json.JSONDecodeError, KeyError) as e:
                print(
                    f"warning: extraction for {axis} returned invalid JSON: {e}",
                    file=sys.stderr,
                )
                return _fail(axis, "invalid_json", e, extraction_path)
        print(f"warning: extraction for {axis} produced empty output", file=sys.stderr)
        return _fail(axis, "empty_output", "extraction produced empty output", extraction_path)

    # Parallel extraction
    axis_findings: dict[str, list[dict]] = {}
    with ThreadPoolExecutor(max_workers=len(extraction_tasks)) as pool:
        for axis, findings in pool.map(_extract_one, extraction_tasks):
            if findings:
                axis_findings[axis] = findings

    if not axis_findings:
        write_coverage_artifact(
            review_dir,
            dispatch_result,
            extraction_tasks=extraction_tasks,
            axis_findings={},
            merged_findings=[],
            key_drift=key_drift,
            extraction_failures=extraction_failures,
            extraction_fallbacks=extraction_fallbacks,
        )
        return None

    # Merge findings across axes — keyword overlap for cross-model dedup
    def _fingerprint(f: dict) -> set[str]:
        """Extract significant keywords for fuzzy matching."""
        text = f"{f.get('title', '')} {f.get('file', '')} {f.get('description', '')[:200]}"
        words = set(re.findall(r"[a-z_]{4,}", text.lower()))
        # Remove common stop-words that inflate false matches
        words -= {
            "this",
            "that",
            "with",
            "from",
            "should",
            "could",
            "would",
            "does",
            "have",
            "will",
            "also",
            "been",
        }
        return words

    merged_findings: list[dict] = []
    seen: list[tuple[set[str], dict]] = []  # (keywords, finding)
    for axis, findings in axis_findings.items():
        source_label = dispatch_result[axis].get("label", axis)
        source_model = dispatch_result[axis].get("model", "unknown")
        for f in findings:
            f["source_axis"] = axis
            f["source_model"] = source_model
            f["source_label"] = source_label
            fp = _fingerprint(f)
            # Check for overlap with existing findings (keyword Jaccard).
            matched = False
            for existing_fp, existing in seen:
                if (
                    len(fp & existing_fp) > 0
                    and len(fp & existing_fp) / len(fp | existing_fp)
                    > CROSS_MODEL_JACCARD_THRESHOLD
                ):
                    existing.setdefault("also_found_by", []).append(source_label)
                    existing["cross_model"] = True
                    existing["confidence"] = min(1.0, existing.get("confidence", 0.5) + 0.2)
                    matched = True
                    break
            if not matched:
                seen.append((fp, f))
                merged_findings.append(f)

    # Sort: cross-model agreements first, then by severity, then confidence
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    merged_findings.sort(
        key=lambda f: (
            0 if f.get("cross_model") else 1,
            severity_order.get(f.get("severity", "low"), 3),
            -(f.get("confidence", 0)),
        )
    )

    # Renumber
    for i, f in enumerate(merged_findings, 1):
        f["id"] = i

    # Write structured JSON
    structured_path = review_dir / "findings.json"
    structured_path.write_text(json.dumps({"findings": merged_findings}, indent=2) + "\n")

    # Write human-readable disposition
    extractions: list[str] = []
    for f in merged_findings:
        source = f.get("source_label", "unknown")
        also = f.get("also_found_by", [])
        agreement = f" **[CROSS-MODEL: also {', '.join(also)}]**" if also else ""
        conf = f.get("confidence", 0)
        extractions.append(
            f"{f['id']}. **[{f.get('severity', '?').upper()}]** {f.get('title', '?')}{agreement}\n"
            f"   Category: {f.get('category', '?')} | Confidence: {conf:.1f} | Source: {source}\n"
            f"   {f.get('description', '')}\n"
            f"   File: {f.get('file', 'N/A')}\n"
            f"   Fix: {f.get('fix', 'N/A')}"
        )

    if not extractions:
        return None

    disposition = review_dir / "disposition.md"
    merged = "\n\n---\n\n".join(extractions)

    # Flag uncalibrated thresholds — numeric claims without cited sources
    merged = _flag_uncalibrated_thresholds(merged)

    response_template = (
        "\n\n---\n\n"
        "## Agent Response (fill before implementing)\n\n"
        "### Where I disagree with the disposition:\n"
        '<!-- "Nowhere" is valid. Don\'t invent disagreements. -->\n\n\n'
        "### Context I had that the models didn't:\n"
        "<!-- If context file was comprehensive, say so. -->\n\n"
    )
    cross_model_count = sum(1 for f in merged_findings if f.get("cross_model"))
    drift_note = (
        "**Extraction off the finding schema** (missing keys read as N/A): "
        + "; ".join(f"{axis} {drift}" for axis, drift in sorted(key_drift.items()))
        + "\n"
        if key_drift
        else ""
    )
    header = (
        f"# Review Findings — {date.today().isoformat()}\n\n"
        f"**{len(merged_findings)} findings** from {len(axis_findings)} axes"
        f" ({cross_model_count} cross-model agreements)\n"
        f"{drift_note}"
        f"Structured data: `findings.json`\n\n"
    )
    disposition.write_text(header + merged + response_template)
    write_coverage_artifact(
        review_dir,
        dispatch_result,
        extraction_tasks=extraction_tasks,
        axis_findings=axis_findings,
        merged_findings=merged_findings,
        disposition_path=str(disposition),
        key_drift=key_drift,
        extraction_failures=extraction_failures,
        extraction_fallbacks=extraction_fallbacks,
    )
    return str(disposition)


def _case_fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _folds_case(root: Path) -> bool:
    """Whether root's filesystem treats names that differ in case as one (APFS by default)."""
    try:
        with os.scandir(root) as entries:
            name = next((e.name for e in entries if e.name.swapcase() != e.name), None)
        if name is None:
            return False
        return os.path.samestat(os.lstat(root / name), os.lstat(root / name.swapcase()))
    except OSError:
        return False


class _TreeIndex:
    """Entries under root from one walk, answering rglob() for a literal pattern as pathlib
    3.13 does: "**" does not enter symlinked directories but literal segments do, names
    match by the filesystem's case rules, and a hit is spelled as the pattern. Wildcard and
    dot patterns go to Path.rglob.

    Directories prune() accepts are listed but not entered; they are kept in .pruned, and
    an index over them (tops=...) answers for them when it is needed.

    verify_claims ran one rglob walk per reference and re-read every source file per code
    symbol: 529 s for a 66-reference genomics review of a 494k-entry tree (2026-10-14).
    """

    def __init__(self, root: Path, tops: list[str] | None = None, prune=None) -> None:
        self.root = root
        self.depth = len(str(root).split(os.sep))
        self.names: dict[str, list[str]] = {}
        self.links: list[list[str]] = []
        self.pruned: list[str] = []
        for top in [str(root)] if tops is None else tops:
            for dirpath, dirnames, filenames in os.walk(top):
                kept = []
                for name in dirnames:
                    path = os.path.join(dirpath, name)
                    if os.path.islink(path):
                        self.links.append(dirpath.split(os.sep) + [name])
                    elif prune and prune(path):
                        self.pruned.append(path)
                        continue
                    kept.append(name)
                for name in (*dirnames, *filenames):
                    self.names.setdefault(name, []).append(dirpath)
                dirnames[:] = kept
        self.fold = _case_fold if _folds_case(root) else None
        self.folded: dict[str, list[str]] = {}
        if self.fold:
            for name in self.names:
                self.folded.setdefault(self.fold(name), []).append(name)

    def _ends_with(self, segs: list[str], dirs: list[str]) -> bool:
        """segs ends with dirs, and the matched segments lie below the root."""
        if len(segs) - len(dirs) < self.depth:
            return False
        tail = segs[len(segs) - len(dirs) :]
        if self.fold is None:
            return tail == dirs
        return [self.fold(seg) for seg in tail] == [self.fold(d) for d in dirs]

    def rglob(self, pattern: str) -> list[Path]:
        parts = pattern.split("/")
        if any(p in ("", ".", "..") or any(c in p for c in "*?[") for p in parts):
            return list(self.root.rglob(pattern))
        *dirs, leaf = parts
        if self.fold:
            names = self.folded.get(self.fold(leaf), [])
        else:
            names = [leaf] if leaf in self.names else []
        hits: list[Path] = []
        for name in names:
            for dirpath in self.names[name]:
                segs = dirpath.split(os.sep)
                if self._ends_with(segs, dirs):
                    hits.append(Path(os.sep.join(segs[: len(segs) - len(dirs)]), *parts))
        # A literal segment may be a symlinked directory, which the walk did not enter.
        for link in self.links:
            for k in range(1, len(dirs) + 1):
                if self._ends_with(link, dirs[:k]):
                    candidate = Path(os.sep.join(link[: len(link) - k]), *parts)
                    if os.path.lexists(candidate):
                        hits.append(candidate)
        return hits

    def suffixed(self, suffix_glob: str) -> list[Path]:
        """rglob(suffix_glob) for one "*.ext" segment, case-sensitive as pathlib matches it."""
        return [
            Path(dirpath, name)
            for name, dirpaths in self.names.items()
            if fnmatch.fnmatchcase(name, suffix_glob)
            for dirpath in dirpaths
        ]


def verify_claims(
    review_dir: Path,
    disposition_path: str,
    project_dir: Path,
    sibling_roots: list[Path] | None = None,
) -> str:
    """Verify extracted claims against the actual codebase.

    Checks if cited files and symbols exist. Grades each claim:
    - CONFIRMED: a cited file/symbol was found and a claim anchor appears in it
    - CORRECTED: as CONFIRMED, but a cited line lies beyond the file's end
    - HALLUCINATED: a cited file exists nowhere: not in the project (live tree or a cache
      copy), the packet, a repo it names next to the project, or the reviewed context
    - INCONCLUSIVE: no checkable reference, or one that is ambiguous, binary, named only
      in the context or the fix, or found only in a cache copy

    Returns path to verified-disposition.md.
    """
    sibling_roots = sibling_roots or []
    disposition_text = Path(disposition_path).read_text()

    def _parse_disposition_claims() -> list[dict[str, object]]:
        parsed_claims: list[dict[str, object]] = []
        current_section = ""
        current_claim: dict[str, object] | None = None
        current_lines: list[str] = []
        for raw_line in disposition_text.splitlines():
            line = raw_line.rstrip()
            section_match = re.match(r"^##\s+(.+)", line)
            if section_match:
                if current_claim is not None:
                    current_claim["body"] = "\n".join(current_lines).strip()
                    parsed_claims.append(current_claim)
                    current_claim = None
                    current_lines = []
                current_section = section_match.group(1).strip()
                if current_section.lower().startswith("agent response"):
                    break
                continue
            if line.strip() == "---":
                if current_claim is not None:
                    current_claim["body"] = "\n".join(current_lines).strip()
                    parsed_claims.append(current_claim)
                    current_claim = None
                    current_lines = []
                continue
            claim_match = re.match(r"^(\d+)\.\s+(.+)", line.strip())
            if claim_match:
                if current_claim is not None:
                    current_claim["body"] = "\n".join(current_lines).strip()
                    parsed_claims.append(current_claim)
                current_claim = {
                    "num": int(claim_match.group(1)),
                    "text": claim_match.group(2),
                    "section": current_section,
                }
                current_lines = [line.strip()]
                continue
            if current_claim is not None:
                current_lines.append(line)

        if current_claim is not None:
            current_claim["body"] = "\n".join(current_lines).strip()
            parsed_claims.append(current_claim)
        return parsed_claims

    def _parse_structured_claims() -> list[dict[str, object]]:
        findings_path = review_dir / "findings.json"
        data = _load_json(findings_path)
        findings = data.get("findings")
        if not isinstance(findings, list):
            return []
        structured_claims: list[dict[str, object]] = []
        for index, finding in enumerate(findings, 1):
            if not isinstance(finding, dict):
                continue
            finding = normalize_finding_keys(dict(finding))  # findings.json saved pre-fix
            title = str(finding.get("title", "") or "").strip()
            description = str(finding.get("description", "") or "").strip()
            file_path = str(finding.get("file", "") or "").strip()
            line_number = finding.get("line", 0)
            fix_text = str(finding.get("fix", "") or "").strip()
            body_lines = [
                title,
                f"Description: {description}" if description else "",
                f"File: {file_path}:{line_number}"
                if file_path and isinstance(line_number, int) and line_number > 0
                else (f"File: {file_path}" if file_path else ""),
                f"Fix: {fix_text}" if fix_text else "",
            ]
            structured_claims.append(
                {
                    "num": int(finding.get("id", index) or index),
                    "text": title or description or f"Finding {index}",
                    "section": "Structured Findings",
                    "body": "\n".join(line for line in body_lines if line),
                    "file": file_path,
                    "line": line_number if isinstance(line_number, int) else 0,
                    "description": description,
                    "fix": fix_text,
                }
            )
        return structured_claims

    def _extract_code_anchors(*texts: str) -> list[str]:
        anchors: list[str] = []
        seen: set[str] = set()
        patterns = [
            re.compile(r"`([^`]+)`"),
            re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*\(\))"),
            re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*__[A-Za-z0-9_]+)\b"),
            re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*_[A-Za-z0-9_]+)\b"),
            re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*)\b"),
        ]
        generic = {
            "review",
            "finding",
            "findings",
            "description",
            "category",
            "confidence",
            "source",
            "file",
            "fix",
            "error",
            "warning",
            "coverage",
            "json",
            "path",
            "model",
            "script",
            "line",
            "claim",
            "claims",
        }
        for text in texts:
            for pattern in patterns:
                for match in pattern.findall(text):
                    anchor = str(match).strip("`").strip()
                    normalized = anchor.replace("()", "")
                    if len(normalized) < 3:
                        continue
                    if normalized.lower() in generic:
                        continue
                    if normalized not in seen:
                        seen.add(normalized)
                        anchors.append(normalized)
        return anchors

    # Extension-swap fallbacks — models frequently hallucinate these when
    # citing data/config files. Order reflects observed frequency: GPT
    # and Gemini both emit ``.js`` where ``.json`` was meant, and there's
    # a similar ``.yml`` ⇄ ``.yaml`` ambiguity. Known issue logged at
    # /Users/alien/.claude/skills/critique/references/known-issues.md
    # (2026-04-16 entry).
    _FUZZY_EXT_ALIASES = {
        ".js": (".json",),
        ".jsn": (".json",),
        ".yml": (".yaml",),
        ".yaml": (".yml",),
        ".ts": (".tsx",),
        ".jsx": (".tsx",),
    }

    # Inflated HALLUCINATED rate (~30-40% in genomics reviews 2026-04-25/26)
    # came from two resolver gaps:
    #   1. rglob() walked .claude/worktrees/ and returned 4× duplicates for
    #      every file → "ambiguous" → discarded.
    #   2. Path-prefixed references like "scripts/controller_reconcile.py"
    #      missed when the actual file is at scripts/orchestrator/
    #      controller_reconcile.py — rglob with path-separator does
    #      suffix-match, not basename-match.
    # Fix: exclude cruft dirs from candidates; fall back to basename-only
    # search when a path-prefixed reference fails.
    _CRUFT_DIRS = (
        ".claude/worktrees",
        ".claude/cache",
        ".git",
        "__pycache__",
        "node_modules",
        ".venv",
        ".uv-cache",
        "vendors",
        ".pytest_cache",
        ".ruff_cache",
        ".model-review",
        ".tasks",
        "node_modules",
        "build",
        "dist",
    )

    def _cruft_dir(p: Path | str, root: Path | None = None) -> str | None:
        """The cruft dir holding p, judged below the search root: a review run from inside a
        worktree searches a live tree, not ".claude/worktrees" cruft."""
        s, base = str(p), str(root or project_dir)
        s = s[len(base) :] if s.startswith(base + os.sep) else s
        return next((d for d in _CRUFT_DIRS if f"/{d}/" in s or s.endswith(f"/{d}")), None)

    def _is_cruft(p: Path, root: Path | None = None) -> bool:
        return _cruft_dir(p, root) is not None

    def _filtered_rglob(pattern: str, root: Path | None = None) -> list[Path]:
        # rglob() rejects non-relative patterns — py3.13 raises NotImplementedError.
        # Findings frequently cite a leading-slash repo path ("/eval/SKILL.md") or an
        # absolute path; normalize to relative so basename/suffix matching still runs.
        # (A genuine absolute path that exists is already resolved by the exact-existence
        # check in _resolve_reference before this is reached.)
        pattern = pattern.lstrip("/")
        if not pattern:
            return []
        root = root or project_dir
        return [p for p in _index(root).rglob(pattern) if not _is_cruft(p, root)]

    def _cruft_rglob(pattern: str) -> list[Path]:
        """rglob hits inside the cruft dirs, walked only when a reference is missing."""
        pattern = pattern.lstrip("/")
        if not pattern:
            return []
        live = _index(project_dir)
        if project_dir not in _cruft_indexes:
            _cruft_indexes[project_dir] = _TreeIndex(project_dir, tops=live.pruned)
        return [p for p in live.rglob(pattern) if _is_cruft(p)] + _cruft_indexes[project_dir].rglob(
            pattern
        )

    _indexes: dict[Path, _TreeIndex] = {}
    _cruft_indexes: dict[Path, _TreeIndex] = {}

    def _index(root: Path) -> _TreeIndex:
        if root not in _indexes:
            _indexes[root] = _TreeIndex(root, prune=lambda path: _cruft_dir(path, root) is not None)
        return _indexes[root]

    _definitions: dict[Path, dict[str, Path]] = {}

    def _defined_in(root: Path) -> dict[str, Path]:
        """The first file under root defining each def/class name; each source is read once."""
        if root not in _definitions:
            names: dict[str, Path] = {}
            for ext in ("*.py", "*.ts", "*.tsx", "*.js"):
                for p in _index(root).suffixed(ext):
                    if _is_cruft(p, root):
                        continue
                    try:
                        text = p.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    for name in _DEF_NAME.findall(text):
                        names.setdefault(name, p)
            _definitions[root] = names
        return _definitions[root]

    # A def/class line names its symbol. Before 2026-10-14 the symbol fallback walked the
    # tree and re-read every source file once per symbol.
    _DEF_NAME = re.compile(r"^[ \t]*(?:async\s+def|def|class)\s+(\w+)", re.M)

    _TEXT_VERIFY_SUFFIXES = {
        ".cfg",
        ".clj",
        ".cljc",
        ".cljs",
        ".css",
        ".edn",
        ".html",
        ".js",
        ".json",
        ".md",
        ".py",
        ".rs",
        ".sh",
        ".sql",
        ".toml",
        ".ts",
        ".tsx",
        ".yaml",
        ".yml",
    }

    def _is_text_verifiable(path: Path) -> bool:
        return path.suffix.lower() in _TEXT_VERIFY_SUFFIXES

    # Files handed to the reviewers in the packet are grounded even inside a cruft dir
    # (the review's own .model-review/<run>/premise-scout.md) or outside project_dir.
    # Before this, citing them read as HALLUCINATED (2026-10-14, immigration-research).
    _packet_sources = [
        Path(p)
        for p in _load_json(review_dir / "shared-context.manifest.json").get("source_paths") or []
        if isinstance(p, str) and p
    ]

    # URLs, placeholders ("<hash>.json", "$PIN/raw/x.sql", "run_fail_...json") and globs
    # ("results/*/receipt.json", "*.report.json") name no checkable file: skip them rather
    # than report them missing (2026-10-14). Bold markers ("**a.py**") are not globs, and a
    # lowercase "$lib/x.ts" is an import alias for lib/x.ts, not a shell variable.
    _NOT_A_PATH = re.compile(r"://|\$\{|\$[A-Z_]|<[^<>\s]*>|\{[^{}\s]*\}|\w\.{3}\w|\*/|/\*|\*\.\w|\w\*[\w.]")

    # A path the reviewed plan or context names but that is not on disk (a file the plan
    # proposes, a path moved since) was not invented by the reviewer: unverifiable, not
    # HALLUCINATED. Only the Provided Context / Context Files sections count, not the
    # preamble or the premise scout (2026-10-14).
    _packet_text = ""
    if (review_dir / "shared-context.md").is_file():
        _packet_text = (review_dir / "shared-context.md").read_text(encoding="utf-8", errors="replace")
    _context_start = re.search(r"(?m)^## (?:Provided Context|Context Files)[ \t]*$", _packet_text)
    _context_text = _packet_text[_context_start.start() :] if _context_start else ""

    def _named_in_context(filepath: str) -> bool:
        name = re.sub(r"^(?:~|\.)?/+", "", filepath)
        return bool(name) and re.search(
            r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", _context_text
        ) is not None

    _project_prefixes = {f"{project_dir}/", f"{project_dir.resolve()}/"}

    def _resolve_reference(filepath: str) -> tuple[str, Path | None, str]:
        # A leading "/" may be a repo-relative path, and "~/" is the home directory.
        exact_paths = [project_dir / filepath, project_dir / filepath.lstrip("/")]
        if filepath.startswith("~/"):
            exact_paths.append(Path(filepath).expanduser())
        for exact_path in exact_paths:
            if exact_path.exists():
                return "exact", exact_path, filepath
        # Search an absolute or ~/ path inside the project by its project-relative part, so
        # a deleted file can still be named in the context or found in a cache copy.
        expanded = os.path.expanduser(filepath)
        search = next(
            (expanded[len(prefix) :] for prefix in _project_prefixes if expanded.startswith(prefix)),
            filepath,
        )
        # "<repo>/path" names a file in that repo next to the project: "spaced/src/x.ts"
        # from inside spaced, "anki/scripts/y.py" from a sibling (2026-10-14).
        head_segment = search.lstrip("/").split("/", 1)[0]
        if "/" in search.lstrip("/") and (project_dir.parent / head_segment).is_dir():
            prefixed = project_dir.parent / search.lstrip("/")
            if prefixed.exists():
                return "exact_sibling", prefixed, filepath
        candidates = _filtered_rglob(search)
        if len(candidates) == 1:
            return "basename", candidates[0], filepath
        if len(candidates) > 1:
            return "ambiguous", None, filepath
        filepath = search
        relative = filepath.lstrip("/")
        packet_hits = [
            p
            for p in _packet_sources
            if (p.as_posix() == filepath or p.as_posix().endswith("/" + relative)) and p.exists()
        ]
        if len(packet_hits) == 1:
            return "packet", packet_hits[0], filepath
        if len(packet_hits) > 1:
            return "ambiguous", None, filepath

        # Path-prefixed reference (e.g. "scripts/foo.py") missed because the
        # file actually lives deeper (e.g. "scripts/orchestrator/foo.py").
        # Fall back to basename-only search.
        if "/" in filepath:
            basename = filepath.rsplit("/", 1)[1]
            base_candidates = _filtered_rglob(basename)
            if len(base_candidates) == 1:
                return "basename_prefix_drop", base_candidates[0], filepath

        # No direct hit — try extension-swap aliases before declaring missing.
        suffix = Path(filepath).suffix
        for alt_ext in _FUZZY_EXT_ALIASES.get(suffix, ()):
            alt_filepath = filepath[: -len(suffix)] + alt_ext if suffix else filepath + alt_ext
            alt_exact = project_dir / alt_filepath
            if alt_exact.exists():
                return "exact_extswap", alt_exact, alt_filepath
            alt_candidates = _filtered_rglob(alt_filepath)
            if len(alt_candidates) == 1:
                return "basename_extswap", alt_candidates[0], alt_filepath

        # Cross-repo: the referenced file may live in a SIBLING repo (e.g. a
        # genomics<->phenome bridge review where half the diff is in phenome).
        # Resolving only against project_dir marks every sibling-repo anchor
        # HALLUCINATED — the dominant false negative on cross-repo packets (a
        # 5-axis bridge review hit 50.8% "hallucinated", burying 2 real bugs).
        # Roots are passed explicitly via --sibling-roots (no auto-scan cost).
        for root in sibling_roots:
            for sibling_path in (root / filepath, root / relative):
                if sibling_path.exists():
                    return "exact_sibling", sibling_path, filepath
        if sibling_roots:
            basename = filepath.rsplit("/", 1)[1] if "/" in filepath else filepath
            sib_hits: list[Path] = []
            for root in sibling_roots:
                sib_hits.extend(_filtered_rglob(basename, root))
            if len(sib_hits) == 1:
                return "basename_sibling", sib_hits[0], filepath

        # Code-SYMBOL reference cited as if it were a file (e.g.
        # "GenomeObserver.observe()", "_VcfRecord", "parse_variant_key()").
        # These are not files, so every branch above misses and the finding gets
        # marked HALLUCINATED — the 3rd anchor-inflation class (after .js/.json
        # ext-swap and cross-repo siblings). A 38%-"hallucinated" genomics close
        # was really ~10%; the rest were real findings citing real symbols.
        # Resolve by grepping source for the definition.
        sym = filepath.strip()
        if sym.endswith("()"):
            sym = sym[:-2]
        if Path(sym).suffix.lower() not in _TEXT_VERIFY_SUFFIXES and re.fullmatch(
            r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", sym
        ):
            leaf = sym.rsplit(".", 1)[-1]
            sym_hits: list[Path] = []
            for root in (project_dir, *sibling_roots):
                if leaf in _defined_in(root):
                    sym_hits.append(_defined_in(root)[leaf])
                    break
            if sym_hits:
                # Any definition hit means the symbol is real (not a hallucinated
                # file). Multiple hits → pick the first; the goal is "this citation
                # is grounded," not pinpointing one of N overloads.
                return "symbol_def", sym_hits[0], filepath
            # A module name ("modal_bam_cache", "infra_usage_check._count_x") names a
            # <module>.py, which the def grep cannot see (2026-10-14).
            parts = sym.split(".")
            module_paths = ["/".join(parts) + ".py"]
            if len(parts) > 1:
                module_paths.append("/".join(parts[:-1]) + ".py")
            for module_path in module_paths:
                module_hits = _filtered_rglob(module_path)
                if len(module_hits) == 1:
                    return "module", module_hits[0], filepath
                if len(module_hits) > 1:
                    return "ambiguous", None, filepath

        # A file found only in a worktree, cache or dependency copy exists; it is not the
        # live tree, so it neither confirms nor counts as invented (2026-10-14).
        cruft_hits = _cruft_rglob(filepath)
        if cruft_hits:
            return "cruft_only", None, ", ".join(sorted({str(_cruft_dir(p)) for p in cruft_hits}))
        if _named_in_context(filepath):
            return "context_named", None, filepath
        return "missing", None, filepath

    claims: list[dict[str, object]] = _parse_structured_claims() or _parse_disposition_claims()

    if not claims:
        print("No numbered claims found in disposition.", file=sys.stderr)
        return disposition_path

    # Verify each claim
    verified: list[dict] = []
    for claim in claims:
        claim_text = str(claim["text"])
        body_text = str(claim.get("body", claim_text))
        verdict = "INCONCLUSIVE"
        notes: list[str] = []

        structured_file = str(claim.get("file", "") or "").strip()
        structured_line = int(claim.get("line", 0) or 0)
        # The structured field is free text ("RESULT.md:595", "a.md; b.md", "FAQ 2"): take a
        # trailing :line, and leave lists and prose to the regex, which also reads the body's
        # "File:" line (2026-10-14).
        located = re.fullmatch(r"(.+?):(\d+)(?:\s*[-–,:]\s*\d+)*", structured_file)
        if located:
            structured_file = located.group(1)
            structured_line = structured_line or int(located.group(2))
        structured_file = re.sub(r"^\$(?=[a-z]\w*/)", "", structured_file)  # "$lib/x.ts"
        if re.search(r"[\s;,]", structured_file) or _NOT_A_PATH.search(structured_file):
            structured_file = ""
        file_refs = []
        if structured_file:
            file_refs.append((structured_file, str(structured_line) if structured_line > 0 else ""))
        # (?!\w): the extension must end the name. Without it "model.json" was captured
        # as "model.js" and read as HALLUCINATED (2026-10-14); tsx/cljs keep those refs whole.
        # The optional prefix keeps "/abs", "~/", "./", "../" and ".claude/" whole instead of
        # a relative "Users/..." or "claude/..." miss, and a digit may lead ("2026-09-27-x.md"
        # was captured as "x.md").
        def _body_refs(text: str) -> list[tuple[str, str]]:
            return re.findall(
                r"`?((?:~/|\.\.?/|/|(?<![\w.])\.(?=\w))?\w[\w/.-]*\.(?:py|rs|js|ts|tsx|md|sh|json|yaml|yml|toml|cfg|sql|html|css|clj|cljc|cljs|edn)(?!\w))(?::(\d+))?`?",
                re.sub(r"\S*(?:" + _NOT_A_PATH.pattern + r")\S*", " ", text),
            )

        # The fix closes the body. A path only it names ("Add tests/test_x.py") is usually a
        # file to create, so a missing one is not evidence of invention (2026-10-14).
        cited_refs = _body_refs(re.split(r"(?m)^\s*Fix:", body_text, maxsplit=1)[0])
        fix_refs = _body_refs(body_text)
        fix_only = {path for path, _ in fix_refs} - {path for path, _ in cited_refs} - {structured_file}
        file_refs.extend(cited_refs + fix_refs)
        deduped_refs: list[tuple[str, str]] = []
        seen_refs: set[tuple[str, str]] = set()
        for filepath, line_str in file_refs:
            key = (filepath, line_str)
            if key not in seen_refs:
                seen_refs.add(key)
                deduped_refs.append(key)
        file_refs = deduped_refs

        if not file_refs:
            verified.append(
                {
                    **claim,
                    "verdict": verdict,
                    "notes": "no file references or structured file anchors",
                }
            )
            continue

        claim_anchors = _extract_code_anchors(
            claim_text,
            str(claim.get("description", "") or ""),
            str(claim.get("fix", "") or ""),
            body_text,
        )
        # An anchor read off the cited path itself ("RESULT", a lane name) proves nothing
        # about the claim; 100 of 384 new CONFIRMED rows in the key-drift probe rested on one.
        cited = " ".join(path.lower() for path, _ in file_refs)
        claim_anchors = [anchor for anchor in claim_anchors if anchor.lower() not in cited]
        reference_results: list[tuple[str, Path, str]] = []
        for filepath, line_str in file_refs:
            resolution, found_path, display_path = _resolve_reference(filepath)
            # "ambiguous" carries found_path=None, so it must be tested before the
            # missing branch: a basename with 24 matches read as "not found" (2026-10-14).
            if resolution == "ambiguous":
                notes.append(f"{filepath} matched multiple files")
                reference_results.append((resolution, Path(filepath), line_str))
            elif resolution == "context_named":
                notes.append(f"{filepath} named in the reviewed context, not on disk")
                reference_results.append((resolution, Path(filepath), line_str))
            elif resolution == "cruft_only":
                notes.append(f"{filepath} exists only under {display_path} (not the live tree)")
                reference_results.append((resolution, Path(filepath), line_str))
            elif resolution == "missing" and filepath in fix_only:
                notes.append(f"{filepath} named only in the fix, not on disk")
                reference_results.append(("fix_named", Path(filepath), line_str))
            elif resolution == "missing" or found_path is None:
                verdict = "HALLUCINATED"
                notes.append(f"{filepath} not found")
                reference_results.append((resolution, Path(filepath), line_str))
            elif not _is_text_verifiable(found_path):
                notes.append(
                    f"{display_path} resolved but is binary/non-text; skipped content anchors"
                )
                reference_results.append(("binary", found_path, line_str))
            else:
                reference_results.append((resolution, found_path, line_str))

        if verdict == "HALLUCINATED":
            verified.append({**claim, "verdict": verdict, "notes": "; ".join(notes)})
            continue

        anchor_confirmed = False
        line_corrected = False
        ambiguous_ref = any(resolution == "ambiguous" for resolution, _, _ in reference_results)
        for resolution, found_path, line_str in reference_results:
            if resolution in {"ambiguous", "binary", "context_named", "cruft_only", "fix_named"}:
                continue
            if resolution == "symbol_def":
                # The reference was a code symbol, not a file:line. We confirmed its
                # definition exists in found_path — that IS the grounding. The model's
                # "line" for a symbol citation is meaningless, so don't line-match.
                anchor_confirmed = True
                continue
            try:
                file_text = found_path.read_text(encoding="utf-8", errors="replace")
                file_lines = file_text.splitlines()
            except OSError:
                try:
                    _disp = str(found_path.relative_to(project_dir))
                except ValueError:
                    _disp = str(found_path)  # sibling-root/absolute path
                notes.append(f"{_disp} unreadable")
                continue

            # found_path may live under a --sibling-root (cross-repo packet), not
            # project_dir — relative_to(project_dir) raises ValueError for it. Guard
            # and fall back to the absolute path (rule #11; the --sibling-roots verify
            # crash, 2026-06-03).
            try:
                relative_display = str(found_path.relative_to(project_dir))
            except ValueError:
                relative_display = str(found_path)
            if line_str:
                line_num = int(line_str)
                if line_num > len(file_lines):
                    line_corrected = True
                    notes.append(
                        f"{relative_display}:{line_num} beyond EOF ({len(file_lines)} lines)"
                    )
                else:
                    start = max(0, line_num - 4)
                    end = min(len(file_lines), line_num + 3)
                    window = "\n".join(file_lines[start:end]).lower()
                    matched = [anchor for anchor in claim_anchors if anchor.lower() in window]
                    if matched:
                        anchor_confirmed = True
                        notes.append(
                            f"{relative_display}:{line_num} anchors {', '.join(sorted(set(matched)))}"
                        )
                    else:
                        notes.append(f"{relative_display}:{line_num} readable")
            else:
                file_text_lower = file_text.lower()
                matched = [anchor for anchor in claim_anchors if anchor.lower() in file_text_lower]
                if matched:
                    anchor_confirmed = True
                    notes.append(f"{relative_display} anchors {', '.join(sorted(set(matched)))}")
                else:
                    notes.append(f"{relative_display} exists")

        if anchor_confirmed:
            verdict = "CORRECTED" if line_corrected else "CONFIRMED"
        elif line_corrected:
            verdict = "CORRECTED"
        elif ambiguous_ref:
            verdict = "INCONCLUSIVE"
        else:
            verdict = "INCONCLUSIVE"

        if verdict == "INCONCLUSIVE" and claim_anchors:
            notes.append("anchors not corroborated in resolved file context")

        verified.append({**claim, "verdict": verdict, "notes": "; ".join(notes)})

    # Stats
    confirmed = sum(1 for v in verified if v["verdict"] == "CONFIRMED")
    corrected = sum(1 for v in verified if v["verdict"] == "CORRECTED")
    hallucinated = sum(1 for v in verified if v["verdict"] == "HALLUCINATED")
    inconclusive = sum(1 for v in verified if v["verdict"] == "INCONCLUSIVE")
    verification_summary = {
        "claim_count": len(verified),
        "confirmed_count": confirmed,
        "corrected_count": corrected,
        "hallucinated_count": hallucinated,
        "inconclusive_count": inconclusive,
        "unverifiable_count": inconclusive,
        "hallucination_rate": round(hallucinated / len(verified), 3) if verified else 0.0,
    }

    # Write verified disposition
    out_path = review_dir / "verified-disposition.md"
    lines_out = [
        f"# Verified Disposition — {date.today().isoformat()}\n",
        f"**Claims:** {len(verified)} total — "
        f"{confirmed} CONFIRMED, {corrected} CORRECTED, {hallucinated} HALLUCINATED, {inconclusive} INCONCLUSIVE\n",
    ]
    if hallucinated > 0:
        rate = round(hallucinated / len(verified) * 100)
        lines_out.append(f"**Hallucination rate:** {rate}%\n")
    lines_out.append("")
    lines_out.append("| # | Verdict | Claim | Notes |")
    lines_out.append("|---|---------|-------|-------|")
    for v in verified:
        claim_text = str(v["text"])
        claim_short = claim_text[:80] + ("..." if len(claim_text) > 80 else "")
        lines_out.append(f"| {v['num']} | {v['verdict']} | {claim_short} | {v.get('notes', '')} |")
    lines_out.append("")

    out_path.write_text("\n".join(lines_out) + "\n")
    print(
        f"Verification: {confirmed} confirmed, {corrected} corrected, "
        f"{hallucinated} hallucinated, {inconclusive} inconclusive ({len(verified)} total)",
        file=sys.stderr,
    )
    write_coverage_artifact(
        review_dir,
        verification_summary=verification_summary,
        verified_disposition_path=str(out_path),
    )
    return str(out_path)


def run_preflight(
    project_dir: Path | None = None, *, include_grok: bool = False, include_gemini: bool = False,
    subscription_model: str = "claude-opus-5-6",
    claude_api: bool = False,
) -> int:
    """Probe llmx readiness; optionally prove the Grok transport and the Gemini API key."""
    import shutil
    import subprocess

    providers = {"claude-opus-5-6": "anthropic", "claude-opus-5-5": "anthropic", "gpt-6.3-astra": "openai"}
    if subscription_model not in providers:
        raise ValueError(f"unsupported preflight subscription model: {subscription_model}")
    if claude_api:
        subscription_model = "gpt-6.3-astra"
    checks: dict = {"subscription_model": subscription_model}
    llmx_bin = shutil.which("llmx")
    checks["llmx_cli"] = {"ok": bool(llmx_bin), "path": llmx_bin}
    if not llmx_bin:
        print(json.dumps(checks, indent=2))
        return 1

    if claude_api:
        profile = dispatch_core.PROFILES["claude_direct_review"]
        dry_api = subprocess.run(
            [llmx_bin, "chat", "--dry-run", "-p", profile.provider, "--auth", "api",
             "-m", profile.model, "-e", profile.reasoning_effort, "--timeout", str(profile.timeout)],
            capture_output=True, text=True, timeout=30,
        )
        try:
            api_plan = json.loads(dry_api.stdout)
        except json.JSONDecodeError:
            api_plan = {}
        api_ok = (dry_api.returncode == 0 and isinstance(api_plan, dict)
                  and api_plan.get("auth") == "api"
                  and api_plan.get("provider") == "anthropic-direct"
                  and api_plan.get("transport") == "anthropic-direct-api"
                  and api_plan.get("model") == profile.model)
        checks["claude_api_route"] = {
            "ok": api_ok, "exit_code": dry_api.returncode, "plan": api_plan,
            "live_entitlement": "NOT_PROBED", "billing_authorization": "explicit --claude-api",
        }
        if not api_ok:
            out = (project_dir or Path.cwd()).resolve() / ".model-review/preflight-latest.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(checks, indent=2) + "\n")
            print(json.dumps(checks, indent=2))
            return 1

    try:
        import llmx  # type: ignore

        checks["llmx_import"] = {
            "ok": True,
            "version": getattr(llmx, "__version__", "?"),
            "python": sys.executable,
            "optional": True,
        }
    except ImportError as exc:
        checks["llmx_import"] = {
            "ok": False,
            "optional": True,
            "error": str(exc),
            "python": sys.executable,
            "note": "CLI probes are authoritative; import only needed for llm_dispatch API path",
        }

    info = subprocess.run(
        [llmx_bin, "info", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    checks["llmx_info"] = {"ok": info.returncode == 0, "exit_code": info.returncode}
    if info.returncode == 0:
        try:
            checks["routing"] = json.loads(info.stdout)
        except json.JSONDecodeError:
            checks["routing_parse"] = {"ok": False}
    else:
        checks["llmx_info_stderr"] = stderr_excerpt(info.stderr, 500)

    dry = subprocess.run(
        [
            llmx_bin,
            "chat",
            "--dry-run",
            "--subscription",
            "-m",
            subscription_model,
            "-e",
            "max",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    checks["dry_run_subscription"] = {
        "ok": dry.returncode == 0,
        "exit_code": dry.returncode,
        "stderr": stderr_excerpt(dry.stderr),
    }
    if dry.returncode == 0:
        try:
            checks["dry_run_plan"] = json.loads(dry.stdout)
        except json.JSONDecodeError:
            pass

    live = subprocess.run(
        [
            llmx_bin,
            "probe",
            "--provider",
            providers[subscription_model],
            "--model",
            subscription_model,
            "--timeout",
            "120",
            "--cache-ttl",
            "900",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=150,
    )
    live_payload: dict = {}
    try:
        parsed_live = json.loads(live.stdout)
        if isinstance(parsed_live, dict):
            live_payload = parsed_live
    except json.JSONDecodeError:
        pass
    checks["live_subscription_entitlement"] = {
        "ok": live.returncode == 0 and live_payload.get("verdict") == "available",
        "exit_code": live.returncode,
        "verdict": live_payload.get("verdict", "unparseable"),
        "cached": live_payload.get("cached"),
        "checked_at": live_payload.get("checked_at"),
        "expires_at": live_payload.get("expires_at"),
        "error_type": live_payload.get("error_type"),
        "status_code": live_payload.get("status_code"),
        "stderr": stderr_excerpt(live.stderr),
    }

    project_dir = (project_dir or Path.cwd()).expanduser().resolve()
    if include_grok:
        grok_exit, grok_checks = run_grok_preflight(project_dir)
        checks["grok_preflight"] = {
            **grok_checks,
            "ok": grok_exit == 0 and bool(grok_checks.get("ok")),
        }
    if include_gemini:
        checks["gemini_preflight"] = run_gemini_preflight()

    out = project_dir / ".model-review" / "preflight-latest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(checks, indent=2) + "\n")
    print(json.dumps(checks, indent=2))

    oks = [
        v["ok"]
        for k, v in checks.items()
        if isinstance(v, dict) and "ok" in v and k != "llmx_import"
    ]
    return 0 if oks and all(oks) else 1


def _parse_axis_assignments(values: list[str] | None, flag: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in values or []:
        axis, sep, value = item.partition("=")
        if not sep or not value or axis not in AXES:
            raise ValueError(f"{flag} takes AXIS=VALUE with a known axis, got '{item}'")
        out[axis] = value
    return out


def apply_axis_overrides(
    models: dict[str, str], efforts: dict[str, str], requested_axes: list[str]
) -> list[str]:
    """Let the caller choose the model and effort of an axis for this run.

    The caller knows what is being reviewed; the script's profiles are defaults, not
    locks (operator 2026-11-11: "the caller should have the power, not the callee").
    The axis's profile is replaced in the registry before anything reads it, so labels,
    receipts, fingerprints and timeouts all describe the model that actually runs. A
    profile can serve several axes (`correctness` and `contracts` share one): the
    override then applies to every requested axis on that profile, and conflicting
    values for one profile are refused. llmx validates the model and effort at call time.
    """
    global GEMINI_PRIMARY_MODEL, GEMINI_FALLBACK_MODEL
    notes: list[str] = []
    by_profile: dict[str, dict[str, str]] = {}
    for kind, table in (("model", models), ("reasoning_effort", efforts)):
        for axis, value in table.items():
            if axis not in requested_axes:
                raise ValueError(f"override names axis '{axis}', which this run does not request")
            profile_name = str(AXES[axis]["profile"])
            slot = by_profile.setdefault(profile_name, {})
            if slot.get(kind, value) != value:
                raise ValueError(
                    f"conflicting {kind} overrides for profile '{profile_name}' "
                    f"({slot[kind]} and {value}): its axes share one model call setup"
                )
            slot[kind] = value
    for profile_name, changes in by_profile.items():
        base = dispatch_core.PROFILES[profile_name]
        dispatch_core.PROFILES[profile_name] = dataclasses.replace(base, **changes)
        new = dispatch_core.PROFILES[profile_name]
        for axis in requested_axes:
            if str(AXES[axis]["profile"]) != profile_name:
                continue
            AXES[axis]["label"] = f"{AXES[axis]['label']} [caller override: {new.model}, effort {new.reasoning_effort}]"
            notes.append(
                f"axis {axis}: {base.model}/{base.reasoning_effort} -> {new.model}/{new.reasoning_effort}"
            )
    GEMINI_PRIMARY_MODEL = dispatch_core.PROFILES["deep_review"].model
    GEMINI_FALLBACK_MODEL = dispatch_core.PROFILES["gpt_general"].model
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Model-review dispatch: context assembly + parallel llmx + output collection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"Presets: {', '.join(PRESETS.keys())}. Axes: {', '.join(AXES.keys())}.",
    )
    # Context flags are additive (2026-05-07): --context provides a primary pre-assembled
    # narrative; repeated --context-file appends auxiliary excerpts. Either or both may be
    # used; at least one is required.
    parser.add_argument(
        "--context", type=Path, help="Primary pre-assembled context file (narrative)"
    )
    parser.add_argument(
        "--context-file",
        action="append",
        dest="context_files",
        default=[],
        metavar="FILE_SPEC",
        help="Repeatable auxiliary file:range spec (e.g., --context-file plan.md). Additive with --context.",
    )
    parser.add_argument(
        "--topic",
        default="preflight",
        help="Short topic label (used in output dir name)",
    )
    parser.add_argument(
        "--project",
        type=Path,
        help="Project dir for goals/governance doc discovery (default: cwd)",
    )
    parser.add_argument(
        "--charter-anchor",
        action="store_true",
        help="Inject the project's GOALS/governance as a review frame (compliance "
        "review). DEFAULT OFF — design/diff critique is blind-adversarial: the "
        "reviewer judges on its own priors, not against the project's stated "
        "conclusions (verbatim-charter injection biases toward compliance and "
        "against scoping-down). Turn on only for explicit goal-compliance review.",
    )
    parser.add_argument(
        "--sibling-roots",
        type=Path,
        nargs="*",
        default=[],
        help="Additional repo roots to resolve cross-repo anchors against (e.g. "
        "~/Projects/phenome for a bridge review). Without this, findings that "
        "cite files in a sibling repo are marked HALLUCINATED.",
    )
    parser.add_argument(
        "--axes",
        default=None,
        help="Comma-separated axes or preset (standard, cross2, deep). "
        "Omit to take preset/axes from --dispatch-manifest.",
    )
    parser.add_argument(
        "--allow-non-gpt",
        action="store_true",
        help=(
            "allow an explicit specialized axis set with no GPT-backed cosigner; "
            "the default still requires at least one GPT axis"
        ),
    )
    parser.add_argument(
        "--model", action="append", metavar="AXIS=MODEL",
        help="Caller's model for one axis this run, e.g. --model claude=claude-fable-5-2 "
        "(repeatable). The profile's model is the default.",
    )
    parser.add_argument(
        "--effort", action="append", metavar="AXIS=LEVEL",
        help="Caller's reasoning effort for one axis this run, e.g. --effort claude=high "
        "(repeatable). The profile's effort is the default.",
    )
    parser.add_argument(
        "--gemini-api", action="store_true",
        help="Use the metered Google API for the Gemini axes. Default: the selected "
             "model and effort on the signed-in Antigravity CLI account.",
    )
    parser.add_argument(
        "--claude-api", action="store_true",
        help="Explicit metered direct-Anthropic authorization for the Claude axis only; never fallback.",
    )
    parser.add_argument(
        "--extract",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Extract findings (default on). Manifest or --no-extract when unset.",
    )
    parser.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Verify extracted claims (default off). Manifest or --verify when unset.",
    )
    parser.add_argument(
        "--cross-talk",
        action="store_true",
        help="Sequential cross-talk: run structure lenses first, inject structural_assumptions "
        "into mechanism passes (cross2/cross4). Default remains parallel.",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        help="JSON file mapping axis names to custom questions (overrides --question per-axis)",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help=(
            "Probe llmx import/routing plus one cached live subscription entitlement "
            "call and exit (no review dispatch). Add --axes grok to also prove the "
            "exact Cursor registry slug and repo workspace."
        ),
    )
    parser.add_argument(
        "--preflight-subscription-model",
        choices=["claude-opus-5-6", "claude-opus-5-5", "gpt-6.3-astra"],
        help="Subscription route to probe; select Astra for a Gemini/GPT-only panel.",
    )
    parser.add_argument(
        "--scout",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Premise scout (default on). Manifest or --no-scout overrides.",
    )
    parser.add_argument(
        "--context-scope",
        choices=["repo", "packet"],
        default=None,
        help="repo=scout may grep workspace. packet=packet-only review.",
    )
    parser.add_argument(
        "--dispatch-manifest",
        type=Path,
        default=None,
        help="review_gate triage output (dispatch.json) — policy fields when CLI omits them.",
    )
    parser.add_argument(
        "--irreversible",
        action="store_true",
        help="Load-bearing review: block adjudication if executed scout returns conviction=low.",
    )
    parser.add_argument(
        "--force-scout",
        action="store_true",
        help="Proceed to adjudication even when --irreversible and scout conviction=low.",
    )
    parser.add_argument(
        "--fork",
        help="Named design fork for premise scout (default: --topic).",
    )
    parser.add_argument(
        "--budget-seconds",
        type=int,
        default=None,
        metavar="SEC",
        help=(
            "Optional orchestrator wall-clock cap for parallel axis dispatch + extract. "
            "Premise scout is outside this cap (fixed timeout). No limit by default. "
            "When set: skip any call whose full profile timeout cannot fit in "
            "remaining time — never truncate timeouts."
        ),
    )
    parser.add_argument(
        "--question",
        default="Review this for logical gaps, missed edge cases, and principles alignment.",
        help="Review question for all models",
    )

    args = parser.parse_args()
    api_profile = dispatch_core.PROFILES["deep_review"]
    try:
        if not args.gemini_api:
            # Leave room for the CLI context and reply in Antigravity Neon's 512K window.
            dispatch_core.PROFILES["deep_review"] = replace(
                api_profile, provider="agy", auth="subscription", input_token_limit=450_000,
            )
        return run_review(args, parser)
    finally:
        dispatch_core.PROFILES["deep_review"] = api_profile


def run_review(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.model or args.effort:
        try:
            if not args.axes:
                raise ValueError("--model/--effort need an explicit --axes")
            for note in apply_axis_overrides(
                _parse_axis_assignments(args.model, "--model"),
                _parse_axis_assignments(args.effort, "--effort"),
                resolve_axes(args.axes, allow_non_gpt=args.allow_non_gpt),
            ):
                print(f"[model-review] caller override — {note}", file=sys.stderr)
        except ValueError as exc:
            parser.error(str(exc))

    if args.preflight:
        if args.claude_api and (args.preflight_subscription_model or "").startswith("claude-"):
            parser.error("--claude-api conflicts with a Claude subscription entitlement probe")
        preflight_project = (args.project or Path.cwd()).expanduser().resolve()
        if args.dispatch_manifest and args.axes is None:
            if not args.dispatch_manifest.is_file():
                parser.error(f"dispatch manifest {args.dispatch_manifest} not found")
            apply_dispatch_manifest(args, args.dispatch_manifest)
        requested_preflight_axes = {
            token.strip() for token in (args.axes or "").split(",") if token.strip()
        }
        if args.claude_api and args.axes and "claude" not in resolve_axes(args.axes, allow_non_gpt=True):
            parser.error("--claude-api requires the claude axis")
        preflight_kwargs = {}
        if args.preflight_subscription_model:
            preflight_kwargs["subscription_model"] = args.preflight_subscription_model
        if args.claude_api:
            preflight_kwargs["claude_api"] = True
        return run_preflight(
            preflight_project,
            include_grok="grok" in requested_preflight_axes,
            include_gemini=preflight_needs_gemini(requested_preflight_axes),
            **preflight_kwargs,
        )

    project_dir = (args.project or Path.cwd()).expanduser().resolve()
    if not project_dir.is_dir():
        print(f"error: project dir {project_dir} not found", file=sys.stderr)
        return 1

    if args.context is not None:
        context_path = args.context.expanduser()
        if not context_path.is_absolute():
            context_path = project_dir / context_path
        args.context = context_path

    dispatch_manifest_default = project_dir / ".model-review" / "dispatch.json"
    if args.dispatch_manifest is None and dispatch_manifest_default.is_file():
        # Provenance gate: only trust an AUTO-discovered manifest if it was computed
        # for THIS packet. A stale dispatch.json (prior triage — this session or a
        # peer) otherwise silently poisons the run with its blockers. An explicit
        # --dispatch-manifest is always honored; this gates only the silent auto-load.
        if _manifest_matches_packet(dispatch_manifest_default, args.context):
            args.dispatch_manifest = dispatch_manifest_default
            print(
                f"note: auto-loaded dispatch manifest {dispatch_manifest_default}",
                file=sys.stderr,
            )
        else:
            print(
                f"note: ignoring STALE dispatch manifest {dispatch_manifest_default} "
                "(computed for a different packet) — self-configuring",
                file=sys.stderr,
            )

    # At least one of --context / --context-file must be provided (mutex relaxed 2026-05-07)
    if not args.context and not args.context_files:
        print(
            "error: at least one of --context or --context-file is required",
            file=sys.stderr,
        )
        return 1

    if args.context and not args.context.exists():
        print(f"error: context file {args.context} not found", file=sys.stderr)
        return 1

    if args.dispatch_manifest:
        if not args.dispatch_manifest.is_file():
            print(
                f"error: dispatch manifest {args.dispatch_manifest} not found",
                file=sys.stderr,
            )
            return 1
        manifest = apply_dispatch_manifest(args, args.dispatch_manifest)
        schema_err = validate_dispatch_schema(manifest)
        if schema_err:
            print(f"error: {schema_err}", file=sys.stderr)
            return 1
        if manifest.get("schema_version") is None:
            print(
                "warning: dispatch manifest missing schema_version (pre-v1); "
                "re-run review_gate triage",
                file=sys.stderr,
            )
        print(f"note: dispatch policy from {args.dispatch_manifest}", file=sys.stderr)
        blockers = dispatch_manifest_blockers(manifest)
        if blockers:
            for blocker in blockers:
                print(f"error: {blocker}", file=sys.stderr)
            return 1

    if args.scout is None:
        args.scout = True
    if args.context_scope is None:
        args.context_scope = "repo"
    if args.axes is None:
        args.axes = "standard"
    if args.extract is None:
        args.extract = True
    if args.verify is None:
        args.verify = False

    # Resolve axes
    try:
        axis_names = resolve_axes(args.axes, allow_non_gpt=bool(args.allow_non_gpt))
        if args.claude_api and "claude" not in axis_names:
            raise ValueError("--claude-api requires the claude axis")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if any(axis_uses_gemini(axis) for axis in axis_names) and not args.gemini_api:
        check = run_gemini_preflight()
        if not check["ok"]:
            print(f"[DEGRADED] Gemini review unavailable: {check['error']}", file=sys.stderr)
            return 1

    if "grok" in axis_names:
        grok_exit, grok_checks = run_grok_preflight(project_dir)
        grok_preflight_path = project_dir / ".model-review" / "grok-preflight-latest.json"
        grok_preflight_path.parent.mkdir(parents=True, exist_ok=True)
        grok_preflight_path.write_text(json.dumps(grok_checks, indent=2) + "\n")
        if grok_exit != 0:
            print(
                f"error: Grok axis preflight failed before dispatch; inspect {grok_preflight_path}",
                file=sys.stderr,
            )
            return 1

    if not args.extract and args.verify:
        print("error: --verify cannot be combined with --no-extract", file=sys.stderr)
        return 1

    args.question = _rewrite_underspecified_prompt(args.question, args.topic)

    # Scout and review artifacts belong to the target project, not the tool caller's CWD.
    review_dir = create_review_dir(project_dir, args.topic)

    budget = DispatchBudget.from_seconds(args.budget_seconds)
    if budget.active:
        print(
            f"note: axis dispatch budget {args.budget_seconds}s — "
            "premise scout excluded; axes skip if profile timeout cannot fit",
            file=sys.stderr,
        )

    premise_scout_path: Path | None = None
    scout_result: PremiseScoutResult | None = None
    scout_elapsed_seconds: float | None = None
    primary_context = args.context
    run_scout = should_run_premise_scout(
        scout=bool(args.scout),
        context_scope=args.context_scope,
        has_context=bool(primary_context),
    )
    if args.scout and args.context_scope == "packet":
        print(
            "note: --context-scope packet — repo premise scout disabled (packet-only)",
            file=sys.stderr,
        )
    elif args.scout and not primary_context and args.context_files:
        print(
            "warning: --scout needs --context (narrative packet); skipping premise scout",
            file=sys.stderr,
        )
    elif run_scout and primary_context:
        scout_t0 = time.monotonic()
        scout_result = run_premise_scout(
            review_dir=review_dir,
            project_dir=project_dir,
            context_path=primary_context,
            topic=args.topic,
            question=args.question,
            fork=args.fork,
        )
        scout_elapsed_seconds = round(time.monotonic() - scout_t0, 1)
        if scout_result.markdown_path:
            premise_scout_path = scout_result.markdown_path
            print(
                f"Premise scout complete → {premise_scout_path} "
                f"(conviction={scout_result.conviction})",
                file=sys.stderr,
            )
        elif scout_result.skip_reason:
            print(
                f"warning: premise scout skipped ({scout_result.skip_reason}); "
                f"see {scout_result.json_path}",
                file=sys.stderr,
            )

    gate_exit = check_scout_conviction_gate(
        scout_result,
        irreversible=bool(args.irreversible),
        force=bool(args.force_scout),
    )
    if gate_exit is not None:
        return gate_exit

    # Axis budget clock starts after scout — scout wall time (including timeout)
    # must not consume dispatch budget or axes falsely skip as budget_exhausted.
    budget = DispatchBudget.from_seconds(args.budget_seconds)

    # Assemble context
    try:
        ctx_files = build_context(
            review_dir,
            project_dir,
            args.context,
            axis_names,
            context_file_specs=args.context_files,
            premise_scout_path=premise_scout_path,
            charter_anchor=args.charter_anchor,
        )
    except (OSError, ValueError) as error:
        print(f"error: context assembly failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Dispatching {len(axis_names)} queries: {', '.join(axis_names)}",
        file=sys.stderr,
    )

    # charter_anchor=False (default) → blind-adversarial: do NOT frame the per-axis
    # questions with the project's goals either, so the whole review stays prior-driven.
    governance_path = find_governance(project_dir) if args.charter_anchor else None

    # Load per-axis question overrides
    question_overrides = None
    if args.questions:
        if not args.questions.exists():
            print(f"error: questions file {args.questions} not found", file=sys.stderr)
            return 1
        try:
            question_overrides = json.loads(args.questions.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(
                f"error: invalid questions file {args.questions}: {exc}",
                file=sys.stderr,
            )
            return 1

    # Dispatch and wait (parallel default; --cross-talk for structure→mechanism injection)
    dispatch_fn = dispatch_cross_talk if args.cross_talk else dispatch
    if args.cross_talk:
        structure_axes, mechanism_axes, _ = split_axes_by_lens(axis_names)
        if not structure_axes or not mechanism_axes:
            print(
                "warning: --cross-talk needs both structure and mechanism lenses; "
                "falling back to parallel dispatch",
                file=sys.stderr,
            )
            dispatch_fn = dispatch
    result = dispatch_fn(
        review_dir,
        ctx_files,
        axis_names,
        args.question,
        bool(governance_path),
        question_overrides,
        budget=budget,
        project_dir=project_dir,
        claude_api=args.claude_api,
    )
    if budget.active:
        rem = budget.remaining()
        result["budget_seconds"] = args.budget_seconds
        result["budget_remaining_seconds"] = round(rem, 1) if rem is not None else 0.0
    effective_policy = build_effective_policy(args)
    if scout_elapsed_seconds is not None:
        effective_policy["scout_elapsed_seconds"] = scout_elapsed_seconds
    if args.dispatch_manifest:
        effective_policy["dispatch_manifest"] = str(args.dispatch_manifest)
    receipt_path = write_execution_receipt(
        review_dir,
        axis_names=axis_names,
        dispatch_result=result,
        effective_policy=effective_policy,
    )
    result["execution_receipt"] = str(receipt_path)
    receipt = json.loads(receipt_path.read_text())
    if receipt["overall"] != "complete":
        print(
            f"error: dispatch incomplete (overall={receipt['overall']}); see {receipt_path}",
            file=sys.stderr,
        )
    if scout_result and scout_result.json_path:
        result["premise_scout"] = str(scout_result.json_path)
        if scout_result.markdown_path:
            result["premise_scout_md"] = str(scout_result.markdown_path)
    failures = collect_dispatch_failures(result, ctx_files)
    if failures or receipt["overall"] != "complete":
        if failures:
            failure_path = review_dir / "dispatch-failures.json"
            failure_path.write_text(json.dumps({"failures": failures}, indent=2) + "\n")
            result["dispatch_failures"] = str(failure_path)
            result["failed_axes"] = [failure["axis"] for failure in failures]
            for failure in failures:
                if failure.get("reroute"):
                    print(
                        f"error: {failure['axis']} axis refused ({failure['failure_reason']}); "
                        f"{failure['reroute']}",
                        file=sys.stderr,
                    )
            print(
                f"error: model-review dispatch produced unusable outputs for "
                f"{', '.join(result['failed_axes'])}; see {failure_path}",
                file=sys.stderr,
            )
        print(json.dumps(result, indent=2))
        return 2

    do_extract = bool(args.extract) or args.verify

    # Optional extraction phase
    if do_extract:
        disposition_path = extract_claims(review_dir, result, budget=budget)
        coverage_path = review_dir / "coverage.json"
        if coverage_path.exists():
            result["coverage"] = str(coverage_path)
            print(f"Coverage written to {coverage_path}", file=sys.stderr)
        if disposition_path:
            result["disposition"] = disposition_path
            print(f"Disposition written to {disposition_path}", file=sys.stderr)

            # Optional verification phase
            if args.verify:
                verified_path = verify_claims(
                    review_dir,
                    disposition_path,
                    project_dir,
                    sibling_roots=args.sibling_roots,
                )
                result["verified_disposition"] = verified_path
                print(f"Verified disposition written to {verified_path}", file=sys.stderr)

    print(json.dumps(result, indent=2))

    # Trailing summary — designed to survive `| tail -N` truncation. Callers
    # that pipe this output through tail would otherwise only see closing JSON
    # braces and silently lose the artifact paths and finding counts.
    summary_lines = ["", "=== model-review summary ==="]
    summary_lines.append(f"Review dir:  {review_dir}")
    if result.get("coverage"):
        summary_lines.append(f"Coverage:    {result['coverage']}")
    if result.get("disposition"):
        summary_lines.append(f"Disposition: {result['disposition']}")
    if result.get("verified_disposition"):
        summary_lines.append(f"Verified:    {result['verified_disposition']}")
    extraction_failed: dict = {}
    try:
        cov_path = result.get("coverage")
        if cov_path:
            cov_data = json.loads(Path(cov_path).read_text())
            ext = cov_data.get("extraction") or {}
            if ext:
                summary_lines.append(
                    f"Findings:    {ext.get('findings_after_dedup', '?')} after dedup, "
                    f"{ext.get('cross_model_agreements', 0)} cross-model"
                )
                extraction_failed = ext.get("failed_axes") or {}
    except Exception:
        pass
    for axis, failure in extraction_failed.items():
        summary_lines.append(
            f"[DEGRADED] extraction failed for {axis} ({failure.get('error_type')}); "
            f"read {failure.get('axis_output')} by hand"
        )
    if result.get("failed_axes"):
        summary_lines.append(f"FAILED axes: {', '.join(result['failed_axes'])}")
    print("\n".join(summary_lines))
    # 4 = review outputs exist but finding extraction failed for >=1 axis; a
    # "Findings: 0" count is then not evidence that the reviewer found nothing.
    return 4 if extraction_failed else 0


if __name__ == "__main__":
    sys.exit(main())
