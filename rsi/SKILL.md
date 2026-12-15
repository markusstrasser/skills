---
name: rsi
description: "Use when: /rsi (active anti-local-optimum & self-building harness: break flatlines/plateaus, build boundary truth-plane checks, run $0 paired interventions, convert catches into class-level checks) OR /rsi close ('ok session end', session closeout, no-iatrogenic-harm infra/tool/goal review, doc+checkpoint sync, Tier-1 digest verify & ack across Claude Code, Codex, and agy). NOT deep multi-session retro (/observe retro)."
user-invocable: true
argument-hint: "[diagnose|harden|close]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
effort: high
---

# RSI — Active Local-Optimum Breaker & Session Close

Two modes:
- **Mode 1 — Active RSI (`/rsi`, `/rsi diagnose`, `/rsi harden`)**: mid-project whenever a metric plateaus, two probes miss on one theory, a diagnostic looks suspiciously clean/broken, or a bug slips through that a boundary check should have caught.
- **Mode 2 — Session Close (`/rsi close`)**: cross-harness (Claude Code, Codex, `agy`) noop-biased session-end rubric + doc/checkpoint sync + Tier-1 digest verify & ack. Do not run mid-goal unless explicitly invoked.

---

## Mode 1: Active RSI — Escape Local Optima & Build Your Own Harness

**Core failure mode:** testing *inside* the first plausible explanation instead of testing the explanation itself — and shipping proxy diagnostics without positive, negative, and trivial controls. Full checklists and Arena case studies: `references/active-rsi.md`.

### 1. Boundary Truth-Plane Checks (inside producing commands, not prose)

1. **Target-runtime load & step smoke:** Load saved incumbent *and* candidate in the target runtime and take a real step before launching.
2. **Fail-loud aggregation conservation:** Reject missing/duplicate keys, mismatched seeds/roots, and broken conservation (`W + L + D == games`); never emit paired SEs across unpaired roots.
3. **Diagnostic self-controls:** Every new metric/eval requires a **positive control** (native engine signal end-to-end), **negative control** (inactive head/masked support gives exact `0` contrib and finite `0` grad, never `0 * inf = NaN`), and **trivial comparator** (dumb baseline).
4. **Cadence & budget forecast on tick 1:** Log real optimizer steps (`actor_steps`, `critic_steps`, `rollouts_done`) and project full-run counts on step 1.
5. **Capacity, routing & utilization gate (day 1):** Log encoder/memory/critic param shares, hardware roofline utilization, per-group grad/attention norms, and live stream stomp share before tuning knobs.
6. **Cross-Vertical Confounder Sweep (7 verticals):** Before attributing a result to an algo/arch/HP or entering a graveyard kill, audit **Data × Compute × Eval × Affordance × Representation × Infra × Epistemics/Graveyard** via `ml-ladder/scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` and `just -f ~/Projects/agent-infra/justfile confounder-sweep`, tagging `regime_validity`: `MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`.
7. **Hermetic standalone check:** Run standalone artifacts with `HOME=$(mktemp -d)` and caches disabled so warm `~/.cache` paths cannot mask missing deps.

### 2. Five-Stage Anti-Local-Optimum Escalation Ladder

After two misses or a flat score, stop retrying the same explanation and climb one rung at a time (details: `references/active-rsi.md`):

1. **Stage 0 — Matched trace diff:** Compare 5–10 wins vs 5–10 losses on the *same* seeds/opponents by stage (`no_contact` / `stalled` / `active`), reading raw events, not pooled means.
2. **Stage 1 — `$0` paired intervention:** Sham → 1-step → $k$-step → sustained takeover on paired seeds before spending compute.
3. **Stage 2 — Receipts, tradeoffs & power check:** Check per-slice dissociation, multi-seed noise floor, and real step counts.
4. **Stage 3 — Unprimed cross-lab challenger:** Send one reviewer raw receipts + matched traces + code paths (no leading hypothesis); ask for *the cheapest test that could change the next action*.
5. **Stage 4 — Structural lever shift:** Move up a structural lever and pull fresh outside ideas via `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and `frontier hot --days 7`.

### 3. Self-Owning Harness Loop (class-level fixes)

Every time a bug is caught (by you, a review, or the operator), **never stop at the point fix** — explicitly record: (1) its **defect category** (unless truly one-off), (2) **what boundary check would have caught the entire class automatically**, and (3) either land that class-level check or explicitly log the category so we stay aware of the blind spot:

- **First occurrence:** Add a positive-control regression test or report-only receipt/alarm proving it fires on broken runs and stays quiet on healthy ones.
- **Second occurrence of the same class:** Promote to a fail-loud assertion inside the producing command.
- **Anti-bloat rule:** Never add generic prose, Stop-hooks, or gates without a positive control. Delete noisy checks.

---

## Mode 2: `/rsi close` — Noop-Biased Closeout, Doc Sync & Digest Ack

Works identically across **Claude Code**, **Codex**, and **Antigravity (`agy`)**. Trigger on `/rsi close`, "ok session end", pre-compaction wrap-up, or a `SessionStart` close-digest nudge.

### 1. Noop-Biased Infrastructure & Goal Review <- Criteria

Ask honestly across this session's concrete evidence (not speculation):
- Is there anything **strictly better** we can improve, **eradicate**, or rethink across **smart tooling, hooks, skills, MCPs, or project goals**?
- Were there any **wasted efforts**, **stupid/noisy rules**, or **bad infrastructure issues** that slowed us down or caused friction?

**No Iatrogenic Harm Rule (MANDATORY):**
- **"Nothing strictly better / noop" is a fine, expected, and common answer.** If we are near Pareto, say `noop` plainly and close out cleanly.
- Prefer **deleting or simplifying** bad/noisy rules, hooks, or wrappers over adding new machinery.
- Act on an obvious, reversible, strictly-better local fix with a clear verifier; for shared/cross-project/hook changes, emit at most **one** concrete proposal (or `[obs]` entry) backed by a verified incident — never invent busywork.

### 2. Docs & Checkpoint Sync (before compaction / closeout) <- Procedural

1. **Sync durable truth:** Update only the owning docs whose behavior changed this session (`CLAUDE.md`, `<repo>/.claude/mission-state.md` Graveyard/Next Priorities, `improvement-log.md`, or topic memory file + one `MEMORY.md` pointer line). Delete stale statements rather than appending contradictions.
2. **Hygiene & checkpoint:** Check `git status` for stranded uncommitted edits; update your session-stamped checkpoint if work continues, or delete ONLY your own session checkpoint if all tasks finished.

### 3. Tier-1 Close Digest Verify & Ack (when present) <- Procedural

If a Tier-1 close digest exists (or was nudged at `SessionStart`), run the cross-harness verify-and-ack flow (full CLI, `operator_dx_reflex` schema, hindsight queue, and backpressure gate in `references/close-digest-mechanics.md`):

1. **Load digest:** `uv run --project ~/Projects/agent-infra python3 ~/Projects/agent-infra/scripts/reflect_session_close.py --latest-digest "${CLAUDE_SESSION_ID:-}"` (if exit 1, run `--drain` once and retry; still none → skip Step 3). Never ack blindly from shared `.claude/current-session-id` when peers are active.
2. **Verify one load-bearing claim:** Re-run or inspect primary receipts/tests for `verify_hint` (never trust proxy narrations).
3. **Record at most ONE structural capture + `--ack <SESSION_ID>`** (append `--hindsight` only for real `DERIVABLE` / `NON-DERIVABLE` judgments).

### Vetoes

- **Never hook Stop for this workflow**
- No LLM on SessionEnd
- Do not trust goal-achieved without independent verification
- Max one `[obs]` OR one steward proposal per close; `noop` beats speculative churn

$ARGUMENTS
