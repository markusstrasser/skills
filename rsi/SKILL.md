---
name: rsi
description: "Use when: /rsi (active anti-local-optimum & self-building harness: 4-stage Pareto escalation, boundary truth-plane checks, $0 paired probes, blind challenger, class-level fixes) OR /rsi close ('ok session end', single-session retro, noop-biased infra/tool/goal closeout, doc+checkpoint sync across Claude Code, Codex, and agy). NOT cross-session fleet mining (/observe health)."
user-invocable: true
argument-hint: "[diagnose|harden|close]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
---

# RSI — Active Local-Optimum Breaker & Session Close

Two modes:
- **Mode 1 — Active RSI (`/rsi`, `/rsi diagnose`, `/rsi harden`)**: mid-project whenever a metric plateaus, two probes miss in one mechanism family, a working baseline may sit on a low ceiling vs a frontier primitive or `>3×` throughput multiplier, a diagnostic looks suspiciously clean/broken, or a bug slips through that a boundary check should have caught.
- **Mode 2 — Session Close (`/rsi close`)**: cross-harness (Claude Code, Codex, `agy`) single-session retro, noop-biased closeout, and doc/checkpoint sync. Do not run mid-goal unless explicitly invoked.

---

## Mode 1: Active RSI — Pareto Escalation & Self-Owning Harness

**Core failure mode:** testing *inside* the first plausible explanation and shipping speculative code or unverified proxy diagnostics instead of discriminating assumptions cheaply. Details & cases: `references/active-rsi.md`.

### 1. Boundary Truth-Plane Checks (inside producing commands, not prose)

1. **Target-runtime load & step smoke:** Load saved incumbent *and* candidate in the target runtime and take a real step before launching.
2. **Fail-loud aggregation conservation:** Reject missing/duplicate keys, mismatched seeds/roots, and broken conservation (`W + L + D == games`); never emit paired SEs across unpaired roots.
3. **Diagnostic self-controls:** Every new metric/eval requires a **positive control** (native engine signal end-to-end), **negative control** (inactive/masked support gives exact `0` contrib and finite `0` grad, never `0 * inf = NaN`), and **trivial comparator** (dumb baseline).
4. **Hermetic standalone check:** Run standalone artifacts with `HOME=$(mktemp -d)` and caches disabled so warm `~/.cache` paths cannot mask missing deps.
5. **ML preflight, cadence, capacity & 7-vertical confounders:** Use `/ml-ladder` (`ml-ladder/SKILL.md` + `scripts/preflight_check.py`) as the single source of truth; do not duplicate ML checklists here.

### 2. Four-Stage Pareto Escalation Order

Before escalating code, PRs, or compute under uncertainty, climb in order (details: `references/active-rsi.md`):

1. **Stage 0 — Discriminating Formal / Code Check** *(when math, semantics, or invariance is load-bearing)*: Verify equations, units, bounds, masks, or invariances on exact code slices — local check first; run a cross-lab formal proof only when local checks cannot decide.
2. **Stage 1 — Raw-Trace & `$0` Frozen-Data Probe:** Inspect raw traces (`grep`/`cat`, never summaries) and run `$0` paired sham → 1-step → sustained interventions on existing artifacts before writing training code or spending compute.
3. **Stage 2 — Cheap / Parallel Prototype** *(default open for high-upside bets)*: Test high-upside mechanisms cheaply (`$0` Colab / `<$0.50` / 15–30 min falsification probe) on ceiling upside and falsification cost without waiting for the current baseline to fail first, before paying full PR/review/landing tax. **Preserve raw receipts and what failed** in the owning ledger/memo to prevent amnesiac repetition, not to lock whole families behind `"revisit only if"` gates (optional `one_line <= 140c` signage is non-evidentiary).
4. **Stage 3 — Land Proven Winners & Disclose L2+ Changes:** Land validated changes and explicitly surface non-obvious reward, eval, metric, data-filter, or architecture changes in the owning artifact/PR.

### 3. Named-Alternative Reopening & Blind Challenger

When stuck (2+ consecutive failures in the same mechanism family or plateau) and cheap local discrimination is exhausted, run the narrative-blind cross-lab challenger script — it strips agent prose/commit subjects/verdicts and sends only the goal, git diffstat, and machine ledger fields to a different lab's model:

`python3 ~/Projects/skills/rsi/scripts/challenger.py --repo .`

The script writes a SHA-bound `challenger-receipt/1` (`NOOP`, `CHALLENGE`: `load_bearing_assumption`, `distinct_alternative`, `cheapest_probe`, `kill_rule`, or `UNAVAILABLE` if offline/quota-limited) to `<git-common-dir>/rsi-challenger-receipts/`. When local tweaks are basin-bounded, pull outside ideas via `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and `frontier hot --days 7`.

### 4. Self-Owning Harness Loop (class-level fixes)

When a bug is caught, record its **defect category** and the **boundary check** that catches the whole class:
- **First occurrence:** Land a positive-control regression test or report-only alarm proving it fires on broken runs and stays quiet on healthy ones.
- **Second occurrence:** Prefer an assertion inside the producing command. Route shared rule, prompt, skill, or hook changes to [paired replay](../observe/references/replay.md) in `/observe health` before promotion. Delete noisy checks.

---

## Mode 2: `/rsi close` — Single-Session Retro, Noop-Biased Closeout & Doc Sync

Works identically across **Claude Code**, **Codex**, and **Antigravity (`agy`)**. Trigger on `/rsi close`, "ok session end", single-session retro, or pre-compaction wrap-up.

1. **Single-session retro (raw turns, local only):** Skim *this* session's raw turns for tool failures, operator steers, and time sinks (marking agent-chosen vs harness-imposed). Report 0–2 concrete items; **0 / `noop` is expected and healthy**.
2. **Noop-biased infra & goal check (No Iatrogenic Harm):** Ask whether anything is *strictly better* to fix, simplify, or delete across tools, hooks, skills, or goals (and when adding machinery, what can be deleted or collapsed). If near Pareto, say `noop`. Fix obvious reversible local bugs with a verifier; emit at most **one** `[obs]` or shared proposal backed by a verified incident.
3. **Docs & checkpoint sync:** Update only owning docs whose truth changed (`CLAUDE.md`, `<repo>/.claude/mission-state.md`, memory pointers) by deleting stale lines rather than appending contradictions. Check `git status`; update your session-stamped checkpoint if continuing, or delete **only** your own session checkpoint once finished.

**Vetoes:** Never hook `Stop`; no LLM on `SessionEnd`; never trust goal-achieved without independent verification; `noop` beats speculative churn.

$ARGUMENTS
