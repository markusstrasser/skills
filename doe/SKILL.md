---
name: doe
description: "Use when: /doe, designing a NEW experiment/probe/prereg from hypothesis+budget — arms, shams, controls, power, stopping rule. Complements /eval and dispatch_lint. NOT grading an existing design (/eval review) or code diffs (/diff-review)."
user-invocable: true
argument-hint: "[hypothesis] [budget]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
---

# DoE — generate an experiment design that survives its own attack

Given a hypothesis and a budget, write the fill-in design doc (arms, shams, controls, bands, power, stopping rule), checked against `references/failure-catalogue.md`: this project's own dated, attack-caught design defects. `/eval` grades and scaffolds benchmarks; `dispatch_lint` refuses launches without a prereg; neither writes the design.

**Boundary:** scoring INDIVIDUAL ITEMS against a gold/judge/oracle → `/eval`. Comparing ARMS of a live experiment/episode to isolate which mechanism caused a difference → `/doe`. They compose: step 7 hands grader validity to `/eval`'s discipline. Why this is a sibling skill rather than an `/eval` mode: `references/family-fit.md`.

The catalogue is the evidence base. Classical DoE (`references/classical-doe.md`) supplies vocabulary and formal backstops; a design that cites textbook DoE without checking the catalogue is not done.

**Full wording, evidence and incident detail for every step below: `references/protocol-full.md`.** Read a step's full text there when the step fires on your design and the one-liner leaves the check ambiguous. Read the catalogue entries behind the tags, not just the tag names: their quoted language makes each check applicable.

## The protocol — fill in this template, in order

Write the answers into the design doc as you go; this IS the prereg, not a summary of it.

### 1. Construct
Name WHICH causal channel X moves, and what the result would look like if X moved something else. (`ratchet-untransported-target`, `cert-distill-scorer-vacuity`.)

### 2. Arms — rule-privilege check
For every contrasted PAIR of arms: are they graded under the identical, FULL sound rule, or does the instrument structurally favor one arm's behavior? A shared function is not automatically fair. (`rule-privilege-asymmetry`.)

### 3. Sham ladder
- Bundled treatment → one treatment-vs-control arm cannot attribute the effect; build a ladder.
- **SHAM-0** first (cheapest): does treatment beat the naive baseline at all, same budget/metric? If not, stop.
- **Disabled-feature sham (mandatory for any new mechanism, wrapper, or gate):** run the exact same harness/wrapper/budget with the feature's decision output disabled (`identity / zero / no-op`) and require baseline parity — structural/unit checks pass disabled shams (`sham-integrity`).
- **SHAM-A/B/C**: each strips exactly ONE component; run cheapest-and-most-damning first (content-scramble usually sharpest). (`sham-integrity`.)
- **Bundle-screen vs interaction attribution**: A flat bundle kills nothing unless each component's manipulation check fired (one toxic change can mask a working one). A winning bundle establishes joint effect in the tested regime only; for an interaction claim, run the smallest unaliased contrast (at k ≤ 3 and cheap/inference arms, run the full 2^k — a 3-factor half-fraction aliases main effects with 2-factor interactions).
- **Treatment information budget**: for any arm that compresses/summarizes context, compute per-unit tokens (total ÷ units) and name the primitives the observable needs; if they cannot fit, the arm is STARVED and the design measures compression loss. (`treatment-starvation`.)

### 4. Controls
- Under the EXACT grading rule, can the negative control possibly pass? A control that can never pass is as broken as one that can never fail. (`negative-control-cannot-pass`.)
- Any floor/anchor sizing an effect must be measured on the SAME policy/condition as the arm it anchors; a borrowed baseline is invalid until checked. (`zero-context-floor-invalidity`.)

### 4a. Dependency-claim verification
- Every "already exists / already provides / X carries Y / converter closes items N-M" sentence is a CODE FACT: verify it AT the cited artifact before it justifies a formula, checklist item or ratification.
- Verify the ENUMERATION of legal values, not just a field's presence.
- Re-run the check at LAUNCH for any dependency that did not exist at design time. (`dependency-claim-unverified`, `prose-asserts-a-code-fact`.)
- Name the verification mode per claim: **grep** (static existence/enumeration), **derivation** (structural/math relation: compare actual definitions), **runtime assert with declared fallback** (resource from a stochastic process). A claim naming no mode is unverified.
- **Premise provenance:** tag every numeric/domain premise inline as `[source]` (pinned file/run/paper), `[derived]` (computed from `[source]`), `[standard]` (named convention), or `[assumed]` (ungrounded guess — any `[assumed]` premise touching a pass/fail gate blocks launch until grounded or tested by an arm).

### 4b. Eligibility-provenance and witness-pair tables (both mandatory)
- **Eligibility-provenance**, one row per measured quantity: what decides inclusion in its scored/denominator set; is that fixed independent of arm behavior? If not, argue treatment-independence or flag it INADMISSIBLE as a primary observable on that stratum.
- **Witness-pair**, one row per gate/bound/threshold/falsifier: one concrete reachable PASS input and one FAIL input.
- "N/A — no gates / no arm-dependent quantities" is a legal row, not an exemption. Run the project's refuse-to-launch gate (arc-agi: `just dispatch-lint`) before spend.

### 4c. Data-vs-compute confounder & regime-tag discipline (algo/arch contrasts & graveyard verdicts)
- Before running an algorithm, architecture, or regularizer contrast — or recording a kill/graveyard verdict — run `ml-ladder/scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` (or embed `"data_audit"` in `preflight.json` / `ml-diag-receipt/2`; `$0` local dev smokes skip `preflight.json`, and substrate-repair runs declare `run_purpose: "substrate_fix"` + `fix_target`). Operational screens in `ml-ladder/scripts/data_audit_lib.py` check: teacher/data ceiling ≥ target bar per cell, training-stream stomp share ≤ 0.25, reachable non-trivial feature/action support, EMA/self-distillation control whenever an active prior/KL anchor lags online RL >15pp, and matched numeric non-degenerate samples + learning-curve slope before killing capacity-coupled or high-variance levers.
- Tag every new ledger and graveyard verdict with `regime_validity`: `MECHANISTIC` (holds across regimes) | `REGIME_BOUND` (valid only inside stated pool/data support) | `VOID_CONFOUNDED` (invalidated by data/prior/compute/affordance confound; re-test after substrate fix). (`data-vs-compute-and-prior-confounder`.)

### 5. Screen-entailment
If a venue/task parameter was tuned until a baseline failed, that failure is the tuning criterion restated. State whether any band was calibrated on the data it will be cited from. (`screen-entailed-floor`.)

### 6. Termination / transport semantics — before any code
- For EVERY arm, state when an episode/attempt/trial ENDS and what persists across attempts; unstated semantics yield jointly impossible headline numbers. (`termination-semantics-unstated`.)
- Cross-harness/cross-system comparisons: pin each arm's transport provenance (client, system prompt, session persistence) from the reference run's own config/run.json, not assumption.

### 7. Scorer validation — attack a mechanical verifier FIRST
- Before trusting a code-based verifier, run the mutation suite: no-op, unrelated-field/random padding, hedged disjunction, delete-to-vagueness, evidence-copying, **polarity/negation flip**, plus one KNOWN-VALID case.
- Tier every mutation: **MUST-REJECT** (no-op, delete-to-vagueness, anything that structurally voids the instrument; one acceptance stops the design before any live query) vs **NAMED-RESIDUAL** (caps the role).
- An instrument with accepted residuals is never a reward-signal input (screen/instrumentation/triage only), and its headline reports "N residuals accepted, capped at [role]"; a bare "X/X passed" hiding a residual is a defect.
- A LABELING instrument (output feeds a persistent dataset label) also owes a hand-graded calibration sample before the dataset ships and a DIFFERING-INPUT positive control. (`scorer-mutation-suite`, `polarity-blind-labeling-instrument`.)
- Grader-validity method beyond this: `/eval` (see `references/house-rules.md`).

### 7a. Objective dry-run & ML/RL trap screen
- Apply to **every** score that steers optimization, selection or data generation — eval panels and gyms that pick checkpoints or ideas, top-level reward, search leaf heuristic, distillation teacher, and auxiliary shaping term: hand-build (i) a genuine full-process win, (ii) a silent/stalling/degenerate exploit, (iii) an empty/no-op trajectory; evaluate the ACTUAL formula with the ACTUAL shipped computers; require `(i) > (ii) >= (iii)`. For any short-horizon proxy/search leaf, verify sign calibration against terminal outcomes before distilling (`proxy-leaf-goodharting-and-campaign-gate-bypass`).
- State three one-line falsifiers (never blanket bans): **Goodharting** (what degenerate policy maximizes the proxy?), **Collapse** (which per-slice / support / invariant gate catches silent minority-class or action-support death before chaining runs?), and **Overfit regime** (is any train-vs-heldout gap Regime A narrow/spurious-distribution overfit that worsens with FLOPs, or Regime B rich-distribution transient overfit that scale/grokking can revert — and what cheap probe separates them?).
- If any quantified-over input is not yet working code, the dry-run is not dischargeable: paper re-check may proceed, but no checklist may call the formula "closed" or "reward-safe".
- Extend the dry-run to every summary statistic and encoding at its actual operating point (e.g. MAD collapses to 0 when >50% of mass is modal; sentinel values can collide with legitimate domain values).

### 8. Bands and power
- SIGNAL / NULL / DEGENERATE thresholds against a REAL measured floor (step 4).
- "No effect" needs a pre-registered equivalence test (TOST), not a non-significant difference. (`classical-doe.md` §TOST.)
- Compute power/CI for the stated n; state fixed-n vs sequential and why (`loop/seq_stop.py`: SPRT, O'Brien-Fleming, successive halving).
- **Agent-run arms**: size n from measured run-to-run spread, piloted where the arms actually score (spread peaks near half of attainable score).
- Loop-policy arms (fork, restart, tree search, long session) need equal-compute controls: one long run AND the same budget as independent best-of-N runs.
- Best-of-N/fork arms select winners by the deployment rule (validation score or the agent's own pick), never the hidden test.
- Claims about an *idea* need ≥2 fresh-session implementations per idea arm.

### 8a. Runtime semantics
- Paid APIs/GPUs & consequential studies: freeze a hard external spend circuit breaker and hash the approved contract bytes pre-launch (`approved_sha`), checking at finish that the executed configuration matched it. Local `$0` work: derive the wall from `calibration × workload ratio × safety factor` (or a startup throughput probe) and use a progress-aware stall watchdog, not a round number.
- A watchdog kill is runtime invalidity, never capability zero; resume from the last immutable checkpoint, never silently shrink the budget.
- If fixed wall is part of the construct, label it a treatment variable and match it across arms; otherwise keep it out of capability bands. (`fixed-wall-as-cost-ceiling`.)

### 8b. Model-tagged forecast preregistration (calibration & anti-perplexity)
- Before launch (strictly before any run output or receipt exists on disk), append one immutable forecast row (in the prereg doc or append-only `prereg_predictions.jsonl`) tagged with:
  - `sealed_utc`, exact `model_id` (model + effort, e.g. `gemini-4-neon-xhigh`), and `bucket` (`prior_guided | foil_control | anti_perplexity_wildcard`),
  - an **unambiguous, mutually exclusive partition** of outcome probabilities `probs` summing strictly to `1.0` (`abs(sum - 1.0) <= 1e-6`, unique immutable `(prereg_id, model_id)` keys, explicit tie/endpoint rules), plus point estimate `e_delta` and `ci80`.
- After results land, verify `outcome_utc > sealed_utc` and score strictly proper **Brier score** and **exact `-log2 p(realized)` bits** (`inf` at `p = 0`; never clip `p = 0` or `p = 1` inside scoring!) grouped by `model_id` and `bucket` (never edit sealed probabilities post hoc, and always report unresolved coverage alongside resolved rows). Empirical baseline (`evals/experiment_forecast`, `360` trials across Fable 5.2, Opus 5.5, Astra 6.2, Gemini 4 Neon × `med/xhigh`, `540×` reasoning-token span): zero-tool LLM forecasts tie LOO climatology on Brier (`0.619–0.643` vs `0.618`) and severely under-cover `ci80` (`34.6%–48.1%` vs `80%`) regardless of thinking effort, while ranking real winners strongly (`Top15 59–76%`) — so **use LLM forecasts to rank cheap probes and expose blind spots, never to skip empirical runs**. High-surprise misses expose pretraining-perplexity blind spots (especially LLM over-betting on added machinery vs simpler baselines): once targeted sub-field search flattens (~8–10 scans), strip jargon down to the abstract mathematical primitive and reserve ~15–20% of cheap probe campaigns for mechanically RNG-sampled / cross-field `anti_perplexity_wildcard` arms (held to the same preflight, SHAM, and audit bar).

### 9. Effect-target transport
If the target effect size comes from a different venue/instrument, justify why it transfers to THIS venue's units, or treat the transform as unknown and scope the result to this venue. (`untransported-effect-target`, the most consequential entry.)

### 10. Escape-a-kill
- If the premise is "escapes a previously killed approach", name the observable that would fire if the escape were illusory, and check it. (`escape-by-assertion-not-observable`.)
- After drafting any MUST-NOT/exclusion principle, re-apply it mechanically to every other mechanism in the same packet, your preferred one included.

### 11. Heretic-before-results
- After 1-10, get the design attacked BEFORE results: the project's dispatch-protocol file if it has one (arc-agi: `.claude/rules/verified-fable-dispatch.md`), else the six-step mechanism in `references/house-rules.md`; grade findings with the project's verdict grammar (arc-agi: `eval-conventions-exhibits.md` §C). The design is a draft until it survives one adversarial pass.
- Decision tables freeze as EXECUTABLE CODE: one module with an exhaustive property test over its enumerable state space, prose stamped "documentation — module wins on divergence", module sha pinned in the launch descriptor. Default for every prereg with a decision table.
- Probe tier (n=1/cell, $0): **0 pre-launch attack rounds (skip)** for local screening probes run against an already-tested referee where mistakes fail loudly in seconds to minutes; cap at ≤2 rounds only when introducing a brand-new decision table or unverified scorer, and reserve convergence-to-clean cycles for decision-gating or spend-bearing designs.

## Scope the protocol to the spend

Full weight at $18+ component designs (every step fired). At $0 screening probes and reused-instrument calibrations:
- Steps 2 and 5 → one-line confirmation when there is no paired-arm contest or tuned venue.
- Steps 3 and 6 → disabled-feature sham only for single-mechanism runs; N/A only for pure read-only calibrations (no episode boundary, no wrapper/mechanism).
- Step 8 → one hand-graded sample with a Wilson CI; full TOST/`seq_stop.py` is for $50+ decisions.
- Steps 9 and 10 → usually N/A, UNLESS the probe sits next to a standing KILL: then step 10 is the most important step (state how the probe's object differs, name the observable that would show it becoming the killed thing).
- Step 11 → **skip** for $0 local screening probes against an existing referee; keep a single cheap-lane sanity pass only when introducing a new scorer or grading against unverified bands.

Steps 1, 4/4a, 7/7a and 8b are load-bearing at EVERY tier: never skip them (add 4c for every algo/arch/regularizer contrast or graveyard verdict).

## Where the depth lives

- `references/failure-catalogue.md` — read when a step cites a tag: the full dated, quoted entries.
- `references/protocol-full.md` — read when a step fires and its one-liner is ambiguous: full step wording, evidence, worked incidents, tier-scoping rationale.
- `references/house-rules.md` — read at steps 7 and 11 and when citing a verdict: pointers into the project's verdict grammar, exhibits, `loop/seq_stop.py`, kill ledger, plus the project-agnostic six-step heretic mechanism.
- `references/classical-doe.md` — read when you need formal backing (factorial vs OFAT, blocking, TOST, sequential/optimal design) mapped to catalogue classes.
- `examples/worked-constructed-h.md` — read before your first design in a session: the protocol applied end-to-end and diffed against a real attacked packet.
- `references/family-fit.md` — why `/doe` is a sibling of `/eval`, not a mode.

## What this skill does NOT do

It does not run experiments, dispatch attacks or grade results; it produces the design doc someone executes (possibly via `/eval` Phases 2-5) and gets attacked. It does not replace `dispatch_lint`: the design must still pass that gate before spend.

---
**Hit a defect or friction in THIS skill during a design arc?** Log it so the next run inherits
the fix — append a dated entry to `references/failure-catalogue.md` with the same quote-and-tag
discipline as the existing entries, not a new file.
