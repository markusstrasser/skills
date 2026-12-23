---
name: ml-ladder
description: "Use before launching or acting on a training, fine-tune, self-play, or benchmark run (zero, flat, or high score; what lever to change next). Preflight checker + lever ladder (harness, task, data, reward, obs, eval, scale). NOT /doe, /eval, or /analyze."
user-invocable: true
argument-hint: "[what you are about to run or the result you are reading]"
---

# ML ladder: make the smallest thing work, then change one lever

Across 67 incidents in 5 projects, zeros and wins were credited to the learner when the harness, panel, or trivial policy explained them — launching more runs instead of a minutes-long intervention.

Checks take seconds to minutes and never block a cheaper run; after two procedure rounds without a measurement, launch. Compile checks into one immutable referee once — never pay a frontier model to recount logs. If ceremony exceeds compute >2× on `$0` runs, fix the loop first.

## 1. Preflight: scale rigor to the spend

- **Local `$0`, Colab, or sub-`$0.50` probes:** Skip `preflight.json`. Run the immutable referee; log 3 lines (hypothesis, score vs strongest control, keep/kill) + one watched episode (row 9).
- **Paid (`>$5` single/campaign or `>=3` chained runs), multi-hour, or promotion claims:** Run full preflight + `scripts/preflight_check.py preflight.json --arm-score <k/n>`. Paid Modal (`--max-dollars > 0.50`) requires a fresh (`<48h`) SHA-256 `ml-diag-receipt/2` (`~/.claude/rules/ml-spend-and-playtest.md`). Probe high-upside cheap/structural levers (`$0`/`<$2`) and pull `frontier brief --auto . --lenses <lenses>` + `frontier shepard` + `frontier hot --days 7` before scaling spend; run `$0` mech-interp + trace autopsy + dev eval after every paid run.
- **No micro-tuning, yes structural speedups:** Skip >20m chasing <20% speedups while score is flat, **but fix `>3×` loop-throughput bottlenecks immediately** whenever a slow loop starves iteration count or forces short-run myopia. Details: `references/preflight-gates.md`.

0. **Data-vs-Compute Confounder Gate** *(before algo/arch/HP contrasts or graveyard kills)*: Run `scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` (`tier`: `SCREEN` warns only, never writes Graveyard; `CONFIRM` requires `>=3` seeds or structural proof + fired manipulation checks; `run_purpose: "substrate_fix"` for repairs). Checks teacher ceiling, stomp share `<=25%`, feature/action support (`executed > 0`), KL/prior lag `<=15pp`, and matched sample ratio (`>=0.80`) + non-rising slope before capacity-coupled kills. Tag `regime_validity`: `MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`.
1. **The thing ran:** Known-solvable case scores >0 through this harness; every offered action changes state; effective configs printed and distinct; loader's distinct label or reward values printed; planted defect fails eval.
2. **Trivial policies on exact panel:** Score constant, blind, random, and scripted-opponent baselines on the deployed pipeline/seeds. If one hits the pass bar, fix the panel first.
3. **Objective, Estimator & RL Trap Screen:** Score the real paired outcome; run `scripts/preflight_check.py --check-objective <cfg.json>` before launch to fail payoff inversions (`V_win_fast > V_lose_fast >= max(V_lose_late, V_timeout)`). Before coding a new loss, weighting, or shaping term, do a 5-line algebra check on boundary values (`[0,1]` truncation/shrinkage), weighting unbiasedness (`E[wY]/E[w]` vs same-batch coupling), sign preservation, and optimizer steps/iter. Check collapse (`DEAD_TOKEN`), separate `content-coupled` vs `capacity-coupled` levers, and track only the 4 read-only scalars (`slope_log_elo`, `critic_health`, `policy_headroom`, `local_redundancy_grad2`; never gate on `sRank`/`FAU`/`||θ||_2`). Full rules: `references/preflight-gates.md` §3.
4. **Reachability:** Name a measured policy per verdict; compute untrained completion odds. Unreachable events cannot be fixed by reward/arch tweaks.
5. **Multidimensional scaling ladder (smallest version first):** Validate each hypothesis on the cheapest calibrated rung (formal/code check -> frozen probe -> small/short rung) and refine ladder rungs as results arrive before scaling to full runs; full runs follow a timed smoke.
6. **Determinism, multi-seed & PPO invariants:** Same seed replays identically; two unchanged runs set noise floor. No cross-seed reductions; no PPO dropout resampling between rollout and update (`ep0 |ratio - 1| == 0`); unclipped `torch.multinomial` (`references/preflight-gates.md` §6).
7. **Held out means held out (eval forensics):** Split by source with zero group leakage; verify contamination not only by text match but via checkpoint loss-drop/trajectory outliers and matched negative controls (plus temporal drift & tokenizer/framing boundaries); keep a once-scored reserve and usage log.
8. **Obs, physics, action, support & horizon audits:** Verify single-frame contrast, bounded features (`max(|x|) <= 15`, no NaN/sentinels), coordinate-frame & timestamp alignment (never mix delayed enemy pose with live self pose, or fire directional instants before turn frame), copycat shortcuts (e.g. unmasked `prev_action` in `0 ms` BC), effective opponent/task diversity `N` (`N=1` static foe cannot teach OOD), teacher round-trip through exact action/chunk space, physical-unit horizon (`window × median_dt >= domain_key_horizon_s` via `--check-objective`), linear-probe ceiling (split `gru_only` vs `scene_only`), and `(chosen/legal)` utilization (`DEAD_TOKEN`, `TV`, `UNREAD_CONCEPT`) (`references/preflight-gates.md` §8).
9. **One episode watched:** Inspect one raw replay (or ~50-line play-by-play clustered by a cheap trace reader) before theorizing from tables.

## 2. When it fails or stalls, pick the lever; a third run of the same thing is not one

| You see | Change | Leave alone |
|---|---|---|
| Zero or near zero everywhere | Harness: rerun row 1 | Representation, reward |
| Trivial policy matches arm | Task, panel, or opponent | More training |
| Breaks multi-step actions / commitment | Action/temporal abstraction (macros, chunking, duration) | Reward tweaks, LR sweeps |
| Probe decodes feature, action 0 fires / 0 grad | Controls, action mask, or exploration/credit gate | Backbone size, loss weights |
| Nothing ever wins; random never shows behavior | Working positive control on real task first, then ablate; or shrink action space (rows 4–5) | Reward variants, dead sub-tasks |
| Wins plateau vs fixed scripted opponent | Opponent or data: add opponents beating trivial policy | Scale |
| Denser objective rises, play stays same | Whatever the watched episode shows is missing | Another objective |
| High score, wrong behavior in watched episode | Reward/loss (if objective ranks worse higher) or search | Optimizer settings |
| Proxy rises, real goal does not | Eval: score the real paired outcome | The proxy |
| Validation good, deployed bad | Eval regime: bench early snapshot in deployed pipeline | More epochs |
| Train good, held-out bad | Data/labels or leaked split (row 7) | Model size |
| Errors cluster at one label boundary | The labels | The model |
| Two variants in one frame tied in noise | Frame: representation, task, or cheaper route | A third variant |
| Curve rising at step limit, preflight complete | Keep training or add compute | Everything else |

Only the last row buys scale (`>=1e8` steps names the small result justifying it).

- **Pivot dead mechanisms, not whole families:** After 2 valid children of one exact mechanism fail to beat the strongest trivial policy, stop repeating it unchanged and pivot—without locking out the broader research family when a stronger primitive, clean diagnostic, or `>3×` compute multiplier arrives.
- **Intervene before explaining:** Run a minutes-long causal intervention (toggle rule, force action, ablate input, fork state) first; read full paper body + appendices + code before implementing (`references/preflight-gates.md`).
- **Bound before searching:** Compute hindsight/offline ceiling first; run one single-comparison test with an explicit 0/N kill branch before a campaign.

## 3. Reporting

- Sentence 1: headline number beside strongest control (same panel/seeds), plus regime and `regime_validity` (`MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`).
- Confirm wins on a second fresh seed block; print per-suite rows beside pooled means; only call full trainer-state restores "continuation".
- Before operator playtest (exact SHA): virgin canonical receipt (`>=1M` roots), `$0` mech-interp + failure autopsy under deployed decoding, and obvious high-leverage `$0`/`<$2` levers from fresh `frontier` scan tested.
- Append clean controlled lever results (wins and nulls) to `references/effect-ledger.md`.

## Where the rest lives

- `references/preflight-gates.md`: confounder, Goodhart/scaling, PPO, obs/horizon/token, and intervention rules.
- `references/effect-ledger.md`: cross-project RL lever deltas, verdicts, and transferable lessons.
- `references/examples.md`: dated incidents by lever.
- `references/procedures.md`: field ladders (Karpathy, Jones, Schulman, Ng, Tuning Playbook, 2026 papers).
- Sibling skills: `/doe`, `/eval`, `/analyze`.
