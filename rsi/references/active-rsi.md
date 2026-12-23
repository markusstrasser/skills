# Active RSI — Detailed Checks, Pareto Escalation & Grounded Cases

Reference detail for `/rsi` Mode 1 (`SKILL.md`). Read when implementing a boundary check, climbing the Pareto escalation order, or running the blind challenger.

## 1. Boundary Truth-Plane Checks (full detail)

Put executable checks at the boundary that produces the artifact or receipt so bad data cannot travel downstream:

1. **Target-runtime load & step smoke:** After touching schema, tokenizer, weights, or sim binaries, load an actual saved incumbent *and* candidate in the target runtime and take a real step before launching a run.
2. **Fail-loud aggregation conservation:** Every fan-in/merge (`starmap`, shard combine, paired diff) rejects missing, duplicate, or unexpected keys, mismatched namespaces/seeds/root identities, and broken count conservation (`W + L + D == games`). Never emit paired SEs across unpaired roots.
3. **Diagnostic self-controls (positive + negative + trivial comparator):** Never trust a new metric, eval panel, or probe until you verify:
   - **Positive control:** A known-good policy/action fires the *native* engine signal end-to-end (`opportunity → command → engine ack → physical effect`), not a downstream proxy.
   - **Negative control:** An inactive head, on-CD ability, blocked state, or masked support yields exact `0` contribution and finite `0` gradient (never `0 * inf = NaN`).
   - **Trivial comparator:** Compare against a dumb baseline (stand-still spam, random legal, simple script) before claiming transfer or capability gain.
4. **Hermetic standalone check:** Before claiming an artifact runs standalone, run it with `HOME=$(mktemp -d)` and caches disabled; unsetting project env vars alone leaves warm `~/.cache` paths reachable.
5. **ML preflight, cadence, capacity & 7-vertical confounders:** `/ml-ladder` (`ml-ladder/SKILL.md`, `references/preflight-gates.md`, `scripts/preflight_check.py`) is the single source of truth for step-cadence forecasts, capacity/routing gates, objective screens, and `MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED` tagging.

## 2. Four-Stage Pareto Escalation Order (full detail)

1. **Stage 0 — Discriminating Formal / Code Check** *(when math, semantics, or invariance is load-bearing)*: Before writing training code or spending compute, verify equations, units, masks, decay horizons, IS ratios, or invariances directly on the exact code slices. Settle everything local tests or quick derivations can settle first; invoke a cross-lab formal proof only when local checks cannot decide.
2. **Stage 1 — Raw-Trace & `$0` Frozen-Data Probe:**
   - Pull 5–10 wins/good episodes and 5–10 losses/timeouts on the *same* seeds/opponents, split by stage (`no_contact` / `stalled` / `active`), and inspect raw events (`grep`/`cat`), not pooled means.
   - Run `$0` paired interventions on existing artifacts (sham → 1-step → $k$-step → sustained takeover). If 1-step rescues `0/16` while sustained rescues `15/16`, the gap is multi-step trajectory control, not one missed button. If forcing an action *hurts* while legality is `100%`, you are in a coordinated basin, not an exploration dead zone.
   - Check per-slice dissociation (a `+38% / -46%` swing hides behind a flat mean), multi-seed noise floor, and real optimizer step counts before tuning small knobs.
3. **Stage 2 — Cheap / Parallel Prototype** *(default open for high-upside bets)*: Test high-upside mechanisms cheaply (throwaway branch, `$0` Colab, `<$0.50` probe) on ceiling upside and falsification cost—never wait for the current baseline to fail before probing a frontier paradigm—before paying full PR, review, and landing tax. Deterministic fixes skip prototyping. **Survivorship-bias rule:** preserve failed discriminators and primary evidence in the owning memo or ledger to prevent repeating the exact failed mechanism unchanged, without locking whole research families behind defensive `"revisit only if"` gates.
4. **Stage 3 — Land Proven Winners & Disclose L2+ Changes:** Land validated winners cleanly and explicitly surface non-obvious reward, eval, metric, data-filter, or architecture changes in the owning artifact or PR description.

## 3. Named-Alternative Reopening & Blind Challenger (`scripts/challenger.py`)

Trigger when stuck (2+ consecutive failures in the same mechanism family or plateau) and cheap local discrimination is exhausted:

```bash
python3 ~/Projects/skills/rsi/scripts/challenger.py --repo . [--goal-file README.md] [--effort high]
```

- **Manufactured asymmetry (data-sighted, narrative-blind):** Prefers `--goal-file` or `README.md` (first 20 lines, badges stripped; `.claude/mission-state.md` only as fallback), strips commit subjects (keeping `<sha8> <timestamp>` cadence + `git diff --stat <base>..HEAD`), and allowlists machine ledger fields (preserving numeric `summary` dicts and `reopen_if`/`revive_if` while stripping agent prose and non-evidentiary `one_line` signage). Auto-selects a reviewer model from a different lab than the calling harness and records `caller_lab`, `reviewer_lab`, and `cross_lab`.
- **Output:** Writes a receipt bound to `git_sha`, `git_dirty`, `ledger_sha256`, and `packet_sha256` (`challenger-receipt/1`: `NOOP`, `CHALLENGE` with `load_bearing_assumption`/`distinct_alternative`/`cheapest_probe`/`kill_rule`, or `UNAVAILABLE` if offline/quota-limited — never conflating unavailable with `NOOP`) to `<git-common-dir>/rsi-challenger-receipts/` (shared across worktrees).
- **Offline evidence-debt audit (no new hook):** Score frozen prospective `E1` episodes (`>=2` same-family kills + continued prod building) offline via `python3 ~/Projects/skills/rsi/scripts/replay_evidence_debt.py --repo . --prospective`.
- **Structural lever shift:** When local gradient tweaks are basin-bounded, pull fresh outside ideas before committing to a pivot via `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and `frontier hot --days 7`.

## 4. Grounded Examples (verified Arena & harness cases)

| What fooled us first | Cheap check that broke the illusion | Harness check landed |
|---|---|---|
| `46/48` looked like strong transfer | Trivial comparator (stand still + cast Heavy) won **`48/48`** on the same panel | Always score trivial comparator on new panels |
| First wrong command looked decisive | Replacing 1st command rescued **`0/16`**; sustained teacher takeover rescued **`15/16`** | Paired 1-step vs sustained intervention before training |
| Timeouts looked like a short clock | Raw trace stage check showed zero-contact standoffs, not unfinished fights | Emit `timeout_no_contact` / `stalled` / `active` in receipts |
| Low pillar use looked like a legality/dead-zone bug | `PEEK_PILLAR` was legal **`100%` (`752/752`)**; forced priors hurt **`-9.4` to `-37.5 pp`** | Check legality + `$0` paired intervention before exploration hacks |
| Sharded PPO looked flat from "bad hyperparams" | Step-count audit showed critic starved **`8–9×` (`576` vs `4,632`)**; 2-seed power for `+4 pp` was only **`56.9%`** | `[CADENCE-FORECAST]` / `[CADENCE-ALARM]` + step receipts; hunt `+10–15 pp` levers |
| Proxy interrupt metric & silent boundary bugs | `_kl_v2` gave `0 * inf = NaN` on inactive heads; shard merge overwrote dupes; `foe CS CD` proxy differed from native `INTERRUPT_EVENT == 17` | Inactive-head `NaN` grad test, fail-loud `referee_merge`, 4 native end-to-end tactic fixtures |
| `0.95` GRU probe `R²` & Minimax Exploiter shaping looked sound | Stage-0 formal check (`19m`, `$0`) proved `diagnose.py` probed `LN(h_t+scene_t)` (`scene_r2 > r2`) and exploiter shaping flipped advantage sign at `0 < δ < α/(1+α)` | Stage-0 math check before training; split `gru_only` vs `scene_only` probe |
| `150 ms` cliff looked like pure RL/GRU delay learning | `$0` 4,752-fight causal intervention proved live `OWN_SLOT` + synced foe offset (`Arm C`) recovered **`66.7%`** zero-shot vs naive `Arm B` (`+1.05 yd` error) | Paired Stage-1 causal probe before delay RL sweeps |
| `8 commits / 3,000 LOC` drift gate looked sharp from quantile ratios | Zero-lookahead replay (`replay_evidence_debt.py`) showed **`1.54/day`** (`89%` unmatched) vs `E1` same-family kills at **`0.167/day` (`0%` infra FP)** | Always replay behavioral gates offline before live wiring |
