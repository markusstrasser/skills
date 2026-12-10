---
name: rsi
description: "Use when: /rsi (active anti-local-optimum & self-building harness: break flatlines/plateaus, build boundary truth-plane checks, run $0 paired interventions, convert operator catches into executable checks) OR /rsi close (session-end digest nudge, verify one claim, ack). NOT deep multi-session retro (/observe retro)."
user-invocable: true
argument-hint: "[diagnose|harden|close]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
effort: high
---

# RSI — Active Local-Optimum Breaker & Session Close

Two modes:
- **Active RSI (`/rsi`, `/rsi diagnose`, `/rsi harden`)** — use **mid-project** whenever a metric plateaus, two probes miss on the same theory, a diagnostic looks suspiciously clean/broken, or the operator catches a flaw you should have caught yourself.
- **Session Close (`/rsi close`)** — thin Tier 1 close for the goal-gated learning loop (`SessionStart`/`SessionEnd` digest verify + ack). Do not run `/rsi close` mid-goal unless explicitly invoked.

---

## Mode 1: Active RSI — Escape Local Optima & Build Your Own Harness

**Core failure mode:** testing *inside* the first plausible explanation instead of testing the explanation itself — and shipping proxy diagnostics without testing the diagnostic's own positive, negative, and trivial controls.

### 1. Boundary Truth-Plane Checks (verify inside producing commands, not downstream prose)

Put executable checks at the boundary that produces the artifact or receipt so bad data cannot travel downstream:

1. **Target-runtime load & step smoke:** After touching schema, tokenizer, weights, or sim binaries, load an actual saved incumbent *and* candidate in the target runtime and take a real step before launching a run.
2. **Fail-loud aggregation conservation:** Every fan-in/merge (`starmap`, shard combine, paired diff) rejects missing, duplicate, or unexpected keys, mismatched namespaces/seeds/root identities, and broken count conservation (`W + L + D == games`). Never emit paired SEs across unpaired roots.
3. **Diagnostic self-controls (positive + negative + trivial comparator):** Never trust a new metric, eval panel, or probe until you verify:
   - **Positive control:** A known-good policy/action fires the *native* engine signal end-to-end (`opportunity → command → engine ack → physical effect`), not a downstream proxy.
   - **Negative control:** An inactive head, on-CD ability, blocked state, or masked support yields exact `0` contribution and finite `0` gradient (never `0 * inf = NaN`).
   - **Trivial comparator:** Compare against a dumb baseline (stand-still spam, random legal, simple script) before claiming transfer or capability gain.
4. **Cadence & budget forecast on tick 1:** Log real optimizer steps (`actor_steps`, `critic_steps`, `rollouts_done`) in run receipts and project full-run counts on the first post-warmup step. Scaling batch size without scaling inner steps silently starves critic updates by 8–9×.
5. **Capacity, routing & utilization gate (day 1, not day 3):** Before tuning RL/BC knobs on a multi-task or long-horizon problem, log (a) parameter allocation across encoder, memory, and critic (`spatial_frac`, `critic/actor`), (b) compute utilization vs hardware roofline (if `<5%` FLOP-bound, 3× wider/deeper encoder+critic is nearly free wall-clock), (c) gradient & attention routing into every critical input group (`||dL/d_group||`, `rel_bias`/gate writes), and (d) live training-stream composition (stomp fraction, PFSP weight spread, actual wall-clock aux/window horizons). Never assume a tiny encoder/critic or an unverified rollout stream is healthy just because post-hoc eval ran.
6. **Cross-Vertical Confounder Sweep (7 verticals: Data × Compute × Eval × Affordance × Representation × Infra × Epistemics/Graveyard):** Before attributing a result to an algorithm, architecture, or hyperparameter — or entering a lever into the graveyard — audit all seven verticals on primary receipts (`ml-ladder/scripts/preflight_check.py --check-data-confounders <audit.json> --require-complete` and `just -f ~/Projects/agent-infra/justfile confounder-sweep`): (a) **Data & support** (teacher ceiling ≥ target bar, training-stream stomp share ≤ 25%, non-trivial feature/action support), (b) **Compute & cadence** (matched numeric non-degenerate samples and learning-curve slope before killing capacity-coupled or high-variance levers), (c) **Eval & verifier** (seen-vs-heldout dissociation, native engine signal vs proxy, unresolved preregs), (d) **Affordance & sim** (every offered action reachable in engine with nonzero training eligibility/grad), (e) **Representation & prior** (no active KL/anchor lagging online RL >15pp without an EMA/self-distillation control; recurrent/PO probe coverage), (f) **Infra** (disk headroom, stale worktrees), and (g) **Epistemics & graveyard** (stale `frontier` scans >7d and `regime_validity` tags: `MECHANISTIC | REGIME_BOUND | VOID_CONFOUNDED`).
7. **Hermetic standalone check:** Before claiming an artifact runs standalone, run it with `HOME=$(mktemp -d)` and caches disabled; unsetting project env vars alone leaves warm `~/.cache` paths reachable.

### 2. Five-Stage Anti-Local-Optimum Escalation Ladder

When a score is flat or two consecutive probes on one theory miss, **stop retrying the same explanation** and climb one rung at a time:

1. **Stage 0 — Matched trace diff (before hypothesizing):** Pull 5–10 wins/good episodes and 5–10 losses/timeouts on the *same* seeds/opponents. Split failures by stage (e.g., `no_contact` vs `stalled` vs `active_exchange`) and read raw events/actions, not pooled means.
2. **Stage 1 — `$0` paired intervention (sham → 1-step → $k$-step → sustained):** Before spending compute to train away a supposed mistake, test the claim directly on paired seeds:
   - Compare sham vs 1-step fix vs $k$-step lookahead vs sustained teacher takeover.
   - If 1-step rescues `0/16` while sustained rescues `15/16`, the gap is multi-step trajectory control, not one missed button.
   - If forcing the "missing" action *hurts* while legality is `100%`, you are in a coordinated basin (local optimum), not a legality/exploration dead zone.
3. **Stage 2 — Receipts, tradeoffs & power check:** Inspect per-slice dissociation (a `+38% / -46%` swing hides behind a flat mean), multi-seed variance, and optimizer step counts. If your noise floor needs `+10 pp` to separate cleanly in 1–2 seeds, stop tuning `+2–3 pp` micro-knobs.
4. **Stage 3 — Unprimed cross-lab challenger:** After two valid misses or before launching an expensive run that bundles multiple explanations, dispatch **one** independent reviewer with raw receipts, matched good/bad traces, and exact code paths (never feed your favorite hypothesis as a leading question). Ask for *the cheapest test that could change the next action*:
   - Formal math / IS bias / clipping / power / optimization cadence → math-strong model (e.g. Astra `max`).
   - Paradigm shift / representation / objective / search reframing → generalist frontier model (e.g. Opus `max`).
5. **Stage 4 — Structural lever shift:** When local gradient tweaks are bounded by basin geometry, move up a structural lever: short-horizon counterfactual search (`fork` Q-values), founder/teacher diversity, multi-class/multi-task cross-pollination, credit-assignment horizon, or reward/opponent-pool geometry. Before committing to the pivot, pull fresh outside ideas (`frontier refresh` runs daily, but nothing pulls it into `/rsi` unless invoked): run `frontier brief --auto . --lenses <project-lenses>`, `frontier shepard . --project <project>` (for sleepers and reopened anchors), and 1 cross-domain wildcard (`frontier hot --days 7` or an adjacent non-home lens).

### 3. Self-Owning Harness Loop (stop needing the operator to rescue you)

Every time the operator catches a blind spot, bad eval, or premature spend, ask: *what cheap executable check at the producing boundary would have caught this automatically before I proposed it?*

- **First occurrence:** Add a positive-control regression test or report-only receipt/alarm (`cadence_alarm`, `matchup_tradeoff_alarm`, `timeout_no_contact`) so thresholds prove they fire on broken runs and stay quiet on healthy ones.
- **Second occurrence of the same defect class:** Promote to a fail-loud assertion inside the producing command (`referee_merge`, `load_actor`, `paired_diff`, `trainer`).
- **Anti-bloat rule:** Never add generic "remember to zoom out" prose, Stop-hooks, or lint gates that lack a positive control. Delete checks that cry wolf without catching real bugs.

### 4. Grounded Examples (verified Arena cases)

| What fooled us first | Cheap check that broke the illusion | Harness check landed |
|---|---|---|
| `46/48` looked like strong transfer | Trivial comparator (stand still + cast Heavy) won **`48/48`** on the same panel | Always score trivial comparator on new panels |
| First wrong command looked decisive | Replacing 1st command rescued **`0/16`**; sustained teacher takeover rescued **`15/16`** | Paired 1-step vs sustained intervention before training |
| Timeouts looked like a short clock | Raw trace stage check showed zero-contact standoffs, not unfinished fights | Emit `timeout_no_contact` / `stalled` / `active` in receipts |
| Low pillar use looked like a legality/dead-zone bug | `PEEK_PILLAR` was legal **`100%` (`752/752`)**; forced priors hurt **`-9.4` to `-37.5 pp`** | Check legality + `$0` paired intervention before exploration hacks |
| Sharded PPO looked flat from "bad hyperparams" | Step-count audit showed critic starved **`8–9×` (`576` vs `4,632`)**; 2-seed power for `+4 pp` was only **`56.9%`** | `[CADENCE-FORECAST]` / `[CADENCE-ALARM]` + step receipts; hunt `+10–15 pp` levers |
| Proxy interrupt metric & silent boundary bugs | `_kl_v2` gave `0 * inf = NaN` on inactive heads; shard merge overwrote dupes; `foe CS CD` proxy differed from native `INTERRUPT_EVENT == 17` | Inactive-head `NaN` grad test, fail-loud `referee_merge`, 4 native end-to-end tactic fixtures |

---

## Mode 2: `/rsi close` — Session Close

Thin Tier 1 close for the goal-gated learning loop. Loads this session's close digest,
verifies one principal claim, captures one structural lesson, acks.

**Do not run mid-goal** unless the user explicitly invoked `/rsi close`. SessionEnd
already skipped Tier 1 when goal is still active.

### When to invoke

- User says `/rsi close` or asks for session retrospective with evidence
- SessionStart nudge: "Prior session … has an RSI close digest"
- Goal was achieved this session and digest exists

### Workflow

#### 1. Load digest

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py \
  --latest-digest "${CLAUDE_SESSION_ID:-$(cat .claude/current-session-id 2>/dev/null)}"
```

`CLAUDE_SESSION_ID` is this session's own id. `.claude/current-session-id` is shared by every
session in the checkout and holds whichever wrote last, so with a peer session it can name the
peer: never ack from it.

Selects this session's last `reflect.close-digest.v1` row — never a `close-ack.v1`
(acks share the file and dominate the tail; blind `tail -1` returns an ack). A full id or
a unique ≥8-char prefix works. An empty session arg falls back to the newest **pending**
digest in the current project — the SessionStart-nudge case, where the digest belongs to a
prior session; `--any-project` crosses projects. A digest past the 14-day transcript
horizon (or whose transcript is gone) is expired, not pending; asking for it by id still
prints it, with a `[STALE-DIGEST: …]` line on stderr.

If exit 1 (no digest): drain the queue, then retry:

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --drain
```

The drain is fail-loud: it prints `N intents read, M digests written, K skipped (…)`
and exits nonzero on a silent zero. Still no digest after a clean drain → this session
had no Tier-1-eligible close; stop here.

#### 2. Verify one load-bearing claim

First read the digest's `real_issue_kinds` + `verify_hint` — they name WHY this close fired and
point the verify at the right claim:
- `unsupported_completion` → **fabrication risk**: re-run the claimed-successful command, confirm the outcome.
- `user_rescued_failure` → verify the fix actually landed (test exit / gate / hash), not the recovery narration.
- `goal_achieved` / `operator_flag` → verify the achievement or what the operator flagged.

Pick ONE claim from the session episode (not the `/goal` Haiku evaluator — that is a proxy):

- Pipeline: `just sample-state`, receipt hash, `_STATUS.json` mtime
- Code: test exit code, `just validate` leaf gate
- Artifact: file hash, `gate_truth` output

Record the command + output snippet. If verification fails, report failure — do not attach evidence.

#### 3. Close: structural lesson + ack

The close centers on the Step-2 verify plus ONE durable capture — write the structural
lesson where the next session finds it: a project memory file (+ MEMORY.md pointer), OR
at most **one** `[obs]` line in the project's improvement log / `MAINTAIN.md`. One
destination, not several.

**RSI-hindsight CLOSE (observe 2026-07-10):** if the human said "why didn't you find…" /
RSI-meta this session, do **not** chat-apologize. Cite the file artifact:

```bash
just -f ~/Projects/agent-infra/justfile rsi-hindsight-enqueue
# then Read artifacts/rsi-hindsight/LATEST.md — quote the matching queue row id
```

Convert the top matching row into a maintain draft or detector proposal (steward /
`maintain-candidates.json`), then leave the row queued for `/observe maintain`.
Do **not** expand REDISCOVERY regexes while the over_caution ablation window is open.

**MEMORY discipline:** never paste session blocks into `MEMORY.md`. Write the fact to a topic
file (`project_*.md` Revisions, `research/`, `decisions/`), then add or update **one**
MEMORY.md pointer line. The memory hook reports the index size after each edit; compact when
it says so (warns above ~17 KB of a ~24 KB read limit).

**If digest has `operator_dx_reflex` (non-empty) or `operator_dx` in `real_issue_kinds`:**
fill the four fields for the top intervention (max one action):

```json
{
  "operator_added_value": "what the operator contributed",
  "miss_class": "discovery|tool_reuse|stopping|dx|queue|eval|other",
  "would_have_prevented": "existing tool|new hook proposal|skill update|backlog row|noop",
  "action_taken": "path written OR explicit noop reason"
}
```

Rules (steward `2026-07-09-rsi-dx-reflex.md`):
- Obvious no-downside local fix → do it, put path in `action_taken`.
- Global/hook-level → write one steward proposal, cite it in `action_taken`.
- No strictly-better change → `would_have_prevented: noop` + reason in `action_taken`.
- Do NOT dump RSI prose into every answer — only at close.

`fm.py attach-evidence` is **optional** — `fm-evidence.jsonl` is auto-fed by the capture
path (~1.7K rows); attach manually ONLY when the verify surfaced novel evidence no
automated row carries:

```bash
cd ~/Projects/agent-infra && uv run python3 scripts/fm.py attach-evidence <FM_ID> \
  --session <SESSION_ID> --quote "<verified fact + command output>"
```

Then ack the digest (stops SessionStart nudge). **arc-agi + operator_dx:** append Mode-3 grade
(only when you have a derivability judgment — skip if NON-DERIVABLE taste call):

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --ack <SESSION_ID> \
  --hindsight '{"item":"operator:<slug>","grade":"DERIVABLE","evidence":"<what operator added>","gap":"<would_have_prevented>"}'
```

Grades: `DERIVABLE` | `NON-DERIVABLE` (taste/telos — logged, no fault). No auto-append on ack
without `--hindsight` — avoids empty stub cruft. `--ack` takes the full id or a unique ≥8-char
prefix and writes the full id; an id with no digest exits 1 and writes nothing; another
project's digest needs `--any-project`.

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --ack <SESSION_ID>
```

#### 4. Steward proposal (optional, max one)

If a concrete, reversible guard would prevent recurrence:

```bash
# Write to ~/.claude/steward-proposals/YYYY-MM-DD-<slug>.md
# /observe maintain reads these on next tick
```

One proposal max. Prefer attach-evidence over new infrastructure.

**Backpressure gate:** skip the proposal entirely when `just steward-reconcile` reports > 40 open —
the queue is frozen until drained (`just questions-drain --dispatch`). The cap is measured, not a
style choice (2026-09-02 tabula rasa: 105 open proposals, 118 stale questions, zero human
dispositions in 22 days).

### Vetoes

- Never hook Stop for this workflow
- No LLM on SessionEnd (capture is already done)
- Do not trust goal-achieved without independent verification
- Max one `[obs]` OR one steward proposal per close

### Related

- ADR: `agent-infra/decisions/2026-06-15-rsi-session-close-gate.md`
- Capture: `agent-infra/scripts/reflect_capture.py`
- Digest: `agent-infra/scripts/reflect_session_close.py`
- Deep retro: `/observe retro` (manual, heavier)
