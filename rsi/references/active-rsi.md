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
3. **Stage 2 — Cheap / Parallel Prototype** *(for uncertain mechanisms)*: Test surviving mechanisms cheaply (throwaway branch, `$0` Colab, `<$0.50` probe) before paying full PR, review, and landing tax. Deterministic fixes skip prototyping. **Survivorship-bias rule:** always preserve failed discriminators, primary evidence, and reopening criteria in the owning memo or ledger even when prototype code is discarded.
4. **Stage 3 — Land Proven Winners & Disclose L2+ Changes:** Land validated winners cleanly and explicitly surface non-obvious reward, eval, metric, data-filter, or architecture changes in the owning artifact or PR description.

## 3. Named-Alternative Reopening & Blind Challenger (`scripts/challenger.py`)

Trigger when stuck (2+ consecutive failures in the same mechanism family, flat score across variants, or before escalating spend/implementation under uncertainty):

```bash
python3 ~/Projects/skills/rsi/scripts/challenger.py --repo . [--model claude-opus-5-6] [--effort high]
```

- **Manufactured asymmetry (data-sighted, narrative-blind):** The script collects only raw machine facts — first 25 lines of `.claude/mission-state.md` (or `README.md`), `git log --oneline -n 15`, `git diff --stat <base>..HEAD`, and the tail 12 rows of the experiment ledger (`bots/EXPERIMENTS.jsonl`, `EXPERIMENTS.jsonl`, or `evolver/ledger.jsonl`) with agent prose, self-verdicts, and `PASS` badges stripped.
- **Output:** Writes a SHA-bound `challenger-receipt/1` JSON (`git_sha`, `ledger_sha256`, `verdict: "CHALLENGE"|"NOOP"`, `load_bearing_assumption`, `distinct_alternative`, `cheapest_probe`, `kill_rule`, `raw_markdown_path`) to `<git-common-dir>/rsi-challenger-receipts/` so it is script-authored and shared across worktrees. Fails open cleanly if `llmx` is offline or hits a quota limit (`exit 6`).
- **Structural lever shift:** When local gradient tweaks are basin-bounded, pull fresh outside ideas before committing to a pivot via `frontier brief --auto . --lenses <lenses>`, `frontier shepard . --project <project>`, and `frontier hot --days 7`.

## 4. Grounded Examples (verified Arena cases)

| What fooled us first | Cheap check that broke the illusion | Harness check landed |
|---|---|---|
| `46/48` looked like strong transfer | Trivial comparator (stand still + cast Heavy) won **`48/48`** on the same panel | Always score trivial comparator on new panels |
| First wrong command looked decisive | Replacing 1st command rescued **`0/16`**; sustained teacher takeover rescued **`15/16`** | Paired 1-step vs sustained intervention before training |
| Timeouts looked like a short clock | Raw trace stage check showed zero-contact standoffs, not unfinished fights | Emit `timeout_no_contact` / `stalled` / `active` in receipts |
| Low pillar use looked like a legality/dead-zone bug | `PEEK_PILLAR` was legal **`100%` (`752/752`)**; forced priors hurt **`-9.4` to `-37.5 pp`** | Check legality + `$0` paired intervention before exploration hacks |
| Sharded PPO looked flat from "bad hyperparams" | Step-count audit showed critic starved **`8–9×` (`576` vs `4,632`)**; 2-seed power for `+4 pp` was only **`56.9%`** | `[CADENCE-FORECAST]` / `[CADENCE-ALARM]` + step receipts; hunt `+10–15 pp` levers |
| Proxy interrupt metric & silent boundary bugs | `_kl_v2` gave `0 * inf = NaN` on inactive heads; shard merge overwrote dupes; `foe CS CD` proxy differed from native `INTERRUPT_EVENT == 17` | Inactive-head `NaN` grad test, fail-loud `referee_merge`, 4 native end-to-end tactic fixtures |
