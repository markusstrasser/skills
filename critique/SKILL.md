---
name: critique
description: "Use when: /critique, 'review plan', 'what's wrong', fact-check plans/findings/closeout, or opt-in periodic mid-run audit (--cadence). Modes: model, verify, close, periodic. NOT code diffs (/diff-review) — critique owns design/plan layer."
user-invocable: true
argument-hint: "<mode> [target] [--cadence <min> --effort high --post-if-blocking]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, Agent]
---

# Critique

Review plans and designs, verify model findings against code, or close an implemented plan. Select the mode before loading its workflow or dispatching reviewers.

## Choose the work

| Request or current artifact | Route | Read when selected |
|---|---|---|
| Diff, PR, or “review this diff” | `/diff-review` only | The diff-review skill; do not also critique the same diff |
| A new execution route before its first paid or irreversible launch | One repo-access reviewer traces the route's code; not `model`, whose critics cannot see code | `~/.claude/CLAUDE.md` (“Cross-model review only when local checks cannot decide”) |
| Explicit `model`, or a plan, design or stage/dataset retirement with no later state | `model` | [Adversarial review](lenses/adversarial-review.md) |
| Explicit `audit-plan`, or audit backlog (≥15 open items) plus remediation plan | `audit-plan` | [Repo audit plan review](lenses/repo-audit-plan-review.md) |
| Explicit `verify`, or findings/audit output with no plan | `verify` | [Verification](lenses/verification.md) |
| Explicit `close`, or a recent plan with implementation commits since plan start | `close` | [Plan close review](lenses/plan-close-review.md) |
| Opt-in `--cadence <min>` for long/overnight autonomous runs (`--effort high --post-if-blocking`) | `periodic` | [Periodic audit](lenses/periodic-audit.md) |

Actual diff review always routes to diff-review. For other artifacts, explicit modes take precedence; with no mode, check close, audit-plan, verify, and finally model.

**Choose the smaller workflow before reading further:**

- A single specific bug: inspect the code directly. Scientific or external factual claims: use `/research`. Already human-verified findings need no standalone verification pass.
- Skip the close workflow for trivial plans (<30 lines, one function, obvious correctness), research/analysis that produces no code, and config/data-only changes with no logic changes. Use the checks appropriate to the artifact.
- Audit-plan is the repo-inventory workflow: fresh same-session lane evidence can be reused; otherwise its first audit pass requires repo lanes before critics. It is not the default for an ordinary plan.
- Model review is convergent. Use `/brainstorm` for divergent ideation. Extra cosigners, formal review, and broader presets are conditional choices in the selected workflow, not automatic additions.
- You choose each axis's model and effort: `--model AXIS=MODEL`, `--effort AXIS=LEVEL`. Routine mid-run and periodic critiques default to `effort=high` (not `max`); for non-code packets run `--model claude=claude-fable-5-2 --effort claude=high`; details in [Dispatch](references/dispatch.md).
- **Opt-in periodic cadence only:** `--cadence <min> --effort high --post-if-blocking` is strictly opt-in for multi-hour/overnight runs (never wire as a Stop hook).
- Gemini axes use headless Antigravity on the signed-in account. Presets request Neon at high effort. Check available variants with `agy models`. Use `--gemini-api` to select the metered Google route.

## Shared review contracts

- **One pass per layer:** `review_targets.diff_target` belongs to diff-review; `design_target` belongs to critique. Honor `dispatch.json` layer ownership and blockers. A closeout may need both layers, once each.
- **Manifest-driven dispatch:** assemble the actual review packet, run `review_gate.py triage`, then pass its matching `--dispatch-manifest` to `model-review.py`. Explicit CLI flags override manifest fields; do not reuse another packet's manifest. Exact commands, provenance, valid `repo|packet` scopes, and budget rules: [Dispatch](references/dispatch.md).
- **Ground repo premises:** a plan depending on live callers, schemas, or joins needs repo evidence before packet-only critics. The premise scout supplies this in normal repo reviews; self-contained packets may disable it. Declare target users, current/designed scale, and rate of change. Include only current governance relevant to this review: [Context assembly](references/context-assembly.md).
- **Preserve the evidence:** read every axis output and account for every extracted finding. Inspect `coverage.json` for packet provenance, dispatch coverage, and extraction/verification totals. `verified-disposition.md` checks anchors and local corroboration; it is not semantic proof.
- **Blind-to-verdict packets:** strip author `PASS`/`VERIFIED`/`X/X` badges and self-verdicts from `model`/`close` review packets until critics commit independent findings; reveal receipts afterward to avoid pass-badge anchoring.
- **No LLM accounting:** Never use a model review to recount raw logs, verify SHA-256 manifests, or check seed/split overlap. Deterministic scripts verify arithmetic and custody in seconds so critics spend 100% of their budget on premises, strategy, and blind spots.
- **Kill / pivot and deletion authority:** On plans and experiment designs, critics evaluate expected value vs alternatives — if expected payoff is near-zero (e.g. predicted 0/N or <1.5×), verdict is `KILL / PIVOT`, not "proceed with caveats." Reviews also flag ceremony, scripts, or indirection that should be deleted or compiled into code, not only controls to add.
- **Verify before acting.** Trace shared findings back through the packet to the original. Check for [shared assumptions and lost qualifiers](references/biases-and-antipatterns.md#anti-patterns). Model confidence cannot substitute for checking code behavior or external facts at their sources. Fix confirmed, decision-flipping findings within scope and explain deferrals. On exploratory `$0` work, skip low-value checklist polish. Preserve genuine judgment disagreements for the user.
- **Migration stance:** default to full caller migration and deletion of old paths. Any retained compatibility boundary needs a live consumer, reason, and removal condition.
- **Keep bug hunts and architecture separate:** reasoning budget is zero-sum — do not dilute focused bug/diff audits (or coding briefs) with open-ended redesign asks. To harvest free zoomed-out sightings from a reviewer already reading code, append only a capped, subordinate read-only trailer (*≤3 bullets, zero extra search budget, concrete structural friction / boilerplate / >3× speedup directly observed*). Run a dedicated `/critique` pass whenever real design falsification is the goal.

## Supporting references

Load only the reference needed for the selected task:

- [Dispatch](references/dispatch.md): axes, transports, subscription constraints, packet manifests, artifact contracts, and failures.
- [Context assembly](references/context-assembly.md): gathering patterns, scope, and context biases.
- [Extraction](references/extraction.md): manual extraction, complete disposition, and multi-round coverage.
- [Prompts](references/prompts.md): custom prompt templates; the script owns default prompts.
- [Biases and anti-patterns](references/biases-and-antipatterns.md): interpreting reviewer errors and disagreements.
- [Known issues](references/known-issues.md): read when debugging dispatch; append new incidents here or through `~/Projects/skills/hooks/append-skill-memento.sh critique '<one-line issue>'`.
- [History and calibration](references/history.md): preserved rationale and superseded routing; consult for provenance, not current instructions.

$ARGUMENTS
