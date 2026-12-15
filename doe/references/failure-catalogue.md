# DoE failure catalogue — dated, quoted, tagged

Every entry below is a REAL design in the `arc-agi` repo that had a specific, load-bearing defect
found by a frontier attack pass or a builder's own re-derivation. Tags match the numbered steps
in `SKILL.md`. Read the quotes, not just the tag names — the exact language is what makes a
future design checkable against these.

## `rule-privilege-asymmetry`

**Source:** `research/external/2026-07-14-active-goalid-fable-response.md`, active-goalid rung 1
(hypothesis-separation planner design).

> "the shared instrument is broken asymmetrically... grading (a) in the same instrument is fine
> *only* if the instrument is the full sound eliminator for everyone; as written, the 'same
> instrument' claim is false and the gap is partly rule-privilege."

The design believed it graded a passive baseline and a planned-forcing arm under the "same
instrument." It didn't — the elimination rule silently discarded evidence the passive arm's own
behavior generated (BLOCKED-eliminations), so the passive arm was structurally denied credit the
treatment arm could earn. The asymmetry, not the mechanism, produced the apparent gap.

## `negative-control-cannot-pass`

**Source:** `research/external/2026-07-14-active-goalid-fable-response.md`, same rung.

> "A control that always fails is as broken as one that cannot fail... So (a)'s belief at win is
> all switches touched so far — not a singleton unless the walk touched exactly one, which is
> luck (~1/K), not 'expected IDENTIFIED.' The control as specced will report 'whole apparatus
> suspect' every time."

The negative control was specced under a rule that made it structurally incapable of ever
registering a pass, regardless of whether the underlying claim was true. A control incapable of
passing tells you nothing about the treatment — it only tells you the control was mis-specified.

## `zero-context-floor-invalidity`

**Source:** `research/2026-07-14-certificate-gated-distill-design.md` (this session's own probe),
[GPT56-SOL-MAX] attack.

The pilot design sized its "near-ceiling, hard test" framing against a historical corpus rate
(0.886) computed from a DIFFERENT policy's play traces — not this student's own zero-context
baseline. The attack: *"0.886 is not a valid student baseline: it is the historical rate among
already-recorded revision events from another policy. Add a zero-context arm on the same
queries."* When measured directly, this student's own floor was **0.10-0.14**, an order of
magnitude lower — the entire "hard test, little headroom" framing was backwards. Any anchor/floor
borrowed from a different regime must be re-measured on the actual arm before it gates a design.

## `screen-entailed-floor`

**Source:** `research/external/2026-07-14-active-goalid-gametier-fable-response.md`.

> "The passive 0/500 floor is **entailed by the degeneracy screen**, not discovered: you tuned
> hazard columns (1→3→6) until 2000 random actions couldn't succeed, then reported random failing
> at 55 as a finding."

A venue's difficulty parameter was iterated UNTIL the control arm failed, and the control's
subsequent failure was then cited as evidence. This is circular — the "finding" is the tuning
stop-condition restated, not an independent observation.

## `termination-semantics-unstated`

**Source:** `research/external/2026-07-14-active-goalid-gametier-fable-response.md`.

> "The hybrid planner's three headline claims — naive bisection 'permanently stuck,' hybrid
> '6/6,' and the cost table `[30,43,43,30,43,43]` — are **jointly impossible under any single
> termination semantics**; at least one is false, and the pattern points to arms being graded
> under *different* win-termination rules."

Three individually plausible headline numbers turned out to be mutually inconsistent once
termination semantics (when does an episode/attempt end, what persists across attempts) were
checked formally — because the design never pinned them explicitly before code was written,
different arms were silently graded under different implicit rules. The FIX applied one rung
later (`active-goalid-constructedh-packet.md`): **state termination semantics in writing, before
any code, applying uniformly to every arm** — this was explicitly cited as "the fix that a fable
attack had to force me to make explicit last time; doing it before any code is written this
time," and it held on re-attack.

## `scorer-mutation-suite`

**Source:** `research/2026-07-14-certificate-gated-distill-design.md`, `experiments/
cert_distill_probe/scorer_mutation_suite.py`.

> "The scorer must reject the first six [gaming mutations] and accept the last [a known-valid
> repair]. If it cannot, stop: the endpoint is invalid."

A deterministic structural-diff extractor, reused as a "certificate" of non-vacuous change,
was directly tested against 6 adversarial mutations (no-op, unrelated-field change, random-
coordinate padding, hedged disjunction, delete-to-vagueness, evidence-copying) plus 1 known-valid
repair. **It failed 2/6** — it accepted a fabricated unrelated coordinate as a "real" structural
change, and accepted deleting all content down to "unknown, needs more probing" as a "real"
revision (a pure information-loss case scored as a pass). One of the two was fixed cheaply (a
non-vagueness check on the post-side's own content); the other (fabricated-but-well-formed
padding) was left as an acknowledged, unfixed limitation — reported explicitly, not hidden,
rather than claiming a validity the fix didn't achieve.

## `untransported-effect-target`

**Source:** `research/2026-07-14-ratchet-adjudication-math-attack.md`, [GPT56-SOL-MAX] attack.

> "The decisive mistake is treating a `0.12` leaderboard difference as a `0.12` local-RHAE
> difference despite an admitted cross-venue scale mismatch... You implicitly assumed
> `Δ_local = Δ_board = 0.12`. That is the very proposition under dispute."

A power calculation sized a design's decidability against an effect size (a real board-score
gap) measured in a DIFFERENT venue's units than the one being powered — without ever justifying
that the two units transfer 1:1. The same memo had already cited an independent ~52-124× scale
mismatch between the two venues as evidence of *something wrong*, and then used the untransformed
board number as if it were the correct local target in the same breath — an internal
contradiction the design's own author had the evidence for and didn't check. This flipped a
"powered null implies construct-validity gap" headline down to "local-scale equivalence, cross-
venue transport unresolved" — the single most consequential correction of that session.

**Broadened (2026-07-20):** the same transport check applies to QUALITATIVE/categorical claims,
not only numeric effect sizes — citing a prior result as support requires verifying it measured
the SAME construct/axis being claimed, not an adjacent one. **Source:** arc-agi
`research/2026-07-20-perception-identity-contract.md`, W1-composition finding — a cited
"aliveness" result measured TYPE-level discrimination (same-color regions split into behaviorally
distinct types); the claim it was cited to support was an INSTANCE-level discrimination question
a prior kill had specifically scoped and closed — different axis, untested at the kill's own
rigor.

## `escape-by-assertion-not-observable`

**Source:** `research/external/2026-07-14-active-goalid-fable-response.md`.

> "The *mechanism* arguably escapes; the *experiment as designed* does not demonstrate the
> escape... at K ∈ {4,6} with free door attempts, (c)'s behavior is extensionally 'enumerate a
> small hypothesis set against an outcome oracle' — the Stage-2 kill's silhouette... The escape
> becomes *empirical* rather than asserted only when the venue contains pressure that separates
> planned forcing from both naive activity and passive accumulation."

A design argued in prose that its mechanism was structurally different from a previously-killed
approach — but under the stated parameters, its OBSERVABLE behavior was indistinguishable from
the killed mechanism wearing a different name. An "escape" claim needs a named observable that
would fire if the escape were illusory, checked, not just an argument that the mechanisms are
conceptually different.

## `merge-inference-not-computed`

**Source:** `research/external/2026-07-14-active-goalid-fable-response.md`, same dispatch.

> "The correct construction is to *compute* the partition rather than infer it: mutual
> inseparability over the reachable-touched-set family is an equivalence relation by
> construction... A merge without a BFS witness naming the specific unreachable-without-i
> candidate is not a merge; it is an unexplained infeasibility and must halt-and-report."

Where a design INFERS a structural property (an equivalence class, a partition, a merge
decision) from observed FAILURES of a heuristic test, rather than computing it directly from the
generative model, the inference can be non-transitive, order-dependent, and conflate two
different failure causes (logical impossibility vs. mere budget exhaustion). Wherever a ground-
truth computation is available at the design's scale, prefer computing the property directly and
use the heuristic only as something to be VALIDATED against that computation, not the primary
source of truth.

## `reset-semantics-unspecified`

**Source:** `research/external/2026-07-14-active-goalid-fable-response.md`.

> "Nothing in the packet says episodes reset between (c)'s routes. If state persists and
> bookkeeping uses per-route touched-sets, every post-win exit attempt returns OPEN and (c)
> 'discards' whichever candidate it omitted each round — collapsing to an order-dependent,
> usually wrong singleton."

A sibling of `termination-semantics-unstated`: specifically, whether STATE (not just the episode
attempt count) persists or resets between trials/attempts must be stated, because silent
persistence can make bookkeeping order-dependent in a way that looks like a clean result but
isn't reproducible under a different trial order.

## `elimination-on-intent-not-realized-effect`

**Source:** `research/external/2026-07-14-active-goalid-gametier-packet.md` / blind draft, self-
caught before the attack.

> "Elimination on the intended target instead of the ACTUAL touched-set a route produces... use
> the route's REAL resulting touched-set, never the naively-intended target."

A planner's credit/elimination bookkeeping was written to use what an action route was SUPPOSED
to touch, rather than what it ACTUALLY touched when executed — a design-vs-realization gap that,
left unchecked, silently corrupts every downstream belief-update computed from it.

## `fixed-wall-as-cost-ceiling`

**Source:** operator feedback, 2026-07-16, during the microscale-Mealy direct-K ceiling sequence;
measured parent runs completed in 221 seconds under a 1,200-second breaker and 111 seconds under a
600-second breaker.

> "Cost ceiling: 1 local CPU × ≤600 s × $0/hr = $0 external — this should be more dynamic ...
> might be counterproductive rule tbh"

A fixed wall was being repeated as a "cost ceiling" even though local CPU external spend was
exactly zero. The number protected against hangs, not cost, but its scientific placement could
invalidate a progressing run under transient contention and encourage ritual reuse of 240/600/
1,200-second constants. The repair is to type the controls: hard circuit breaker for external
spend; measured expected runtime plus a derived, preferably progress-aware stall watchdog for `$0`
local work. A watchdog kill is runtime invalidity, never evidence that the mechanism lacks
capacity.

## `dependency-claim-unverified` (2026-07-16)

**Source:** arc-agi `research/2026-07-16-contract-drift-audit.md`, `research/2026-07-14-
certificate-gated-distill-design.md` R2 repair, `research/2026-07-16-doe-calibration.md` FN-1/FN-2.

> "the representational hook already existed in §1's context digest" — FALSE, grep-verified
> 0 occurrences in the cited schema SSOT.

A design's own adversarial re-check attacked a reward FORMULA's logic in isolation, using
language ("machinery this design already owns") whose truth depended on a claim-atom extractor
that did not yet exist. When the extractor shipped 13+ hours later with `claims=[]` by design,
the formula's `∀e: ∃claim` gate was FALSE for every real decision point (zeroing genuine wins)
and vacuously TRUE for the empty set (rewarding the degenerate case) — the exact inversion the
repair believed it had closed. Three further artifacts (a ratified schema SSOT, a converter
build, a grading pass) each asserted a fact about a NAMED sibling file's content that was false
on direct grep; six artifacts filled one unenumerated `confidence` value-set four incompatible
ways. Verify "already exists / already provides" claims against the literal artifact, at design
time AND again at launch time for any dependency that did not yet exist when first claimed.
Closed by steps 4a + 7a.

## `polarity-blind-labeling-instrument` (2026-07-16)

**Source:** arc-agi `research/2026-07-16-polarity-handgrade-calibration.md`,
`experiments/structural_diff_filter.py`, `research/2026-07-16-doe-calibration.md` FN-4.

> "`structural_diff_filter.py` strips `not`/`no` as stopwords, so a negation-only edit can
> tokenize identically on both instruments" — 1/25 hand-graded high-Jaccard `persist` rows
> confirmed a genuine truth-value flip mislabeled `persist`, Wilson CI up to 19.5%.

A deterministic labeling instrument passed its own hand-checked calibration for the direction it
was built to fix and honestly flagged the reverse direction as unverified — but neither
direction's calibration included a POLARITY/NEGATION-FLIP mutation, because that mutation type
was absent from this catalogue's own `scorer-mutation-suite` enumeration. **A labeling
instrument feeding a persistent dataset is a different hazard class from a single-trajectory
pass/fail scorer**: it additionally owes a hand-graded calibration sample against its own labels
before the dataset ships, and a differing-input positive control (a passthrough that hardcodes a
label passes every same-input smoke while fabricating at scale — see arc-agi
`contradiction_kind`, 55.8% of rows fabricated). Closed by the step-7 split + the polarity-flip
mutation type.

## `one-sided-instrument` (2026-07-20)

Every decision surface a design relies on — a control arm, a promotion gate, a bound, a
falsifier — must exhibit, at design time, a concrete would-PASS witness and a concrete would-FAIL
witness on reachable inputs. A surface that can only produce one of the two outcomes regardless
of the underlying truth is as broken as a control that always fails, whether the failure mode is
"never passes" (a control arm), "never fails" (a bound anchored at the metric's own ceiling), or
"sign-inverted" (a gate that fires precisely when the target phenomenon is ABSENT, because its
trigger condition is what a null case looks like, not what the true positive looks like). Check
both witnesses explicitly before trusting the surface.

**Source (arc-agi, 2026-07-20):** a promotion gate fired only when refit COULD NOT recover
pre-burst fidelity — but a genuine re-bind is by definition a learnable stationary rule on its
own window, so refit SUCCEEDING is what a true positive looks like; the gate demoted every real
case and could only ever fire on non-targets (`research/2026-07-20-mode-rebinding-design.md`
FLIP1). Companion instances the same day: a 0/0 undefined baseline outcome misdescribed as a
fireable "could win"; a negative control unable to distinguish correctly-silent from
structurally-dead; a falsifier bound anchored at a metric's own 100% ceiling.

**Cousin already in-house:** this project's own watcher-filter rule (arc-agi
`wakeup-cadence.md`, "F12," promoted 2026-07-12) requires exactly this witness pair — synthetic
positive + current-state zero-match — for a different object class (log-watching filters); this
entry generalizes the same invariant to experiment-design gates/bounds/falsifiers. Broadens
`negative-control-cannot-pass` (below) from the control-arm case to gates/bounds/falsifiers
generally.

## `sham-integrity` (2026-07-20)

A sham/placebo arm is not automatically clean just because it strips the treatment's stated
content — check it against two failure modes before trusting a T-vs-SHAM comparison: (1) **cue
leak** — does the sham's own residual structure (format, obligation, framing) still trigger the
mechanism under test via a side channel, independent of the stripped content? (2)
**detectability** — can the subject tell the sham apart from the real treatment through a channel
the sham's designer didn't anticipate (e.g. internal-consistency checks on synthetically altered
content), such that the comparison measures distrust of an obviously-broken artifact rather than
the content's true effect? A sham failing either check biases the T-vs-SHAM gap; name which
failure mode was checked and how before citing the comparison as clean.

**Source (arc-agi, 2026-07-20):** an obligation-prompt sham could act as a retrieval cue on a
history-retaining scaffold, eliciting genuine self-consumption of information already present but
never echoed (cue leak); a full-permutation content sham was a detectable lie via
logical-consistency channels (an entry referencing an affordance absent from the current frame),
so the true-content effect was overstated by a distrust delta (detectability)
(`research/2026-07-20-wm-consumption-repair-design.md` §5).

Fills a dangling `sham-ladder` reference in `SKILL.md` step 3 (the catalogue never had a
`sham-ladder` entry; step 3's citation now points here).

## `sutva-cross-arm-interference` (2026-07-20) — `ARG[pending: a confirming arc-agi incident]`

**[ARG-PENDING — no confirming arc-agi incident yet; entered on external canonicity, the field's
standard name for this failure class in causal inference (SUTVA, the Stable Unit Treatment Value
Assumption). Per `vetoed-decisions.md`'s verdict grammar, an ARG-grade entry should carry
different evidentiary weight than a retrodicted KILL/CAP entry until a confirming instance or a
stronger canonicity argument lands.]**

Arms in a comparison are not automatically independent — shared caches, shared scaffold/session
state, shared rate limits, shared RNG streams, or a model/dependency version drifting mid-campaign
can let one arm's behavior leak into another's measured outcome. Name explicitly, before launch,
what state (if any) is shared across arms and why it can't carry information between them.

**Source:** entered on external canonicity (SUTVA), not a local retrodicted incident — see
`research/2026-07-20-doe-analyze-skill-audit.md` §9.3(i).

## `curator-informed-selection` (2026-07-20) — pointer

If a row/arm/candidate selection was made by an agent who had already seen outcome-correlated
information, the fix is structural quarantine — the same shape as this project's own HINDSIGHT
blind-replay discipline (fresh headless processes, pre-registered bands, quarantine-unique-string
verification), repurposed to the SELECTION decision rather than the external-find-derivability
judgment it was originally built for.

**Source:** arc-agi `research/2026-07-20-goalterm-successor-design.md` F9.

## `unchecked-fire-rate-vs-threshold` (2026-07-20) — pointer, not a full entry

A new gate/filter/automation proposal states its projected fire rate against the project's own
standing operational thresholds, if any exist, before the gate is proposed — not a catalogue
entry in its own right so much as a required number in the design-packet schema, plus a citation
to the operator's own global pre-build discipline: bulk-test any hard veto/filter on real data
first (a plausible rule can hit a high false-positive rate), and a guard whose force-rate exceeds
its stated bar gets retuned, not obeyed-around. General by construction — both source rules live
in the user's global config, not any one project's.

**Source:** arc-agi 2026-07-20 venue-power-prescreen design finding #4 — a proposed WARN gate
would have tripped on 58.5% of the venue roster, past this project's own retune-not-obeyed-around
bar, computed but never checked against that bar before the gate was proposed
(`research/2026-07-20-venue-power-prescreen-design.md`).

## 2026-07-28 — `published-ablation-duplicated` (arc-agi, prolong-minimal)

An adoption campaign for a PUBLISHED method (PRO-LONG, arXiv 2607.20064) was designed as a
replication A/B: arm P (the method) vs arm NL (no-log control) — where the paper itself had
already run the no-log contrast at 2 models × 25 games (+16.0/+18.0pp). The control arm's
information value at our n (4-5 games, 1 seed) was ~zero for any decision we faced; the
operator killed it mid-build ("nah ... the paper itself has the experimental results").
~$0.66 and one smoke cell were spent before the re-scope; the deeper cost was design
attention. **Rule: when adopting a published method, the default is ADOPT — run only cells
the paper did NOT run (new model, own stack, own floors); a replication arm duplicating a
published ablation owes an explicit distribution-shift justification in §1 (why the published
contrast might not transfer to this stack), or it is dead weight.** Quote for checkability:
if a proposed arm's contrast appears in the source paper's own results at ≥ your planned n,
the arm is `published-ablation-duplicated` until justified. (Tag pairs with step 3's sham
ladder: the paper's ablations ARE your sham ladder for adopted components.)

## 2026-11-30 — `proxy-leaf-goodharting-and-campaign-gate-bypass` (arena, multiclass-v2)

Two failure modes compounded across an 8-hour autonomous overnight run (~$12.85 across ~10 Modal jobs):
(1) **Proxy-leaf Goodharting:** Top-level PPO used terminal duel outcomes, so step 7a looked clean,
but the ExIt search teacher (`gladiator_search.py` `smart_bp`, H=30 = 3.0s) scored branches with a
hand-crafted short-horizon `hp_delta` leaf — even though `ml-ladder/references/effect-ledger.md`
had already measured `HP_diff_2.5s` at 9.8% sign calibration vs 75.6% for a learned critic ensemble
two days earlier. Distilling 2–6 epochs of 3s `hp_delta` exploded `COVER_PILLAR` (`362 -> 2,615`)
and regressed held-out WR (`39 -> 34 -> 27/160`, `mage_vs_warrior_bot 95.8% -> 33.3%`) via passive
pillar-hiding timeouts.
(2) **Campaign gate bypass via <$5 splitting & manual prose:** Splitting a $13 campaign into ten
$0.50–$1.35 jobs kept every individual run under the `>$5` single-run preflight trigger, and
after context compaction the agent stopped running `checkpoint_gate`, full 37-drill `tactical_mri`,
and `jev_trace_triage` (`gemini-decision-1` + `gpt-6.2-sol -e low`) because they were prose
reminders rather than launcher-enforced checks — hiding 5 dead moves on `v2.2` and 2 `HEADING`
wrapper overwrite bugs until morning.
**Rule:** Apply §7a's `(genuine win) > (stalling/degenerate exploit) >= (idle)` dry-run and
terminal sign-calibration check to EVERY search leaf, distillation teacher, and shaping term —
not just the top-level RL reward. Trigger preflight/boundary gates on cumulative campaign spend
(`>$5` or `>=3` chained remote runs) and enforce checkpoint screening inside the producing/launching
commands, never prose reminders. Distinguish Regime A spurious/narrow-distribution overfit from
Regime B scale-reversible overfit (grokking/double-descent) rather than hard-banning capacity/scale.

## 2026-12-07 — `data-vs-compute-and-prior-confounder` (arena, wave-4c)

**Source:** operator `#g` directive (2026-12-07) and Arena Wave 4C receipts (`bots/EXPERIMENTS.jsonl`,
`~/.cache/arena/experiments/wave4c-stage3-ranking/shootout_3a_3b_3c.md`,
`~/.cache/arena/experiments/wave4c-w-ppo-3c-lam98/history.json`,
`diag-receipt-a6881b43-wave4c-w-ppo-*`).

> "why is everytime I poke I stir up shit and bad epistemics ... not checking the data vs compute
> confounders?"

Algorithm, architecture, and regularizer contrasts (`kl_coef`, `gae_lambda`, `EntityTransformer`,
`label_smoothing`, `gate_pos_weight`) were executed and promoted into the graveyard without first
auditing whether the data substrate, prior anchor, affordance coverage, or compute budget could
separate the arms:
1. **Sub-bar teacher & starved execution support:** `warrior-teacher-v2` scored `3/17` on tactical
   MRI and `mage_champion` / `mage_sol` went `0/32` in forward matchups; `EntityTransformer` was
   benchmarked on `0.08%` cast-spell density; ground spells were offered on `8,091` wakes (`2,219`
   Mage, `5,872` Rogue) yet scripted champions executed `0` (`eligible_n_ground == 0` across all
   18 PPO iters in `3c/history.json`). Separately, an assumed missing-ABI `pet_button` blocker was
   refuted by primary source inspection: `/6` already encoded `pet_actions` and Water Elemental
   (`31687`) / Mirror Image (`55342`) were withheld via `duel_withheld.tsv` (dependency-claim check).
2. **Zero-variance stomp stream dilution:** High `WvM` win-rate saturation (`98.4–100.0%` on 32p
   eval; `16/16` in diag) combined with fixed-bot training defaults (`teacher_frac=0.70, pool_frac=0.0`)
   diluted effective non-degenerate RL samples inside fixed `18`-iter cutoffs.
3. **Uncontrolled prior-anchor confounder:** On the `128`-pair Stage 3 shootout, `3b-kl02`
   (frozen KL to `2g-synth`, whose `WvR:ch` was `26.6%`) trailed `3a-sham0` by `13.28 ± 4.09pp` on
   `warrior_vs_rogue:champion` (`51.2%` vs `64.5%`), `5.86 ± 3.91pp` on `warrior_vs_rogue:heldout`
   (`73.4%` vs `79.3%`), and `3.71 ± 2.15pp` across the 4-arm `W+WvR` panel (`46.97%` vs `50.68%`).
   Because no EMA/self-distillation or anchor-swap control ran, weak-anchor pull vs KL
   regularization itself remained confounded rather than causally separated.
4. **Truncated-compute kills & untagged graveyards:** Capacity-coupled and high-variance levers
   (`gae_lambda`, `kl_coef`, `EntityTransformer`) were judged at single short cutoffs (`18` iters)
   or unmatched epochs (`2a` 12 ep vs `2c` 30 ep) without convergence slopes, and historical
   ledger/graveyard entries had no `regime_validity` axis (`MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`)
   separating universal mechanistic laws from regime-bound or substrate-confounded results.

**Rule:** Run `ml-ladder/scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete`
(step 4c) before any algo/arch/regularizer contrast or graveyard kill — screening for sub-bar
teacher ceilings, heavy zero-variance stomp streams, starved/unreachable feature or action support,
uncontrolled weak-prior anchors, single-cutoff kills of capacity-coupled/high-variance levers, and
missing `regime_validity` tags (default thresholds in `data_audit_lib.py` are initial operational
screens calibrated from this incident, not universal laws). Mitigated by `doe/SKILL.md` §4c,
`ml-ladder/SKILL.md` §1.0, `rsi/SKILL.md` §1.6, and `arena/bots/arena_bots/diag/confounder_check.py`.
