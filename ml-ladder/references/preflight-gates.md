# ML Ladder — Detailed Preflight Gates, RL Traps & Operational Checks

Full operational detail extracted from `ml-ladder/SKILL.md`. Read before designing a paid campaign, auditing a Data-vs-Compute confounder, debugging RL reward/scaling traps, or inspecting observation/action/PPO boundaries.

## Table of Contents

- [0. Data-vs-Compute Confounder Gate (full rules)](#0-data-vs-compute-confounder-gate-full-rules)
- [1. Paid Run Rigor, Receipts & Literature Hygiene](#1-paid-run-rigor-receipts--literature-hygiene)
- [3. ML/RL Trap Screen: Goodhart, Collapse & Small-to-Large Transfer](#3-mlrl-trap-screen-goodhart-collapse--small-to-large-transfer)
- [6. Multi-Seed & On-Policy PPO Invariants](#6-multi-seed--on-policy-ppo-invariants)
- [7. Loader & Held-Out Contamination Checks](#7-loader--held-out-contamination-checks)
- [8. Observation, Action-Space, Temporal Horizon & Token-Utilization Audits](#8-observation-action-space-temporal-horizon--token-utilization-audits)
- [9. Watched Episodes & Cheap Trace Readers](#9-watched-episodes--cheap-trace-readers)
- [Intervene Before Explaining & Reporting Details](#intervene-before-explaining--reporting-details)

---

## 0. Data-vs-Compute Confounder Gate (full rules)

Run `scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` (or embed `"data_audit"` in `preflight.json` / `ml-diag-receipt/2`) before ANY algorithm/architecture/regularizer contrast or graveyard verdict (`$0` local dev smokes skip `preflight.json`).

- **Declare `tier`:**
  - **`SCREEN`** (dev probes): warns + auto-caps `<= 10%` wakes on saturated cells, outputs `promote-artifact` / `deprioritize` only, **never** writes Graveyard.
  - **`CONFIRM`** (symmetric binding kills AND adoptions): requires `>= 3` seeds or structural proof, unbundled isolation, and fired manipulation checks (`fired_count > 0` / `reach_rate > 0`).
- **Substrate repairs:** Set `run_purpose: "substrate_fix"` + `fix_target` (emits advisory, never deadlocks fixes).
- **Operational screens in `scripts/data_audit_lib.py` (never loosenable by audited JSON):**
  - *Teacher/data ceiling < target bar:* Measure ceiling per declared target cell (`warrior-teacher-v2` `3/17` MRI, `mage_champion` `0/32`).
  - *Training-stream zero-variance stomps > 25%:* Cap `>=95%/<=5%` cells to `<=10%` wakes and compare critic EV against a cell-mean null baseline before comparing algos.
  - *Feature/action support & manipulation firing:* Require reachable affordances, `offered_wakes >= 1`, `executed > 0` (e.g., `8,091` offered ground wakes with `0` executions fails loud), non-trivial feature density, and `manipulation_check` firing (`reach_rate == 0` -> `UNSCORABLE`, never killed or adopted).
  - *Prior-anchor confounder:* Any active KL/prior anchor lagging online RL by `> 15pp` on any cell needs an EMA/self-distillation control.
  - *Truncated-compute kills:* Never mark a `capacity_coupled` or `high_variance` lever `KILL`/`RETIRED`/`SHELVED` from a single truncated cutoff without matched numeric sample counts (`>= 0.80` ratio) and a non-rising learning-curve slope. (`VOID`/`UNSCORABLE` is never blocked for truncation.)
  - *Regime-validity tags:* Every ledger or graveyard verdict MUST carry `regime_validity`: `MECHANISTIC` | `REGIME_BOUND` | `VOID_CONFOUNDED`.

## 1. Paid Run Rigor, Receipts & Literature Hygiene

- **Paid runs (>$5 single OR cumulative campaign spend, or >=3 chained remote runs), multi-hour runs, or promotion claims:** Do not split a campaign into ten $1 runs to bypass preflight. Fill the full preflight block, run the repo's automated checkpoint/boundary gate on the parent checkpoint before chaining (wire a launcher gate if missing), and run `scripts/preflight_check.py preflight.json --arm-score <k/n>`.
- **Pre-spend circuit breaker:** Live paid Modal training (`--max-dollars > 0.50`, no `--dry-run`/`--smoke`) is gated by `pretool-circuit-breaker.py` on a fresh (`<48h`) SHA-256-verified `ml-diag-receipt/2` receipt (`diag-receipt-<sha>-<cfg>.json`; any embedded `"data_audit"` is strictly enforced, and `> $2.00` or uncapped runs advise or hard-gate on complete `"data_audit"` when the repo manifest sets `require_data_audit_above_dollars`; see `~/.claude/rules/ml-spend-and-playtest.md`).
- **Lever order, post-run loop & literature hygiene:** Exhaust `$0` / `<$2` **low-level** (obs, action-repr, decoding, proprioception, PO) and **generalist** (anti-forgetting, multi-task, game-theory) levers before scaling spend. Before each campaign, pull from daily `frontier refresh`: `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and 1 cross-domain `frontier hot --days 7` / adjacent-lens pick. After any paid run finishes (bg wakeup or `schedule`/`Monitor`), run `$0` mech-interp + trace autopsy + dev eval and refresh `diag-receipt-<sha>-<cfg>.json` before launching the next paid run — never chain paid runs blindly.
- **Playtest prerequisites:** Before asking the operator to playtest a bot, require on that **exact artifact SHA**: (1) virgin canonical grader receipt (`>=1M` roots), (2) `$0` mech-interp + failure-trace autopsy under deployment decoding, and (3) exhausted `$0`/`<$2` low-level & generalist levers from a fresh `frontier` scan.

## 3. ML/RL Trap Screen: Goodhart, Collapse & Small-to-Large Transfer

An eval score that picks checkpoints, ideas, or designs is an objective too: it gets optimized by selection. Score the real outcome (paired, same starts) or show the score predicts it before selecting by it; an authored behaviour score (kite distance, a named drill) encodes our strategy prior, and a proxy caught being gamed is replaced by the outcome, not patched. Write the objective in one sentence and two alternatives (the terminal result, a denser measure, a forked-state comparison), and check all three traps across the **top-level reward AND every search leaf, distillation teacher, and auxiliary shaping term** before spend:

- **Goodharting & algebraic objective audit (executable, NEVER prose-only):** Run `scripts/preflight_check.py --check-objective <cfg.json>` (or embed `"rl_objective"` in `preflight.json` and use both lists from `audit_rl_objective_split()` in paid launchers) BEFORE launch. Verify algebraically that `(V_win_fast) > (V_lose_fast) >= max(V_lose_late, V_timeout)` — negative terminal loss (`-1.0`) combined with `gamma < 1.0` (`0.999^1500 * -0.65 = -0.145 > 0.999^350 * -1.0 = -0.705`) mathematically pays losing policies to hide/stall instead of fighting! Algebraic payoff inversions fail preflight. Collapse, BC-tether, and proxy-calibration thresholds emit diagnostics by default (`--strict` promotes them to failures) because they can overfit one regime and apparent collapse can reverse at scale.
- **Collapse:** Aggregate reward or Train WR can rise while minority classes, legal actions (`DEAD_TOKEN`), or invariants silently die; check per-slice + support/metamorphic boundary gates before chaining runs.
- **Overfitting, crossing curves & small→large transfer (do NOT over-restrict):**
  - Small proxy rankings are ~80% filters, not oracles (`DataDecide 2504.11393`); small models are *more* HP-sensitive than large ones, so tune the Tier-1 baseline harder before comparing challengers (`2608.11859`), and use an easier slice of the **real engine** (`Hinted Scaling 2611.02270`, e.g., small-kit native sim) rather than toy stand-ins whose environment shift breaks transfer (`2608.11859` §6).
  - In RL, bounded win rates follow a 3-param sigmoid separating early speed `B` from ceiling `A` (`ScaleRL 2510.13786`), and Elo/logit-WR extrapolates where mean episode return fails (`2610.33420`).
  - Distinguish **Regime A** (narrow/spurious distribution or algebraic cap — scaling cannot cross over) from **Regime B** (rich distribution / capacity-coupled levers like dropout, memory depth, multi-unit edges, `γ=1.0`, or league diversity that look flat or behind at `1×` and flip positive at `3×` or full-kit/2v2).
  - Tag every lever **`content-coupled`** (kills transfer permanently) vs **`capacity-coupled`** (flat/short-horizon kills auto-reopen at regime boundaries — tier-decay revival — and rising-slope arms earn one `2×–3×` doubling before killing).
  - Keep one simple anchor (`AdamW + LN + L2`) running to `2×–4×` horizon and log only the **4 verified read-only scalars** post-20% transient: `slope_log_elo`, `critic_health` (`ValEV_heldout`, `d_log_|V|`, `preclip_grad_p95`), `policy_headroom` (`H/H_max`, `clipfrac/KL`), and `1×` BC→RL `local_redundancy_grad2` (`2607.13432`).
  - **Never** gate on dead indicators (`sRank`, live `FAU`, `||θ||_2`, standalone `ValEV` which spikes to `1.0` after actor collapse) or automated GP/Successive-Halving early-kill extrapolators (`2609.32819`, `2607.13432`, `2609.36802`, `2508.14818`).
  - Say which objective the first run uses and what result switches it.

## 6. Multi-Seed & On-Policy PPO Invariants

- One seed replayed gives the same trajectory. Two runs of unchanged code at the current score level give the noise ratio; a difference inside it is a draw.
- In batched multi-seed harnesses, forbid cross-seed reductions (`min`/`mean` quotas or early-break RNG shifts across seeds — invisible to gradient-bleed checks).
- In on-policy PPO, never resample dropout masks between rollout and update (verify `ep0 |ratio - 1| == 0`, and beware `Dropout → LayerNorm` `sqrt(1-p)` scale jumps between `eval()` and `train()`).
- Report both stochastic and greedy evals using an unclipped categorical sampler (`torch.multinomial`, never clipped-uniform Gumbel).
- Randomize order for latency microbenchmarks.

## 7. Loader & Held-Out Contamination Checks

- **Loader label/reward sanity (row 1):** Print the loader's distinct label or reward values before training to catch constant/collapsed targets, sign inversions, or broken encoding before spending compute.
- **Pretrained contamination & split hygiene (row 7):** Split by source (instrument, game, opponent, singer) and assert zero shared groups. Check the pretrained model's training data for your test set before attributing held-out scores to generalization. Keep a once-scored reserve and a usage log of every held-out item.

## 8. Observation, Action-Space, Temporal Horizon & Token-Utilization Audits

- **Single-frame contrast & feature-scale audit:** Two states a player tells apart give different inputs AND non-zero logit deltas; list zero-variance columns; assert zero NaN/Inf and bounded continuous ranges (e.g., `max(|x|) <= 15`, catching unclamped sentinel constants like `-1000` or `50,000/40`); verify binary status flags aren't stuck always-on from metadata/dummy buffs; the learner's own last action is in its input (with dropout during BC to prevent autoregressive copy-shortcuts).
- **Data-contract & action-space positive control (before BC/PPO):** Round-trip the raw teacher through the exact discrete action space + chunk controller and verify it matches raw WR/DPS; compare raw vs filtered conditional action rates (catches selection-bias bugs like mid-cast filtering flipping `P(cancel|casting)` from `1.7%` to `100%`); verify balanced design matrices (`crosstab(teacher, side)`), calibrated head weights × `active` mask, and a fast live greedy BC sanity gate before launching RL.
- **Temporal reachability & physical-unit horizon check (sequential / partially observable tasks):** Convert abstract step budgets (`gamma`, `memory_window_steps`, `horizon_steps`) into **real physical domain units** (`seconds`, discounted terminal payoffs, key mechanic cycles) and pass `memory_window_steps`, `median_step_dt_s`, and `domain_key_horizon_s` to `preflight_check.py --check-objective` (flags `RL_MEMORY_HORIZON_GAP` whenever `window × median_dt < domain_key_horizon` without persistent state — e.g., `64 decisions = 6.7s` vs `24–300s` cooldown cycles). Two trajectories with identical current frame $o_t$ that differ only in a key event $k$ steps earlier (within the task's memory horizon) must yield non-zero memory delta $\|h_t(A) - h_t(B)\| > 0$ and non-zero $\partial \text{logits}_t / \partial o_{t-k}$ at random init. (Catches blind recurrent bottlenecks like a `MinGRU` fed only coarse vitals while spells/events/cover bypass memory.)
- **Supervised representation ceiling (before paid RL):** On ~1,000 rollout states, a 10-second linear/shallow probe over the architecture's outputs must decode the task's key tactical predicates (e.g., LoS reachability, lockout/CD state, root/CC state) cleanly above chance before burning RL compute.
- **Output-token utilization & causal-readout audit (every eval, before another RL sweep):** Track `(chosen / legal)` for every offered output token (spells, cancels/interrupts, movement families), cross-head conditional coupling (`TV(P(M|s, a_1), P(M|s, a_2))` for factored heads), and probe-vs-counterfactual readout (`linear_probe_auroc >= 0.85` yet counterfactual policy delta `< 3×` sham). Never launch another RL hyperparam sweep while core legal tokens sit at `0.00%` (`DEAD_TOKEN`), coupled sub-actions are factored independently (`TV = 0`), or decoded concepts have zero causal policy readout (`UNREAD_CONCEPT`) — fix output expressiveness (autoregressive heads, wake clock) or state-gated exploration first.

## 9. Watched Episodes & Cheap Trace Readers

Open one trace or replay before any table, and write what happened in the task's own words (casts started, casts finished, why they broke). For repeated runs, export a compact ~50-line play-by-play story per fight so a cheap agentic model can cluster recurring tactical failures across 8–12 losses with exact tick/event citations (propose hypotheses only; the immutable referee decides). In an interactive environment, step through 1–2 live episodes — or run a fast geometry/physics reachability check — before theorizing from logs.

## Intervene Before Explaining & Reporting Details

- **Intervene before explaining:** A cause read from code or a trace is a guess until one of these, each minutes long, has run: switch the suspected rule off; force the missing behaviour and count what it recovers; remove one input from the frozen model; fork the saved state so one decision differs; give the opponent the learned rule; shuffle the labels the method claims to use. Before training on a proposed serial bundle, reproduce the intervention on the exact intended parent and verify each necessary action executed (a flat run with failed execution or zero exposure is inconclusive). Before implementing a paper's method, read its full body, appendices, and official code when linked — never code from an abstract or recalled equation.
- **One comparison before a campaign:** Write the single-comparison version of the question and run it, with an explicit branch for a null/zero result (what gets killed or pivoted if it scores 0/N). If the answer exists (a published recipe, a script that wins), copy it before measuring the gap. Probe any plan written right after a model reversal under pushback with a 5-minute test before building harness or fixture code around it. For a line of work older than three days, count the goal per route: minutes of the operator's play, the shipped product's metric.
- **Full trainer state vs warm-start:** A fork reproduces its source's score before any change is measured on it. A training branch either restores full trainer state (actor, critic, EMA, optimizers, schedules, league counters) or is a fresh warm-start whose control is a matched fresh warm-start — never label a weight-only restart "continuation".
