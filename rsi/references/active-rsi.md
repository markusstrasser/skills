# Active RSI — Detailed Checks, Escalation Protocol & Grounded Cases

Reference detail for `/rsi` Mode 1 (`SKILL.md`). Read when implementing a boundary check, climbing the escalation ladder, or auditing a flat/suspicious run.

## 1. Boundary Truth-Plane Checks (full detail)

Put executable checks at the boundary that produces the artifact or receipt so bad data cannot travel downstream:

1. **Target-runtime load & step smoke:** After touching schema, tokenizer, weights, or sim binaries, load an actual saved incumbent *and* candidate in the target runtime and take a real step before launching a run.
2. **Fail-loud aggregation conservation:** Every fan-in/merge (`starmap`, shard combine, paired diff) rejects missing, duplicate, or unexpected keys, mismatched namespaces/seeds/root identities, and broken count conservation (`W + L + D == games`). Never emit paired SEs across unpaired roots.
3. **Diagnostic self-controls (positive + negative + trivial comparator):** Never trust a new metric, eval panel, or probe until you verify:
   - **Positive control:** A known-good policy/action fires the *native* engine signal end-to-end (`opportunity → command → engine ack → physical effect`), not a downstream proxy.
   - **Negative control:** An inactive head, on-CD ability, blocked state, or masked support yields exact `0` contribution and finite `0` gradient (never `0 * inf = NaN`).
   - **Trivial comparator:** Compare against a dumb baseline (stand-still spam, random legal, simple script) before claiming transfer or capability gain.
4. **Cadence & budget forecast on tick 1:** Log real optimizer steps (`actor_steps`, `critic_steps`, `rollouts_done`) in run receipts and project full-run counts on the first post-warmup step. Scaling batch size without scaling inner steps silently starves critic updates by 8–9×.
5. **Capacity, routing & utilization gate (day 1, not day 3):** Before tuning RL/BC knobs on a multi-task or long-horizon problem, log (a) parameter allocation across encoder, memory, and critic (`spatial_frac`, `critic/actor`), (b) compute utilization vs hardware roofline (if `<5%` FLOP-bound, 3× wider/deeper encoder+critic is nearly free wall-clock), (c) gradient & attention routing into every critical input group (`||dL/d_group||`, `rel_bias`/gate writes), and (d) live training-stream composition (stomp fraction, PFSP weight spread, actual wall-clock aux/window horizons). Never assume a tiny encoder/critic or an unverified rollout stream is healthy just because post-hoc eval ran.
6. **Cross-Vertical Confounder Sweep (7 verticals: Data × Compute × Eval × Affordance × Representation × Infra × Epistemics/Graveyard):** Before attributing a result to an algorithm, architecture, or hyperparameter — or entering a lever into the graveyard — audit all seven verticals on primary receipts (`ml-ladder/scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` and `cd ~/Projects/arena && tools/lane-py -- -m arena_bots.diag.confounder_check`): (a) **Data & support** (teacher ceiling ≥ target bar, training-stream stomp share ≤ 25%, non-trivial feature/action support), (b) **Compute & cadence** (matched numeric non-degenerate samples and learning-curve slope before killing capacity-coupled or high-variance levers), (c) **Eval & verifier** (seen-vs-heldout dissociation, native engine signal vs proxy, unresolved preregs), (d) **Affordance & sim** (every offered action reachable in engine with nonzero training eligibility/grad), (e) **Representation & prior** (no active KL/anchor lagging online RL >15pp without an EMA/self-distillation control; recurrent/PO probe coverage), (f) **Infra** (disk headroom, stale worktrees), and (g) **Epistemics & graveyard** (stale `frontier` scans >7d and `regime_validity` tags: `MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`).
7. **Hermetic standalone check:** Before claiming an artifact runs standalone, run it with `HOME=$(mktemp -d)` and caches disabled; unsetting project env vars alone leaves warm `~/.cache` paths reachable.

## 2. Five-Stage Anti-Local-Optimum Escalation Ladder (full detail)

1. **Stage 0 — Matched trace diff (before hypothesizing):** Pull 5–10 wins/good episodes and 5–10 losses/timeouts on the *same* seeds/opponents. Split failures by stage (e.g., `no_contact` vs `stalled` vs `active_exchange`) and read raw events/actions, not pooled means.
2. **Stage 1 — `$0` paired intervention (sham → 1-step → $k$-step → sustained):** Before spending compute to train away a supposed mistake, test the claim directly on paired seeds:
   - Compare sham vs 1-step fix vs $k$-step lookahead vs sustained teacher takeover.
   - If 1-step rescues `0/16` while sustained rescues `15/16`, the gap is multi-step trajectory control, not one missed button.
   - If forcing the "missing" action *hurts* while legality is `100%`, you are in a coordinated basin (local optimum), not a legality/exploration dead zone.
3. **Stage 2 — Receipts, tradeoffs & power check:** Inspect per-slice dissociation (a `+38% / -46%` swing hides behind a flat mean), multi-seed variance, and optimizer step counts. If your noise floor needs `+10 pp` to separate cleanly in 1–2 seeds, stop tuning `+2–3 pp` micro-knobs.
4. **Stage 3 — Unprimed cross-lab challenger:** After two valid misses or before launching an expensive run that bundles multiple explanations, dispatch **one** independent reviewer with raw receipts, matched good/bad traces, and exact code paths (never feed your favorite hypothesis as a leading question). Ask for *the cheapest test that could change the next action*:
   - Formal math / IS bias / clipping / power / optimization cadence → math-strong model (e.g. Astra `high`/`max`).
   - Paradigm shift / representation / objective / search reframing → generalist frontier model (e.g. Opus `high`/`max`).
5. **Stage 4 — Structural lever shift:** When local gradient tweaks are bounded by basin geometry, move up a structural lever: short-horizon counterfactual search (`fork` Q-values), founder/teacher diversity, multi-class/multi-task cross-pollination, credit-assignment horizon, or reward/opponent-pool geometry. Before committing to the pivot, pull fresh outside ideas (`frontier refresh` runs daily, but nothing pulls it into `/rsi` unless invoked): run `frontier brief --auto . --lenses <project-lenses>`, `frontier shepard . --project <project>` (for sleepers and reopened anchors), and 1 cross-domain wildcard (`frontier hot --days 7` or an adjacent non-home lens).

## 3. Grounded Examples (verified Arena cases)

| What fooled us first | Cheap check that broke the illusion | Harness check landed |
|---|---|---|
| `46/48` looked like strong transfer | Trivial comparator (stand still + cast Heavy) won **`48/48`** on the same panel | Always score trivial comparator on new panels |
| First wrong command looked decisive | Replacing 1st command rescued **`0/16`**; sustained teacher takeover rescued **`15/16`** | Paired 1-step vs sustained intervention before training |
| Timeouts looked like a short clock | Raw trace stage check showed zero-contact standoffs, not unfinished fights | Emit `timeout_no_contact` / `stalled` / `active` in receipts |
| Low pillar use looked like a legality/dead-zone bug | `PEEK_PILLAR` was legal **`100%` (`752/752`)**; forced priors hurt **`-9.4` to `-37.5 pp`** | Check legality + `$0` paired intervention before exploration hacks |
| Sharded PPO looked flat from "bad hyperparams" | Step-count audit showed critic starved **`8–9×` (`576` vs `4,632`)**; 2-seed power for `+4 pp` was only **`56.9%`** | `[CADENCE-FORECAST]` / `[CADENCE-ALARM]` + step receipts; hunt `+10–15 pp` levers |
| Proxy interrupt metric & silent boundary bugs | `_kl_v2` gave `0 * inf = NaN` on inactive heads; shard merge overwrote dupes; `foe CS CD` proxy differed from native `INTERRUPT_EVENT == 17` | Inactive-head `NaN` grad test, fail-loud `referee_merge`, 4 native end-to-end tactic fixtures |
