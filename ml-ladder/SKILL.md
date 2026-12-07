---
name: ml-ladder
description: "Use before launching or acting on a training, fine-tune, self-play, or benchmark run (zero, flat, or high score; what lever to change next). Preflight checker + lever ladder (harness, task, data, reward, obs, eval, scale). NOT /doe, /eval, or /analyze."
user-invocable: true
argument-hint: "[what you are about to run or the result you are reading]"
---

# ML ladder: make the smallest thing work, then change one lever

Our agents' repeated failure, across 67 dated incidents in five projects: a zero or a win
was credited to the learner when the harness, the panel or a trivial policy explained it, and the
response was more runs: brute force where an intervention or a smaller task would have answered.

Every check here is a run of seconds to minutes. None is a review round, and none blocks a run that
costs less than the check: launch that run and fill the block from it. After two rounds of procedure
without a new measurement, launch. Compile recurring checks (trivial policies, seed splits, scorer
negative fixtures, trace recounts) into one immutable repo referee once — never rewrite bespoke
scorers per run or pay a frontier model to recount raw logs. If ceremony, review, or artifact
repacking exceeds compute by >2× on a local $0 run, fix the loop before launching another run.

## 1. Preflight: scale rigor to the spend

- **Local $0 dev iterations:** Do **not** generate `preflight.json`, `source.zip`, `registration.md`, `serial-witness.json`, or a new recount script. Run the repo's immutable referee and write 3 lines: hypothesis, referee score vs strongest control, keep/kill — plus one watched episode or cheap-agentic fight story (row 9).
- **Paid runs (>$5 single OR cumulative campaign spend, or >=3 chained remote runs), multi-hour runs, or promotion claims:** Do not split a campaign into ten $1 runs to bypass preflight. Fill the full block below, run the repo's automated checkpoint/boundary gate on the parent checkpoint before chaining (wire a launcher gate if missing), and run `scripts/preflight_check.py preflight.json --arm-score <k/n>`. Live paid Modal training (`--max-dollars > 0.50`, no `--dry-run`/`--smoke`) is gated by `pretool-circuit-breaker.py` on a fresh (`<48h`) SHA-256-verified `ml-diag-receipt/2` receipt (`diag-receipt-<sha>-<cfg>.json`; any embedded `"data_audit"` is strictly enforced, and `> $2.00` or uncapped runs advise or hard-gate on complete `"data_audit"` when the repo manifest sets `require_data_audit_above_dollars`; see `~/.claude/rules/ml-spend-and-playtest.md`).
- **Lever order, post-run loop & literature hygiene:** Exhaust `$0` / `<$2` **low-level** (obs, action-repr, decoding, proprioception, PO) and **generalist** (anti-forgetting, multi-task, game-theory) levers before scaling spend. Before each campaign, pull from daily `frontier refresh`: `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and 1 cross-domain `frontier hot --days 7` / adjacent-lens pick. After any paid run finishes (bg wakeup or `schedule`/`Monitor`), run `$0` mech-interp + trace autopsy + dev eval and refresh `diag-receipt-<sha>-<cfg>.json` before launching the next paid run — never chain paid runs blindly.
- **Effectiveness > efficiency:** Never spend >20 minutes on <20% speed tweaks, bitwise trajectory parity across trainer refactors, or artifact repacking while the headline referee score is flat. Fix a 5–10× throughput wall or change the learning mechanism.

0. **Data-vs-Compute Confounder Gate (before ANY algo/arch/regularizer contrast or graveyard verdict; `$0` local dev smokes skip `preflight.json`).** Run `scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` (or embed `"data_audit"` in `preflight.json` / `ml-diag-receipt/2`). Declare `tier`: **`SCREEN`** (dev probes: warns + auto-cap `<= 10%` wakes on saturated cells, outputs `promote-artifact`/`deprioritize` only, **never** writes Graveyard) vs **`CONFIRM`** (symmetric binding kills AND adoptions: requires `>= 3` seeds or structural proof, unbundled isolation, and fired manipulation checks `fired_count > 0` / `reach_rate > 0`). Set `run_purpose: "substrate_fix"` + `fix_target` when running a substrate repair (emits advisory, never deadlocks fixes). Operational screens in `scripts/data_audit_lib.py` (never loosenable by audited JSON):
   - *Teacher/data ceiling < target bar:* Measure ceiling per declared target cell (`warrior-teacher-v2` `3/17` MRI, `mage_champion` `0/32`).
   - *Training-stream zero-variance stomps > 25%:* Cap `>=95%/<=5%` cells to `<=10%` wakes and compare critic EV against a cell-mean null baseline before comparing algos.
   - *Feature/action support & manipulation firing:* Require reachable affordances, `offered_wakes >= 1`, `executed > 0` (e.g., `8,091` offered ground wakes with `0` executions fails loud), non-trivial feature density, and `manipulation_check` firing (`reach_rate == 0` -> `UNSCORABLE`, never killed or adopted).
   - *Prior-anchor confounder:* Any active KL/prior anchor lagging online RL by `> 15pp` on any cell needs an EMA/self-distillation control.
   - *Truncated-compute kills:* Never mark a `capacity_coupled` or `high_variance` lever `KILL`/`RETIRED`/`SHELVED` from a single truncated cutoff without matched numeric sample counts (`>= 0.80` ratio) and a non-rising learning-curve slope. (`VOID`/`UNSCORABLE` is never blocked for truncation.)
   - *Regime-validity tags:* Every ledger or graveyard verdict MUST carry `regime_validity`: `MECHANISTIC` | `REGIME_BOUND` | `VOID_CONFOUNDED`.
1. **The thing ran.** A case known to be solvable scores above zero through this exact harness. Every
   action or tool the learner is offered changes state once. Each arm's effective config is printed,
   and arms meant to differ do. The loader's distinct label or reward values are printed. A planted
   defect makes the eval fail. A zero before this reads the harness, not the learner.
2. **Trivial policies on the exact panel.** Score a constant policy (stand still and fire, always
   class A, always-on output), an empty or blind one (the input's or opponent's information removed),
   a random one and the scripted opponent's own rule, on the same opponents, seeds and split, through
   the same scorer, in the pipeline the model will run in (streamed state, full episode length, the
   deployed inputs). If one reaches the pass bar, the panel or metric cannot show skill: change it
   before training.
3. **The objective is a choice — ML/RL Trap Screen (Goodhart / Collapse / Overfit).** An eval score that picks checkpoints, ideas or designs is an objective too: it gets optimized by selection. Score the real outcome (paired, same starts) or show the score predicts it before selecting by it; an authored behaviour score (kite distance, a named drill) encodes our strategy prior, and a proxy caught being gamed is replaced by the outcome, not patched. Write the objective in one sentence and two alternatives (the terminal result, a denser measure, a forked-state comparison), and check all three traps across the **top-level reward AND every search leaf, distillation teacher, and auxiliary shaping term** before spend:
   - *Goodharting & algebraic objective audit (executable, NEVER prose-only):* Run `scripts/preflight_check.py --check-objective <cfg.json>` (or embed `"rl_objective"` in `preflight.json` and use both lists from `audit_rl_objective_split()` in paid launchers) BEFORE launch. Verify algebraically that `(V_win_fast) > (V_lose_fast) >= max(V_lose_late, V_timeout)` — negative terminal loss (`-1.0`) combined with `gamma < 1.0` (`0.999^1500 * -0.65 = -0.145 > 0.999^350 * -1.0 = -0.705`) mathematically pays losing policies to hide/stall instead of fighting! Algebraic payoff inversions fail preflight. Collapse, BC-tether and proxy-calibration thresholds emit diagnostics by default (`--strict` promotes them to failures) because they can overfit one regime and apparent collapse can reverse at scale.
   - *Collapse:* Aggregate reward or Train WR can rise while minority classes, legal actions (`DEAD_TOKEN`), or invariants silently die; check per-slice + support/metamorphic boundary gates before chaining runs.
   - *Overfitting, crossing curves & small→large transfer (do NOT over-restrict):* Small proxy rankings are ~80% filters, not oracles (`DataDecide 2504.11393`); small models are *more* HP-sensitive than large ones, so tune the Tier-1 baseline harder before comparing challengers (`2608.11859`), and use an easier slice of the **real engine** (`Hinted Scaling 2611.02270`, e.g. small-kit native sim) rather than toy stand-ins whose environment shift breaks transfer (`2608.11859` §6). In RL, bounded win rates follow a 3-param sigmoid separating early speed `B` from ceiling `A` (`ScaleRL 2510.13786`), and Elo/logit-WR extrapolates where mean episode return fails (`2610.33420`). Distinguish **Regime A** (narrow/spurious distribution or algebraic cap — scaling cannot cross over) from **Regime B** (rich distribution / capacity-coupled levers like dropout, memory depth, multi-unit edges, `γ=1.0`, or league diversity that look flat or behind at `1×` and flip positive at `3×` or full-kit/2v2). Tag every lever **`content-coupled`** (kills transfer permanently) vs **`capacity-coupled`** (flat/short-horizon kills auto-reopen at regime boundaries — tier-decay revival — and rising-slope arms earn one `2×–3×` doubling before killing). Keep one simple anchor (`AdamW + LN + L2`) running to `2×–4×` horizon and log only the **4 verified read-only scalars** post-20% transient: `slope_log_elo`, `critic_health` (`ValEV_heldout`, `d_log_|V|`, `preclip_grad_p95`), `policy_headroom` (`H/H_max`, `clipfrac/KL`), and `1×` BC→RL `local_redundancy_grad2` (`2607.13432`). **Never** gate on dead indicators (`sRank`, live `FAU`, `||θ||_2`, standalone `ValEV` which spikes to `1.0` after actor collapse) or automated GP/Successive-Halving early-kill extrapolators (`2609.32819`, `2607.13432`, `2609.36802`, `2508.14818`). Say which objective the first run uses and what result switches it.
4. **The pass is reachable, and so is the key event.** Name a measured policy that earns each verdict
   you could report. Compute the chance that the untrained policy completes the needed sequence once
   (ten still ticks at 10% each is 1e-10). If nothing can pass, or the event cannot happen by chance,
   no reward or architecture change will help.
5. **The smallest version.** List the sub-skills the task needs (hold still for one cast, walk to a
   point, break sight) as training probes, never as success measures (row 3). Show the smallest one learned in minutes, or a probe with a known answer
   solved. If the small one fails, stay there. A full-length run follows a timed smoke of a few
   hundred steps.
6. **Same seed twice, same code twice (and clean multi-seed / PPO invariants).** One seed replayed gives the same trajectory. Two runs of
   unchanged code at the current score level give the noise, as a ratio; a difference inside it is
   a draw. In batched multi-seed harnesses, forbid cross-seed reductions (`min`/`mean` quotas or early-break RNG shifts across seeds — invisible to gradient-bleed checks); in on-policy PPO, never resample dropout masks between rollout and update (verify `ep0 |ratio - 1| == 0`, and beware `Dropout → LayerNorm` `sqrt(1-p)` scale jumps between `eval()` and `train()`); report both stochastic and greedy evals using an unclipped categorical sampler (`torch.multinomial`, never clipped-uniform Gumbel); randomize order for latency microbenchmarks.
7. **Held out means held out.** Split by source (instrument, game, opponent, singer) and assert zero
   shared groups. Check the pretrained model's training data for your test set. Keep a reserve that
   is scored once, and a list of what each held-out item has already been used for.
8. **The learner can see, remember, and act cleanly on what the player sees.**
   - *Single-frame contrast & feature-scale audit:* Two states a player tells apart give different inputs AND non-zero logit deltas; list zero-variance columns; assert zero NaN/Inf and bounded continuous ranges (e.g., `max(|x|) <= 15`, catching unclamped sentinel constants like `-1000` or `50,000/40`); verify binary status flags aren't stuck always-on from metadata/dummy buffs; the learner's own last action is in its input (with dropout during BC to prevent autoregressive copy-shortcuts).
   - *Data-contract & action-space positive control (before BC/PPO):* Round-trip the raw teacher through the exact discrete action space + chunk controller and verify it matches raw WR/DPS; compare raw vs filtered conditional action rates (catches selection-bias bugs like mid-cast filtering flipping `P(cancel|casting)` from `1.7%` to `100%`); verify balanced design matrices (`crosstab(teacher, side)`), calibrated head weights x `active` mask, and a fast live greedy BC sanity gate before launching RL.
   - *Temporal reachability & physical-unit horizon check (sequential / partially observable tasks):* Convert abstract step budgets (`gamma`, `memory_window_steps`, `horizon_steps`) into **real physical domain units** (`seconds`, discounted terminal payoffs, key mechanic cycles) and pass `memory_window_steps`, `median_step_dt_s`, and `domain_key_horizon_s` to `preflight_check.py --check-objective` (flags `RL_MEMORY_HORIZON_GAP` whenever `window × median_dt < domain_key_horizon` without persistent state — e.g. `64 decisions = 6.7s` vs `24–300s` cooldown cycles). Two trajectories with identical current frame $o_t$ that differ only in a key event $k$ steps earlier (within the task's memory horizon) must yield non-zero memory delta $\|h_t(A) - h_t(B)\| > 0$ and non-zero $\partial \text{logits}_t / \partial o_{t-k}$ at random init. (Catches blind recurrent bottlenecks like a `MinGRU` fed only coarse vitals while spells/events/cover bypass memory.)
   - *Supervised representation ceiling (before paid RL):* On ~1,000 rollout states, a 10-second linear/shallow probe over the architecture's outputs must decode the task's key tactical predicates (e.g., LoS reachability, lockout/CD state, root/CC state) cleanly above chance before burning RL compute.
   - *Output-token utilization & causal-readout audit (every eval, before another RL sweep):* Track `(chosen / legal)` for every offered output token (spells, cancels/interrupts, movement families), cross-head conditional coupling (`TV(P(M|s, a_1), P(M|s, a_2))` for factored heads), and probe-vs-counterfactual readout (`linear_probe_auroc ≥ 0.85` yet counterfactual policy delta `< 3×` sham). Never launch another RL hyperparam sweep while core legal tokens sit at `0.00%` (`DEAD_TOKEN`), coupled sub-actions are factored independently (`TV = 0`), or decoded concepts have zero causal policy readout (`UNREAD_CONCEPT`) — fix output expressiveness (autoregressive heads, wake clock) or state-gated exploration first.
9. **One episode watched (or read by a cheap trace reader).** Open one trace or replay before any
   table, and write what happened in the task's own words (casts started, casts finished, why they
   broke). For repeated runs, export a compact ~50-line play-by-play story per fight so a cheap
   agentic model can cluster recurring tactical failures across 8–12 losses with exact tick/event
   citations (propose hypotheses only; the immutable referee decides). In an interactive
   environment, step through 1–2 live episodes — or run a fast geometry/physics reachability check —
   before theorizing from logs.

## 2. When it fails or stalls, pick the lever; a third run of the same thing is not one

| You see | Change | Leave alone |
|---|---|---|
| Zero or near zero everywhere | The harness: rerun row 1 | Representation, reward |
| A trivial policy matches the arm | The task, panel or opponent | More training |
| Policy breaks multi-step actions or cannot hold commitment across ticks | Action / temporal abstraction (macro-skills, action chunking, duration head) | Reward tweaks, LR sweeps |
| Probe decodes a tactical feature, yet the action never executes or gets zero gradient | Controls, action mask, or exploration/credit gate (verify execution and active mask) | Backbone capacity, loss weights |
| Nothing ever wins; random play never shows the behaviour | Establish one working positive control on the real task first (macro-actions, compact public features, imitation, or synthesized code), then ablate downward; or shrink the action space (rows 4, 5) | Reward variants, micro-slicing dead sub-tasks |
| Wins plateau against a fixed scripted opponent | The opponent or data: give the script the learned rule, add opponents that beat the trivial policy | Scale |
| A denser objective improves its own score and play stays the same | Whatever the watched episode shows is missing (the action never completes, the panel is trivial) | Another objective |
| High score, wrong behaviour in the watched episode | The reward or loss: does the objective score the better behaviour higher? If yes, the search; if no, the objective | The optimizer settings |
| The proxy rises (loss, agreement, frame F1) and the goal does not | The eval: score what the user sees or plays, paired on the same starts | The proxy |
| Validation good, deployed bad | The eval's regime: bench an early snapshot in the pipeline it will run in | More epochs |
| Train good, held-out bad | The data or labels; the split if it leaked (row 7) | Model size |
| Errors cluster at one label boundary | The labels | The model |
| Two variants inside one frame tied within noise | The frame: representation, task, or the cheaper route (a written program, a copied recipe, shipping what exists) | A third variant |
| Curve still rising at the step limit, preflight complete | Keep training or add compute | Everything else |

The last row is the only one that buys scale. A figure of 1e8 steps or more names the small result
that justifies it.

**Freeze dead branches.** After two consecutive valid children of one mechanism fail to beat the
strongest trivial policy on the real goal, freeze that branch and pivot the mechanism
(representation, action/temporal abstraction, imitation/program synthesis, or algorithm). Do not
keep micro-slicing a 0/N substrate into narrower sub-tasks that still lose the real game.

**Intervene before explaining.** A cause read from code or a trace is a guess until one of these,
each minutes long, has run: switch the suspected rule off; force the missing behaviour and count what
it recovers; remove one input from the frozen model; fork the saved state so one decision differs;
give the opponent the learned rule; shuffle the labels the method claims to use. Before training on a
proposed serial bundle, reproduce the intervention on the exact intended parent and verify each
necessary action executed (a flat run with failed execution or zero exposure is inconclusive). Before
implementing a paper's method, read its full body, appendices, and official code when linked — never
code from an abstract or recalled equation.

**Bound before searching.** Compute a ceiling first: perfect hindsight over the action set, or a
large offline model on the same items and scorer. If the ceiling is near the current score, the
losses are elsewhere.

**One comparison before a campaign.** Write the single-comparison version of the question and run
it, with an explicit branch for a null/zero result (what gets killed or pivoted if it scores 0/N).
If the answer exists (a published recipe, a script that wins), copy it before measuring the gap.
Probe any plan written right after a model reversal under pushback with a 5-minute test before
building harness or fixture code around it.
For a line of work older than three days, count the goal per route: minutes of the operator's play,
the shipped product's metric.

## 3. Reporting

- Put the strongest control next to the headline number, same panel and seeds, in the first sentence.
- State the regime: model, mode, checkpoint, panel, seeds, and `regime_validity` (`MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`). A win or a kill does not carry to another regime; mark it unverified there.
- One block of seeds is one draw. Run a second fresh block before telling anyone.
- A fork reproduces its source's score before any change is measured on it. A training branch either
  restores full trainer state (actor, critic, EMA, optimizers, schedules, league counters) or is a
  fresh warm-start whose control is a matched fresh warm-start — never label a weight-only restart
  "continuation".
- Print per-suite rows beside any pooled number, on the items every arm shares.
- **Before asking the operator to playtest a bot:** Require on that **exact artifact SHA**: (1) virgin canonical grader receipt (`>=1M` roots), (2) `$0` mech-interp + failure-trace autopsy under deployment decoding, and (3) exhausted `$0`/`<$2` low-level & generalist levers from a fresh `frontier` scan.
- After any clean, controlled lever result (win or null) on an immutable referee, append one row to
  `references/effect-ledger.md` (check staleness before new campaigns; last updated 2026-12-01 as of 2026-12-06) so future RL projects inherit what worked and at what scale.

## Where the rest lives

- `references/effect-ledger.md`: cross-project table of RL levers, measured referee deltas, compute
  scale, verdicts (wins and nulls) and transferable lessons. Check it before designing a new RL run.
- `references/examples.md`: our own incidents by lever, each with what the agent did, what to do and
  the check. Read the section for the lever you are about to pull.
- `references/procedures.md`: the field's ladders (Karpathy, Jones's probe environments, Schulman, Ng,
  the Tuning Playbook, 2026 papers on agents as researchers), with quotes.
- Arms, shams and stopping rule: `/doe`. A grader or judge: `/eval`. Why a result happened:
  `/analyze`. A cheap probe before a paid run: `/verify-before`.
