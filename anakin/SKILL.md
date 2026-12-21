---
name: anakin
description: "Use when: /anakin, 'master jedi', 'chosen one', or autonomous 10x moonshot dispatch for a radical unification, abstraction, or research breakthrough you wouldn't usually dare tackle. Zero-interview: scans graveyard/history, nominates 1-2 high-leverage bets, runs fast pre/post cross-lab sanity checks, dispatches unconstrained xhigh isolated worker(s). NOT interactive brief rewriting (/ambition) or pure ideation (/brainstorm)."
user-invocable: true
argument-hint: "[domain, problem, or target repo/subsystem]"
effort: high
---

# Anakin — Zero-Interview Autonomous Moonshot Dispatch

Send 1–2 unconstrained top-effort workers after the radical unification, abstraction collapse, or research breakthrough that ordinary incremental work would never dare attempt. No interview, no committee ceremony, no re-running dead ends.

- Need an interactive interview to rewrite an operator brief? Use `/ambition`.
- Need divergent idea coverage without execution? Use `/brainstorm`.

## Phase 1 — Graveyard & Prior-Art Scan <- Procedural

Before nominating anything, check what has already been tried, ruled out, or landed so workers never rediscover dead ends:

1. Read `<repo>/.claude/mission-state.md` (especially `## Graveyard` / ruled-out items) and recent git history (`git log --oneline -20`).
2. Query prior sessions and memos:
   ```bash
   agentlogs search --project "$(basename "$(git rev-parse --show-toplevel 2>/dev/null || pwd)")" "<topic keywords>" --limit 10
   ```
3. For ML, research or active literature, use `frontier brief --auto . --days 7 --no-screen --limit 10` for a project overview. When recent developments in a tracked field matter, give workers the path to one [shared Frontier scan](../research/references/tool-routing.md#frontier-for-agents).

Extract a crisp **3–5 line graveyard summary** (what failed and *why*) to hand to every worker.

## Phase 2 — Nominate 1–2 Radical Bets <- Criteria

Pick **1–2** moonshots (never 5 weak ones). A qualifying bet must satisfy all four:

- **Step-function payoff:** >3× speedup, architectural collapse (deleting a whole layer/class of bugs), or a genuinely new mechanism/research insight with "light coming through the cracks."
- **Non-graveyard (or explicitly reopened):** Not ruled out in Phase 1 — or explicitly names the broken assumption / regime shift that invalidates the prior kill.
- **Concrete falsifier:** Names the exact benchmark, invariant, reproduction, or positive+negative control that proves it works or kills it fast. Tag load-bearing thesis premises inline (`[source | derived | standard | assumed]`) so Phase 3 attacks `[assumed]` claims first.
- **Bounded blast radius:** Can be prototyped and verified inside an isolated sandbox without breaking `main` or burning unauthorized spend.

If nothing clears the bar, say so plainly and stop — do not dispatch incremental polish dressed up as a moonshot.

## Phase 3 — Fast Pre-Dispatch Sanity Check <- Guardrail

Before launching a long or costly worker, run **one** lightweight cross-lab check (`effort=high`, never `max`; target ≤5 min) — skip when a local, Colab, or sub-`$0.50` empirical probe tests the thesis directly faster than prose debate:

- **Question to ask:** *"Is this bet dead on arrival due to a math/physics flaw, a hidden constraint in the codebase, or an obvious simpler path? Give only decision-flipping objections."*
- Kill or sharpen bets that fail pre-dispatch sanity on hard math/physics flaws. If a reviewer objection is faster to settle with a Colab or sub-`$0.50` empirical probe than prose debate, run the probe instead of deferring. Do not expand this into a multi-round `/critique`.

## Phase 4 — Dispatch Unconstrained `xhigh` Isolated Worker(s) <- Procedural

Launch 1 worker per surviving bet (parallel when 2 bets are independent):

- **Isolation:** Always give each worker its own clean working copy — git worktree (`lane` / subagent worktree) or swarm `workspace:"share"`. Never edit the main checkout directly.
- **Seat & effort:** Pin top reasoning effort (`xhigh` on `agy` / Codex `gpt-6.3-astra`, `max`/`high` on Claude Opus/Fable per `/model-guide`). Never silently downgrade effort without reporting it.
- **Unconstrained brief:** Give the worker:
  1. The moonshot thesis + why it matters.
  2. The Phase 1 graveyard summary (exact dead ends not to repeat).
  3. File/sandbox ownership and the concrete falsifier / verification bar.
  4. Explicit freedom: *"You are unconstrained on method. Follow the strongest signal; delete/unify aggressively rather than bolting on wrappers. If you prove the thesis dead, return the falsification cleanly instead of forcing slop."*

## Phase 5 — Fast Post-Completion Sanity Check & Landing <- Guardrail

When a worker returns:

1. Verify the concrete artifact independently (run its positive + negative control, inspect the diff/receipts — never trust prose summaries alone).
2. Run a fast **blind** cross-lab post-check on **`gpt-6.3-astra` and `claude-opus-5-6`** (`effort=high`, running both in parallel as a dual-lab second opinion for consequential merges to `main`, feeding the actual git diff/code + raw metrics **without** the worker's PASS badge or self-verdict first, strictly for silent math/semantic/regression bugs or slop) before promoting or merging anything to `main`.
3. **Outcome:**
   - **Verified win:** Merge/land cleanly on `main` (or present the verified diff/artifact if gated by spend/irreversibility).
   - **Clean falsification:** Append 1 line to `<repo>/.claude/mission-state.md` `## Graveyard` with the exact failure mechanism and `regime_validity` so future sessions don't retry it.

## Guardrails

- **Zero interview:** Do not stop to ask Markus clarifying questions unless blocked by unapproved material spend (`>$0.50`/run), irreversible/destructive shared state, or genuine taste/telos ambiguity.
- **Don't over-constrain the Jedis:** Specify the goal, graveyard, and falsifier — never micromanage implementation steps.
- **No review bloat:** Pre- and post-checks are short `high`-effort falsification filters, not multi-axis committees.

$ARGUMENTS
