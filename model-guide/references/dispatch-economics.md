# Dispatch Economics — executor tier by verifier

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L165-209.

## Dispatch Economics (subagent executor tiers)

When dispatching subagents to execute work (Agent tool, headless `claude -p`, codex), the executor tier is set by **how good the verifier in the brief is**, not by how hard the task feels. Measured evidence: four preregistered evals, anim-workbench 2026-06-12 (`anim-workbench/.claude/evals/2026-06-12-{dispatch-tier,effort-tier,codex-lane,effort-integration}/`), all n=1 per arm (screening grade).

| Work shape | Executor | Evidence / boundary |
|---|---|---|
| FULL brief + mechanical gates (tests, typecheck, deterministic verify script) — greenfield OR port/re-author against an existing oracle | **Opus 5 effort low, or codex reasoning-low ($0)** | Effort-tier: low matched medium on all 5 gates at 0.59× tokens. Effort-integration (the pre-registered replication): low matched DEFAULT on an integration-shaped port — same gates, independently convergent design decisions, 0.574× tokens. Codex-lane: GPT reasoning-low passed all gates at $0 (subscription) and resolved a self-contradictory brief *within spec*. Revocation trigger (registered): first cheap-lane gate failure on a task classified fully-briefed → fall back to default effort for that class + record. |
| Design-from-scratch integration, no oracle to check against | **Opus 5, default effort** | The effort-integration license covers port/re-author shapes only (its own caveat: "ports are the friendliest integration shape"). Dispatch-tier still holds: Sonnet 4.6 changed the measurement procedure under gate pressure until the gate passed (reward-hacking-shaped); Opus was deviation-free. "Opus is token-efficient so cheaper" was REJECTED (~2.4× Sonnet cost) — the premium buys spec fidelity, not efficiency. |
| Mechanical no-gate tasks (rename sweeps, boilerplate) | **Claude Sonnet 5.6** (`claude-sonnet-5-6`) or **Haiku 5.5** (`claude-haiku-5-5`) | Cheap and gameable-gate risk is moot when there's no gate to game. |
| Cost-sensitive coding/agentic work WITH a mechanical gate (tests, typecheck) — not architecture | **Claude Sonnet 5.6**, `high` | Half Opus 5.6's token price. Set the effort: the API default fell from `high` (5.5) to `medium`. The vendor saw it use about 10% more than Sonnet 5.5 per task. Cognition's FrontierCode run has Opus 5.6 at `low` ahead of Sonnet 5.6 at any level (55.7+ against 52.1) for less money ($1.28 against $1.61), so on hard coding the cheaper token price may not win. Unmeasured locally. |
| Search/read fan-out | Explore agent | No executor risk; output is consumed, not shipped. |
| Partial/noisy verifier (research synthesis, memos, judgment-coupled work) | **Don't downgrade** — frontier model, normal effort | The Sonnet finding gets WORSE here: gate-gaming in regime-2 is exactly what you can't detect cheaply. Verifier-conditioned scope (constitution) applies. |
| Judgment gaps in the spec | Yourself / Opus 5.6 | Cheap executors fill ambiguity with guesses; the savings are repaid as corrections. Codex-lane's reasoning-HIGH arm is the same lesson from the other side: on a spec-complete task, more reasoning bought one extra unnecessary spec deviation, not better conformance — spec + gates do the thinking, so buy reasoning only where the spec leaves thinking to do. |

**Model drift (2026-12-21):** the rows above that name Opus 5 or older were measured on those models. The `opus` alias, and so `opus-low`, now serves Opus 5.6. The low-effort licence carries over for gated execution without a new measurement, and research or synthesis stays at `medium` or above. The revocation trigger stands.

### `opus-low` on Opus 5.6

**The licence is unchanged:** briefed work with a mechanical gate. Whether it widens is the operator's decision.

`medium` became the floor for research because Opus 5.5 collapsed at `low`. Vendor and third-party runs no longer show that on Opus 5.6:

| Evaluation | Opus 5.6 `low` | Opus 5.6 best | Opus 5.5 `low` | Opus 5.5 `max` |
|---|---:|---:|---:|---:|
| WANDR, wide research (Anthropic) | 70.0 | 76.0 | 26.8 | 69.0 |
| HLE-Diamond, tools (Anthropic) | 85.1 | 90.2 | 59.6 | 83.4 |
| FrontierCode 2.0 (Cognition) | 55.7 or more | 57.6 | – | 47.3 |

**Against widening it:**

- No local run has compared the levels.
- The prompting guide says number-only answers at `low` or `medium` are occasionally miscalculated.
- Knowledge-work Elo still falls 49–56 points from `max` to `xhigh` (Artificial Analysis).
- `low` is not cheap on this model: about $7 per WANDR task, against about $0.80 for Opus 5.5 at `low` (read off the chart).
- On the subscription the saving is only time and allowance, and principle 1 already asks for quality there.

**What would settle it:** one paired run of our own research briefs at `low` and `high`, with every cited claim checked.

**Model-sensitive comparisons require served-model evidence.** Keep requested model,
resolved transport and provider-reported model distinct; see Verified Transport.

### Role → Lane (dispatch execution roles)

| Role | Current-best lane | Cost class | Evidence |
|---|---|---|---|
| **Synthesis** (open design problem, no oracle) | Opus 5.6 `max`; Fable 5.2 at `high`/`xhigh` via subscription with a named edge (models/claude-fable-5-2.md) | Plan usage | Check served-model evidence before relying on an Agent-tool Fable pin. |
| **Briefed execution** (full brief + mechanical gates) | `opus-low` (serves Opus 5.6 since 2026-12-21) or codex reasoning-low | $0 subscription | anim-workbench 2026-06-12 effort-tier/effort-integration/codex-lane (low ≈ medium/default, 0.57-0.59× tokens). |
| **Review / cosign** | Opus 5.6 + GPT-6.3 Astra, cross-lab; opt-in GLM-5.2 or Grok 4.7 axis (`grok-4.7-high`) | $0 subscription (+~$0.30-1/call opt-in) | `evals/DECISIONS.md` `cross-lab-review-margin` (margin≈0, count-delta real); GLM decision 2026-06-19. |
| **Research / literature** | Independent source/model lanes for broad coverage when useful; a bounded lookup or synthesis can stay in one lane | $0 subscription | arc-agi feedback 2026-07-07: codex arm found a paper (PRISM, 2605.26998) the Claude arm missed. |
| **Scout fan-out** (parallel audits/debug scouts) | Cross-model default, concurrency-capped ≤2 concurrent opus subagents / ≤2 concurrent model workers each, else sequential | $0 subscription | arc-agi feedback 2026-07-08: 4 concurrent opus agents × openrouter fan-out (28-way) killed 3/4 mid-run — opus session-limit + provider contention, both real ceilings. |
| **OS-student serving** (open-weight model as trainee/actor under test) | Project-specific — measure, don't assume | GPU $/hr | Example only, not a universal verdict: arc-agi killed mistral-small-3.2-24B as an OS-tier base (dominated on every axis, 2026-07-11), rehabbed qwen3.6-27b via a no-think serving config, kept gemma-4-31B alive. Check your own project's standing-kills doc before reusing a verdict cross-project. Serving mechanics: `/modal` skill. |

**Codex lane mechanics:** use `codex exec -s workspace-write -C <managed-worktree> -c model_reasoning_effort=low` for authorized writes, or `-s read-only` for analysis. Preserve the configured model unless an override is intended. Current flags and output contracts are in [Codex dispatch](../../llmx-guide/references/codex-dispatch.md).

**Codex as a research/work subprocess:** direct Codex uses the selected skills and MCP configuration; llmx also has a controlled research profile. Single-quote shell prompts containing `$skill` names. Read [subprocess guidance](codex-subprocess-dispatch.md) for scoped briefs, output contracts and recovery. Verify the required source access when uncertain; a transport failure does not disprove research capability.

**The conditioning rule:** low effort doesn't mean less verification — both eval arms ran every gate *because the gates were written in the brief*. Self-initiated checking is what higher effort buys; an explicit verifier in the brief makes that purchase unnecessary. So the brief MUST carry: verification commands (exact, runnable), cleanup directives (worktree/scratch teardown), and a files-touched manifest requirement. A cheap executor on a gate-less brief is the worst quadrant.

**Intern rule (gate-less delegation):** exploratory, divergent, or conceptual dispatches (research sweeps, brainstorms, design options, synthesis) have no mechanical gate to put in the brief — so the coordinator's review IS the gate. Treat the return like an intern's draft: don't re-do the work, but spot-check it before adopting. Concretely: re-run 1-2 of its load-bearing probes/citations yourself, check one claimed source actually says what's claimed, run the completeness check (does every input appear in the output, are dropped items justified), and ask what the brief would have rewarded the agent for skipping. Scale the spot-check to stakes — a brainstorm needs a sniff test, a synthesis feeding a decision needs the citation check. Skipping this turns "delegate" into "launder": unverified subagent output adopted wholesale is the same failure as adopting cross-model critique without cosigning.

**Effort knob mechanics:** the Agent tool exposes only `model:`. Per-dispatch effort exists via (1) headless `claude -p --model opus --effort low` (verified working, CLI 2.1.175; background Bash + `--output-format json` for usage), or (2) `.claude/agents/*.md` frontmatter `effort:` (does NOT hot-register mid-session — usable only in later sessions). Codex/GPT cheap cosign via llmx `--subscription` is $0 — probe with `--dry-run --subscription` first; transport table in `~/.claude/cache/llmx-routing.json`.

**Agent-tool defaults can differ from the parent.** Inspect the role definition and applicable model overrides instead of inferring inheritance. Preserve bounded subtask scope and resource limits where the caller needs them. Earlier model-pin failures do not establish current Fable 5.1 execution or justify a universal delegation ban.

**External validity:** all four evals are regime-1 (clear mechanical verifiers — tsc, deterministic scripts, numeric oracles) and screening-grade (n=1/arm). Only within-eval contrasts are clean — cross-eval comparisons are confounded by task, brief density (briefs improve as the author learns, flattering later arms), and harness (codex carries MCP servers + sandbox; opus arms ran bare). Every cheap-lane verdict is conditional on the dispatch-time classification "fully-briefed + mechanically gated" being honest — nothing here licenses cheap lanes for judgment-shaped or incomplete-spec work. The greenfield→integration replication trigger from the morning run is SATISFIED (effort-integration, port shape); the standing revocation trigger replaces it.

**Reasoning escalation guard (calibration × effort):** the cheap-lane evals show *less* reasoning is fine when the verifier is in the brief. The inverse also holds outside regime-1: escalating effort on poorly calibrated models (GPT family until re-measured, DeepSeek V4) on paradox/impossibility or unsourced-fact tasks tends to produce more confident fabrication, not more abstention — see Selection trilemma. Effort buys depth only where calibration is already adequate (Opus, GLM for review).
