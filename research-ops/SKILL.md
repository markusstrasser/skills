---
name: research-ops
disable-model-invocation: true
description: "Use when: 'compile memos', training-data diff, parallel research dispatch, generate/execute lanes. NOT one-shot questions — use /research. Loop conductor: /observe maintain."
user-invocable: true
argument-hint: <mode> [topic]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, Agent, WebSearch, WebFetch]
effort: high
---

# Research Ops

Operator-initiated research workflows. For one-shot research questions, use `/research`.

| Mode | Trigger | What it does | Full Guide |
|------|---------|--------------|------------|
| `cycle` | `/observe maintain` rotation or `/research-ops cycle` | Research-domain Generate/Execute lanes (NOT a loop conductor) | [mode-cycle.md](references/mode-cycle.md) |
| `compile` | `/research-ops compile <concept>` | Synthesize ≥3 memos into a human-facing article | [mode-compile.md](references/mode-compile.md) |
| `diff` | `/research-ops diff <text or path>` | Extract information delta outside training weights | [mode-diff.md](references/mode-diff.md) |
| `dispatch` | `/research-ops dispatch [depth]` | Parallel audit sweep (Recon → Dispatch → Verify → Plan → Execute) | Below + refs |

> **Independent research lanes.** Codex subprocesses can handle bounded lanes when useful work remains for the parent. Match access/output permissions to the task; verify uncertain transport before fan-out. See [Codex subprocess dispatch](../model-guide/references/codex-subprocess-dispatch.md).

## Live State

!`bash ${CLAUDE_SKILL_DIR}/scripts/gather-cycle-state.sh "$(pwd)" 2>&1 | head -80`

## Mode: `cycle` (full procedure: [mode-cycle.md](references/mode-cycle.md))

- **Not a loop conductor:** `/observe maintain` conducts; this is its research-domain worker.
- **Verifier-boundary split:**
  - **Lane A — Generate (Dreamer):** unattended discovery, gap analysis, standing SOTA sweep (science repos), proposals to `queue/` (≤8 unused WIP cap), human-gated questions to `decisions-pending/` with cross-lab `/critique model`. **Never executes.**
  - **Lane B — Execute (attended only):** drains human-greenlit `queue/` items via Plan → blind first-pass + HTTP probe + cross-model Review → Execute → Verify (Track A infra / Track B `verify_claim` on 3–5 claims; fail >0.7 ⇒ archive patch + `git revert HEAD`). **Verify before execute.**
- **Lane selection (first match from Live State):** greenlit `queue/` AND attended → Lane B; else → Lane A. Cloud `/schedule` ALWAYS runs Lane A. "NO STATE CHANGE" → one-line noop, stop.
- **Scheduling:** `/loop` = attended open session; **launchd** (`claude -p "/research-ops cycle"`) = unattended local projects (zero quota); `/schedule` = cloud checkout of ONE GitHub repo only (cannot read local files/state).
- **Bus = git files:** `queue/QUEUE_NNN.md`, `decisions-pending/*.md`, `CYCLE.md`, `artifacts/failed-experiments/`. (`/maintain` owns SWE quality.)
- **Operating rules:** never ask for input (write to `decisions-pending/`); Lane A never executes; report in 1–3 lines; idempotent; rate-limit fallback when `pgrep claude | wc -l` ≥ 6 via `scripts/llm-dispatch.py --profile cheap_tick`.

## Mode: `compile` (full procedure: [mode-compile.md](references/mode-compile.md))

- **Human UX tool only — never build an agent wiki layer** (flat memos + grep beat compiled articles for agents). Not an entity page (`/entity-management`).
- **Rules:** ≥3 substantive sources; header-grep first (`rg -l "^#.*{concept}" ...`), then search within the matching files; stop at 70% turns (max 15 files); order by confidence with provenance/dates/grades; **surface contradictions, never resolve them**; always include Gaps.
- **Filing:** use the owning project for both single-project and cross-project work at `<project>/docs/compiled/{concept-slug}.md`. Commit `[research] Compile {concept} — {N} sources across {projects}`.

## Mode: `diff` (full procedure: [mode-diff.md](references/mode-diff.md))

- **Not a summary:** extract only atomic, standalone, falsifiable claims NOT reproducible from pre-training (exact numbers, benchmarks, versions, dates, `[NEW ENTITY]`, corrections).
- **Invariants:** check `model-guide` for live cutoffs; state source date, cutoff, and confidence in header; tag borderline items `[UNCERTAIN]`; never editorialize or round author precision; optional `verify_claim` spot-check (`[IN TRAINING -- failed to recall]`). Zero delta → `...` + one-line reason.

## Mode: `dispatch`

Research → dispatch → verify → plan → execute. Parent owns scope and final judgment; lanes return evidence to verify. Match depth ("just audit" → verified findings; "plan only" → plan; authorized fixes → carry through completion).

1. **Recon** starts with project instructions, relevant files, recent commits and prior audits. Define resolving evidence. When workers need the same recent literature, share one [Frontier scan](../research/references/tool-routing.md#frontier-for-agents) by absolute path. Assign distinct questions and leave source verification to each worker.
2. **Dispatch:** split independent, substantial questions into bounded lanes (scope, budget, output contract, verification target; do small audits directly). See [prompt-construction.md](references/prompt-construction.md).
3. **Verify:** check all findings (incl. counts/fix status) against declarations, call sites, tests, or primary evidence → confirmed / rejected / corrected. See [verification-procedure.md](references/verification-procedure.md).
4. **Plan:** connect every confirmed finding to a fix or explicit deferral. See [plan-and-execute.md](references/plan-and-execute.md).
5. **Execute:** read before editing, isolate concurrent writers (worktrees), run checks, commit one logical change at a time.

**Codex contract:** use [codex-dispatch-mechanics.md](references/codex-dispatch-mechanics.md) and [model-guide](../model-guide/SKILL.md). Omit model override to inherit default; probe tool access first. Read-only audits use `-o`; writable work sets output path + writable workspace. Inspect promised artifacts before recovery (missing reply ≠ missing artifact); separate transport failures from capability. Keep synthesis budget; canary uncertain transport ([codex-dispatch-history.md](references/codex-dispatch-history.md)).

## References

| File | Contents |
|------|----------|
| [mode-cycle.md](references/mode-cycle.md) | Full `cycle` lanes, scheduling, Dreamer cloud prompt, Plan/Review/Verify, git bus, rate-limit fallback |
| [mode-compile.md](references/mode-compile.md) | Full `compile` 4-phase workflow, search commands, template, filing rules, anti-patterns |
| [mode-diff.md](references/mode-diff.md) | Full `diff` boundary calibration, 6-step extraction, output template, guardrails |
| [prompt-construction.md](references/prompt-construction.md) | Target selection, prompts, and evidence contracts |
| [codex-dispatch-mechanics.md](references/codex-dispatch-mechanics.md) | Current CLI, workspace, and output behavior |
| [codex-dispatch-history.md](references/codex-dispatch-history.md) | Historical dispatch incidents behind current limits |
| [verification-procedure.md](references/verification-procedure.md) | Claim verification and historical failure patterns |
| [plan-and-execute.md](references/plan-and-execute.md) | Plan structure, execution, and `MAINTAIN.md` integration |
| [paper-reading-dispatch.md](references/paper-reading-dispatch.md) | Source access, DOI handling, and paper-analysis scope |
| [agent-system-prompt.md](references/agent-system-prompt.md) | Research lane prompt template |

## Known Issues
<!-- Append-only. Session-analyst may suggest additions. -->
- **[2026-03-27] Commit contamination — when dispatch-research agents don't use worktree isolation, their uncommitted changes get swept into the parent session's next commit.**

---

$ARGUMENTS

<!-- knowledge-index
generated: 2026-04-08T21:42:46Z
hash: fce0e32de4a2

cross_refs: docs/compiled/{concept-slug}.md, docs/research/*.md, research/*.md, research/adversarial-case-library.md, research/compiled/{concept-slug}.md
sources: 1
  DATA: BASE: name
table_claims: 8

end-knowledge-index -->
