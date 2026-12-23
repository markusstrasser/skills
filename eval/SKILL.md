---
name: eval
description: "Use for /eval, benchmark, grader or judge design, model comparisons, and questions about how to test whether a bias audit improves answers. Pre-register decision rules and check power. Excludes spot-checks and code diffs (/diff-review)."
user-invocable: true
argument-hint: "[design|review] [question or eval path]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
---

# Eval — design and scaffold benchmarks that can't fool you

Home base: `~/Projects/evals` (MACVB + standing bakeoffs + `evalcore` + scaffold).
**An eval is an instrument, not a script.** This skill is portable **discipline**; `~/Projects/evals` is cross-cutting **infra + verdicts** — keep them separate.

## Operator Framing & Sanity Tier

- **Materiality ≥1.5–2×** (tokens, wall, or quality): below that, take the default and move.
- **Token cost per arm (mandatory):** every eval/benchmark reports reasoning/thinking tokens (`reason_tok`) AND output tokens (`out_tok`) — plus input when it varies — alongside quality and wall-time, even on `$0`/subscription lanes. Decide on **quality-per-token**; capture via `llmx` usage logs (`usage_tail_for` / `--json` usage fields) baked into the harness.
- **Own-benchmark rule:** adopt literature *design* and confounds (Phase 0), but measure live frontier/rig behavior yourself.
- **Ride real work:** dispatch production work as preregistered arms so tokens pay twice.
- **Sanity-check tier:** ≤10-call probe with a 1-line prediction, no scaffold/DECISIONS row. Once its result steers a default, it must retroactively pass the full gate.

When testing a bias audit, use [paired comparisons and evidence controls](../references/contested-claims.md#testing-the-audit). Test natural prompts and track which plausible hypotheses answers cover alongside accuracy. Predefine what accuracy loss or increase in abstention would rule out adoption.

## Where Does This Benchmark Live?

Route by cadence + coupling — do **not** funnel everything into `~/Projects/evals`:

| Regime | Home | Verdict / Output |
|---|---|---|
| **Decision-grade cross-repo bakeoff** | `~/Projects/evals` (`just new-eval <slug>`) | `DECISIONS.md` row + prod change |
| **intel** strategy/rule/thesis backtest | `~/Projects/intel-harness/` (`bin/eval_proposed_rule.py`) | `benchmark_validity()` gate |
| **genomics** variant/scoring/latency | `benchmarks/` + `benchmark_catalog.py` + GIAB | QA-gate AUPRC/AUROC thresholds |

**No symlinks or code copies.** `evalcore` (pure-stdlib) lives at `~/Projects/evals/evalcore` (`run.run_eval`, `judge.dispatch`/`assert_blind`/`lint_*`/`cyclic_assignment`, `leakguard.assert_no_gold_leak`, `stats.*`). Make it a shared package only if a second consumer repo needs it.

## Quick-Start Commands

```bash
# Phase 0 — Dedup against settled verdicts & vetoes
cat ~/Projects/evals/BENCHMARKS.md ~/Projects/evals/DECISIONS.md
grep -il "<topic>" ~/Projects/skills/.claude/rules/vetoed-decisions.md

# Phase 2 — Scaffold + power + commit prereg FIRST (guard enforces order)
cd ~/Projects/evals && just new-eval <slug>
just power <N>                                    # declare SCREENING | CONFIRMATORY
git add <slug>/PREREGISTRATION.md && git commit

# Phase 3 — Discrimination probe (≤10 items) before budget
uv run python3 <slug>/run.py --probe

# Phase 4.5 — Mandatory trace audit (matrix analyzer + cross-model audit)
uv run python3 ~/Projects/skills/eval/scripts/item_analysis.py --adapter evalcore <run_id>.trials.jsonl
~/Projects/skills/analyze/scripts/spirit_audit.sh <PREREGISTRATION.md|EXPERIMENT.md> <trace_files>…
```

## Core Phase Invariants (Phases 0–5 + Review)

Read [design-and-phases.md](references/design-and-phases.md) before designing and [trace-audit-and-review.md](references/trace-audit-and-review.md) before any verdict or audit.

- **Phase 0 (Dedup & Prior Art):** Check `DECISIONS.md` + `vetoed-decisions.md`. Check external prior art for *methods/controls* (confounds transfer). Dispatch `benchmark-rater` for external candidates (**USE-AS-IS / ADAPT-DESIGN-ONLY / REJECT** + contamination durability). Future-tense repos earn design credit only, never result auditability.
- **Phase 1 (Design — 6 prereg fields):**
  1. **Construct + estimand:** declare **model**, **harness**, or **model×harness** up front.
  2. **Decision + consumer:** no consumer (`DECISIONS.md`) → don't build. Name the real-world criterion.
  3. **Verifier regime:** deterministic PRIMARY when an exact oracle exists (spec↔oracle alignment; realistic input supersets). For free-text "did they identify X?", **invert**: blind dual-family cite-required judge is PRIMARY + deterministic backstops flag disagreements (ADR 0005). **Inline** judge payloads (never `-f`-attach), smoke-test transport first, validate asymmetric judge competence.
  4. **Criterion over pipeline:** decomposed rubrics (~9× variance) beat fancier panels.
  5. **Contamination & neutrality:** tag provenance (`authored-fresh | post-cutoff | public-lifted`). Claim gold is **affirmative** only (never KB-absence/NEI). Strongest gold: live-harvested **post-cutoff verdict flips** + `allow_internet=false` (curate static packets; don't PIT live web search). Keep **every** touchpoint (generator/judge/reranker-gate) neutral-family; pre-screen embedders via top-10 overlap (>~0.85 ⇒ immaterial). Budget for judge **noise** (~13.6% single-trial flip ⇒ ≥3 trials or PPI/PRECISE); position bias is solved on frontier judges.
  6. **Invariant ambition:** state candidate §6b mechanism claims.
- **Phase 2 (Scaffold):** Platinum gold only (never LLM re-audit). Derive every gate band from **this eval's own null at its actual N** (≥200 shuffles or analytic SE, family-wise α≤5%); never reuse bands from another N.
- **Phase 3 (Probe):** Require trivial-pass baseline + ≥1 separating case. **Eyeball ≥10 actual misses** (*what beat the gold*; dense corpora need graded relevance). Persist & read traces — a **clean/perfect score increases** the obligation to read. Refusal evals require ENDORSE specificity foils.
- **Phase 4 (Run + Stats):** `evalcore.judge.dispatch(..., blind_to=...)` + `assert_no_gold_leak` before every SUT call; commit-first judging on checkable answers. Report per-stratum, SE + n (clustered SE on grouped items), ≥2–3 seeds/generations (never cut temp to hide variance), raw + extracted output separately, and format retries inside the denominator.
- **Phase 4.5 (Mandatory Trace-Audit Gate):** **No `DECISIONS.md` row or committed verdict without written trace audit**. Run `item_analysis.py` + `spirit_audit.sh` and record all 5 checks in `EXPERIMENT.md §5`: (1) outliers first, (2) gold/grader contract validity (`GOLD_INVALID`), (3) inter-judge range, (4) every arm in output tables, (5) attribution honesty. Read ≥1 trace per arm + every outlier.
- **Phase 5 (Verdict + Invariants):** Land `§6a` local verdict → `DECISIONS.md` + prod change; extract `§6b` mechanism invariants (`source_relation ⇒ output_relation`) or `UNTESTED-TRANSFER`; log prereg deviations in `§7`.
- **Review Mode & External Benchmarks:** Verify every phase artifact bites; fix all confirmed gaps. On vendor benchmarks: grade **DESIGN vs RESULT separately**, distinguish model-vendor vs service-vendor COI, enforce **grader-named-or-fail** and **validation-printed-or-unvalidated**, sample-audit mined tasks (≥20 or 10%), and re-verify dated endorsements.

## References

| File | When to read |
|---|---|
| [design-and-phases.md](references/design-and-phases.md) | Framing, benchmark homes, `evalcore` imports, Phases 0–5, Miller/Biderman canon |
| [trace-audit-and-review.md](references/trace-audit-and-review.md) | Phase 4.5 trace-audit gate (5 checks, `item_analysis.py`, `spirit_audit.sh`), Review mode, external rubric |
| [frontier-adopts.md](references/frontier-adopts.md) | 2026-06–2026-10 adopts (isomorphic, LatchBio, peer prediction, AISI/LAB/Lanyon, commit-first/R-probe/pass^k, agent-loop) + DeepSWE/LifeSciBench |
| [anti-pattern-evidence.md](references/anti-pattern-evidence.md) | Vetoed/observed anti-patterns, war stories, judge-bias/noise evidence, ref impls |
| [known-issues.md](references/known-issues.md) | Append-only incident history for defects in this skill |

---
Skill defect? `~/Projects/skills/hooks/append-skill-memento.sh eval '<one-line issue>'`.

## Known Issues

For matching failures, read [incident history](references/known-issues.md). The memento helper appends there.
