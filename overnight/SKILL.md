---
name: overnight
description: "Use when: /overnight, 'going to bed', 'overnight plan', or setting standing orders for a multi-hour unattended run (budget cap, deferred decisions, quota fallback, morning summary). NOT a single moonshot (/anakin) or session closeout (/rsi close)."
user-invocable: true
argument-hint: "[budget e.g. $5 or 70u Colab] [until e.g. 12:00] [--critique-min N] [goals/handoff notes]"
---

# Overnight — Autonomous Standing Orders

Encode Markus's overnight operational clauses once in `<repo>/.claude/mission-state.md` so every turn, post-compaction resume, and peer session inherits them automatically via `session-state-refresh.py`.

## Phase 1 — Read Current State & Parse Standing Orders <- Procedural

1. Read `<repo>/.claude/mission-state.md` if it exists (preserving `## Graveyard` and `## Next Priorities`, which `session-state-refresh.py` protects from truncation).
2. Extract parameters from `$ARGUMENTS` and conversation context — do not invent ungranted permissions:
   - **`budget_cap`**: Material spend cap authorized by Markus (if unspecified: **prepaid Colab + sub-`$0.50` cloud probes/evals/smokes allowed; no unapproved multi-dollar paid training**). Never invent artificial `$0` micro-caps that block cheap off-laptop probes or Colab runs.
   - **`defer_human_decisions_until`**: Wall-clock cutoff (default: **`tomorrow 12:00`** local time). Reversible/technical choices are resolved via primary evidence or `/critique`; genuine taste, telos, spend-over-cap, or irreversible/external choices are logged to `morning_summary` instead of blocking.
   - **`quota_fallback`**: On 429 / 5h limit / transient drop, reroute across available subscription seats per `/model-guide` (`llmx` / sibling seat) or wait for reset; **never** silently switch to metered API billing without explicit authorization.
   - **`peer_handoff`**: Target session/branch/merge policy when done (e.g., `merge verified commits to main + post summary via session-state-refresh.py --post "<msg>" --to broadcast`, or hand off to named peer `<sid8>`).
   - **`morning_summary`**: Exact artifact path (default: `.claude/overnight-summary-YYYY-MM-DD.md`).
   - **`anti_local_minima`**: Concrete pivot rule — after 2 consecutive misses or a flat metric, stop tuning the same knob and escalate via `/rsi` (or `/anakin` for a radical bet); optionally arm a self-prompt timer (Phase 3) to re-evaluate progress.
   - **`periodic_critique`**: **Opt-in only** (`off` by default unless requested via `--critique-min N` or explicit prompt). When enabled, use `/critique --cadence <N> --effort high --post-if-blocking` (never `max`, never a Stop hook).

## Phase 2 — Update `<repo>/.claude/mission-state.md` <- Template

Write or update the `## Overnight Standing Orders` section in `<repo>/.claude/mission-state.md`, removing any stale prior overnight block so the **entire file stays strictly ≤40 lines and ≤2200 chars** (`session-state-refresh.py` truncates beyond 45 lines / 2200 chars).

```markdown
## Overnight Standing Orders (YYYY-MM-DD)
- **Budget cap:** <authorized cap> (Colab + sub-$0.50 probes/evals ok; no unapproved >$0.50 training)
- **Defer human decisions until:** YYYY-MM-DD 12:00 (resolve reversible/tech via evidence or `/critique`; log taste/spend/irreversible items to morning summary)
- **Quota fallback:** Reroute to available subscription seats (`/model-guide`); never auto-enable metered API
- **Anti-local-minima:** After 2 misses or flat metric, escalate via `/rsi`; do not polish flat curves
- **Periodic critique:** off (or `opt-in every <N>m, effort=high, --post-if-blocking`)
- **Peer handoff:** Land verified commits on `main`; post completion via `session-state-refresh.py --post`
- **Morning summary:** `.claude/overnight-summary-YYYY-MM-DD.md`
```

Verify the final line count and byte count (`wc -lc <repo>/.claude/mission-state.md`): must be **≤40 lines** and **≤2200 bytes**. Because `session-state-refresh.py` watches `mission-state.md` mtime, updating the file automatically refreshes standing orders on the next turn and after compaction.

## Phase 3 — Arm Optional Cadence & Start Executing <- Procedural

1. If `periodic_critique` was requested, arm an opt-in recurring check per `/critique` (`--cadence <min> --effort high --post-if-blocking`) using `/loop` in Claude Code, or `schedule` / `lane` where the harness provides them. Claude Code's `/schedule` creates a cloud task: it cannot see this checkout and runs at most hourly. Never install a Stop hook.
2. If an anti-local-minima self-prompt timer was requested, arm a recurring reminder the same way (e.g., every 60–90m) that checks commits, active jobs, and whether the current approach is stuck in a local basin.
3. Confirm the standing orders in ≤5 lines and **immediately begin executing the queued work** (do not stop to ask "shall I start?").

## Phase 4 — Morning Summary Contract <- Template

Before winding down (or after each major milestone overnight), update the `morning_summary` file concisely:

- **Landed:** commits (`git log --oneline`), verified receipts/tests, and delta vs start. Take each result from git, the task log or the exit record, not from an agent's message: one [reported the result of a task that was still running](../model-guide/references/BENCHMARKS.md#working-style-neon-and-opus).
- **Spend & quota:** actual `$` spent vs `budget_cap`, any quota reroutes.
- **Ruled out:** failed hypotheses with root cause (mirrored to `## Graveyard` if durable).
- **Deferred human decisions:** numbered list of genuine taste/spend/irreversible calls awaiting Markus, each with your recommended option and evidence.

## Guardrails

- **Never fabricate multi-dollar budget:** Unspecified spend allows prepaid Colab and sub-`$0.50` probes/evals/smokes, never unapproved paid training campaigns.
- **Never stop to ask mid-night** on reversible local, Colab, or sub-`$0.50` decisions; follow `defer_human_decisions_until`.
- **Never exceed 40 lines / 2200 chars** in `mission-state.md`; keep `## Graveyard` and `## Next Priorities` intact.
- **Never wire Stop hooks** for overnight loops or periodic critiques.

$ARGUMENTS
