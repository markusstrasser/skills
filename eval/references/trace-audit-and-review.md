# Eval — Trace Audit Gate (Phase 4.5) and Review Mode

> Moved faithfully from `eval/SKILL.md` for progressive disclosure. Read this before writing any verdict, reviewing an existing eval directory, or rating an external/vendor benchmark.

## Phase 4.5 — Trace audit BEFORE the verdict (mandatory gate)

> Recurred 2× operator-forced (phenome KG-verifier 2026-06-13; Cursor Composer 2026-06-14 —
> both times a committed verdict was overturned only after "go look at the traces"). This is
> now a GATE, not advice: **no DECISIONS row, no committed verdict, until this audit is written.**
> A verdict from aggregates you didn't trace-check is a draft, not a result.
>
> **Hook-enforced (evals + phenome + genomics + intel, deployed 2026-06-14):**
> `pretool-eval-preflight.sh` BLOCKS any eval-runner (`run*/judge*/score/dispatch-arm`) that sits in
> an eval-design dir (an `EXPERIMENT.md`/`PREREGISTRATION.md` marker in its dir/parent, OR a path under
> an `evals?/`/`benchmarks?/`/`tests/evals/` segment) until the agent records a `<evaldir>/.preflight-ack`
> confirming the design checklist + these trace-audit pre-commitments. One confirm per eval; fails open.

**Mechanize checks 1–2 — run the item analyzer (don't eyeball the matrix).** Psychometric
item analysis catches the outlier/mis-keyed item that a human scanning a table misses. Emit your
response matrix as long-format JSONL (`{"model","item","score","scale_max"}`, one row per cell) and:

```bash
# evalcore evals: ZERO hand-emit — trials.jsonl IS the matrix (variant=model, item_id=item, scores)
uv run python3 ~/Projects/skills/eval/scripts/item_analysis.py --adapter evalcore <run_id>.trials.jsonl
# non-evalcore: emit long-format yourself  (or --adapter phenome|intel)
uv run python3 ~/Projects/skills/eval/scripts/item_analysis.py matrix.jsonl
```

It computes per-item **difficulty** + **discrimination** (corrected item-total r) + **top-model
dispersion** and prints a ranked **INSPECT** list. **Every flagged item must be trace-audited
before the verdict** — they are leads, not conclusions (at small N it says so). What the flags mean:
- `INSPECT-GOLD` (negative discrimination — the best models score *worst*) → the gold is likely
  mis-keyed/contaminated. This is the `diekstra` signature: composer's 0/33 was *correct*, the gold
  was wrong. The analyzer flags it #1 mechanically (validated 2026-06-14); you no longer have to be
  told "go look at the traces."
- `CEILING`/`FLOOR` (difficulty →1 / →0) → ~zero information; prune or replace (a saturated item
  carries no signal — the "injected-defect benchmark" failure mode).
- `TOP-DISPERSION` (high-ability models disagree) → ambiguous gold or a real capability split.

Normalize per `scale_max` (a 0–3 faithfulness scale is NOT a 0–1 recall scale — the analyzer's own
first bug). The analyzer is the front-end; the five checks below are the judgment it can't make:

**Adversarial cross-model complement (the spirit-audit).** `item_analysis` is mechanical on the
*matrix*; for the *traces*, run the integrity lens via a different-lineage model — it independently
catches contaminated gold, broken-arm-scored-as-result, confounds, and saturation (validated
2026-06-14: Composer, fed the traces blind, caught diekstra + corroborated the saturation finding).
`~/Projects/skills/analyze/scripts/spirit_audit.sh <PREREGISTRATION.md|EXPERIMENT.md> <trace_files>…`
fans GPT-6.2 Astra (low effort; Composer's successor since its 2026-10-07 retirement) over the
artifacts; or `/critique` with a cross-lab axis (`glm`, `grok`). Lens: `analyze/lenses/spirit-audit.md`.

Run these five checks; record the result in `EXPERIMENT.md` §5 (or a `*_RESULTS.md § Spot-check`):

1. **Outliers first.** For each arm, list per-item scores, not just the mean. Any item far from
   the arm's others (e.g. recall 96/82/**0**) → READ THAT TRACE before averaging it in. A mean
   over a bimodal/outlier distribution is a lie ("52% mid-pack" was really 96%/82% + a correct `[]`).
   Tiny/near-empty outputs (a 1KB output among 30KB ones) are red flags, not data points.
   *(The item analyzer above ranks these for you; this check is reading the traces it points at.)*
2. **Is the GOLD/grader valid on contested items?** A model scoring 0 may be doing the RIGHT
   thing against a gold that violates its own contract. Verify: does the gold honor the task's
   own drop/keep rules? (Composer scored 0/33 by correctly dropping methodology claims the contract
   excludes — the gold + every other model extracted them = contract violation. The 0 was correct.)
   If the gold is wrong for a case, the metric is INVALID there — say so; don't rank on it. Pair with
   the judge's `GOLD_INVALID` escape ([anti-pattern-evidence.md](anti-pattern-evidence.md)).
3. **Inter-judge / inter-rater agreement.** Before reporting any judged number as ground truth,
   check whether judges agree on it. If they split materially (opus said 24 unsupported, gpt said
   45), report the RANGE and flag the arm as hard-to-judge — don't launder one judge's count into a
   verdict.
4. **Every arm appears in the OUTPUT.** Hardcoded model/candidate lists silently drop a newly-added
   arm even when its raw files parse fine. Confirm the new arm is in every summary table/row, not
   just on disk.
5. **Attribution honesty.** If the conditions you're contrasting differ in ≥2 ways (contract ×
   domain × prompt-length), you CANNOT attribute the effect to one of them — name the confounds
   (cross-ref the confound anti-pattern). State the mechanism evidence you DO have, separately from
   the correlation.

Cheap rule of thumb: **read ≥1 trace per arm and every outlier trace.** The cost is minutes; the
cost of a committed wrong verdict is a re-audit + a correction commit + lost trust (measured twice).

## Review mode

Given an existing eval dir: check each phase artifact exists and bites — prereg committed
before results (`git log --follow`), power declaration matches N, probe evidence present,
**misses eyeballed** (what outranks the gold, not just aggregate ranks) + **single-gold
validity** on dense corpora, judge payloads blind (grep for candidate names in judge
prompts/payload builders), per-stratum tables, `DECISIONS.md` row, §6b filled or explicitly
empty. Report gaps as a table; fix all confirmed gaps, not top-N.

## Grading an EXTERNAL / vendor benchmark

The `benchmark-rater` agent inherits these rules (it loads this skill; LifeSciBench teardown 2026-06-18, `evals/research/2026-06-18-lifescibench-rating.md`):

- **Grade DESIGN and RESULT separately — they earn different verdicts.** A provider self-eval's construct +
  rubric can be genuinely borrow-worthy while its RANKING is non-transferable (the launch model tops a
  self-graded board). ADAPT-DESIGN-ONLY is the common right answer; never carry a vendor ranking to a
  `DECISIONS` row until an independent cross-lab grader reproduces it.
- **Distinguish MODEL-vendor from SERVICE-vendor COI — the second is diffuser but still real.** The
  canonical self-eval is "lab fields a model in the pool AND grades it" (OpenAI-grades-OpenAI). A
  service/infra vendor that ships no model but benchmarks the exact capability it SELLS is a different,
  weaker-but-present shape: the benchmark doubles as a sales instrument and (often) a customer training-data
  pipeline. Mitigants that actually move the verdict: independent third-party REPRODUCTION on a private
  held-out set (not just a re-graded public sample), unflattering headline results (frontier failure, churn
  at #1 across labs), open + independently κ-audited grading. Absent all three for a given SLICE (e.g. a
  brand-new extension), that slice's numbers stay uncorroborated regardless of the parent benchmark's
  standing. (Harvey LAB: Diligence — service-vendor shape, base LAB well-reproduced, diligence slice 0 days
  of independent reproduction; `evals/research/2026-07-19-lab-diligence-rating.md` Q6.)
- **Grader-named-or-fail.** If a model-graded benchmark does not NAME the grader model in the paper, treat
  judge family-neutrality as FAILED by default — you cannot rule out a same-family judge. (LifeSciBench's
  grader is GPT-5.5, same family as the winning GPT-Rosalind, and surfaces only in a press quote; the paper
  says merely "model-assisted grading, where used.")
- **Validation-printed-or-unvalidated.** A grader-validation study that is DESCRIBED but whose human-agreement
  numbers (κ / correlation / MAE) are not PRINTED counts as unvalidated — don't credit it. (LifeSciBench §5.3
  promises "we report correlation, MAE, pass/fail agreement"; no value appears in the paper.) "Expert-authored"
  via an anonymous/withheld contributor pool (the DRACO pattern) is likewise face validity you cannot audit.
- **Mined-tasks ⇒ task-validity sample-audit before adoption (spec↔oracle alignment).** Tasks mined
  programmatically from issue/PR/commit history are *presumptively* misaligned: their tests were written to
  validate ONE specific change, not to define an implementation-agnostic "solved" (OpenAI SWE-Bench Pro audit
  2026-07-08: **15→34% of 731 tasks broken, bar-dependent** — agent pipeline 27.4%, 5-engineer panel 34.1%,
  74% overlap; an independent preregistered receipts-only audit of the same tasks measured the
  mechanically-provable spine at ~15% [June Kim, Zenodo, 2026-06-17]. **State WHICH BAR a broken-rate uses**
  — receipts-provable vs issue-threshold — and prefer receipts-provable for headline claims; agent pipelines
  under-flag vs humans). Audit a sample (≥20 items or 10%) with an investigator agent that has repo+test access, against the
  4-category taxonomy: **overly-strict tests** (oracle enforces unstated details → false-FAIL), **low-coverage
  tests** (incomplete fix passes → false-PASS; hardest to catch mechanically — humans found 9.4% vs agents'
  4.1%), **underspecified prompts** (hidden tests enforce non-inferable requirements), **misleading prompts**
  (prompt contradicts oracle). The agent's job is to distinguish *resolvable* ambiguity (answerable from repo
  conventions) from true underspecification — give it the environment, not just the text. Two corollaries:
  (a) **a PASS on an overly-strict item is contamination evidence, not capability** (the prompt underdetermines
  the passing behavior, so passing implies knowledge of the hidden test); (b) an executable verifier is
  NECESSARY, not sufficient — SWE-bench-style "real test suite, no judge" still fails if the suite enforces
  more or less than the prompt specifies. Full grading: evals `research/2026-06-13-frontier-anti-gaming.md`
  §addendum-2026-07-10.
- **Vendor benchmark endorsements ROT — date them, re-verify at adoption.** OpenAI recommended SWE-Bench Pro
  (Feb 2026) and retracted it (Jul 2026, ~4.5 months). A catalog row citing a lab's endorsement is a §6a local
  verdict with a shelf life, never a durable invariant; before any DECISIONS row leans on one, check the
  endorser's newest statement. (Bonus: lab-eval endorsement flips are a productive post-cutoff flip-gold feed —
  see `flipped_2026_swe_bench_pro`.)
