# Roster: full table with why each model is on the frontier

<!-- moved-from model-guide/SKILL.md L26-46 2026-10-26 -->
## Roster with frontier rationale (moved verbatim from SKILL.md)

> Moved verbatim from model-guide/SKILL.md (2026-10-26, context-cost reduction; SKILL.md keeps a one-line rule for each actionable item).

## Roster (Pareto frontier, 2026-12-21)

Current picks include `claude-opus-5-6`, `claude-sonnet-5-6`, `gpt-6.2-sol`, `gpt-6.3-astra`, `gemini-4-neon` and `gemini-4-carbon`. See [closed-book factual Q&A](BENCHMARKS.md#closed-book-factual-qa) for the accuracy tradeoff.

| Model | Role | Why it is on the frontier | Transport |
|---|---|---|---|
| [claude-opus-5-6](models/claude-opus-5-6.md) | Default Claude: complex/unattended coding, review & research (`high`/`xhigh`), architecture (`max`), untrusted tool output; `medium` only for routine bounded edits (never pre-ration on `$0` sub) | Opus 5.5's price. AA Intelligence Index 65, the highest in the card's table (AA-run); FrontierCode 57.6 (Cognition-run) at about a fifth of Fable 5.2's cost per task. Behind Opus 5.5 on GDPval-AA and AA-Briefcase (AA-run) | Subscription: `opus` alias, Agent tool, `llmx --subscription` |
| [claude-opus-5-5](models/claude-opus-5-5.md) | Work Opus 5.6 refuses as `cryptanalysis` or `frontier_llm` | Narrower classifiers than 5.6; newest Opus on agy; leads 5.6 on GDPval-AA, AA-Briefcase and PhysicianBench | Subscription, exact id only; agy |
| [claude-fable-5-2](models/claude-fable-5-2.md) | Named-edge lane: knowledge/table/workflow work, orchestrator, `--lean` packet reviews. **Role under review** since Opus 5.6 | Still ahead of Opus 5.6 on GDPval-AA (1833 vs 1766) and AA-Briefcase (1776 vs 1758), both AA-run; OfficeQA 83.4, not reported for 5.6. Now behind it on RLI, AutomationBench and FrontierCode | Subscription (`fable` alias, `llmx --subscription`) |
| [claude-opus-5](models/claude-opus-5.md) | Biology and genetics that the newer classifiers stop; lanes pinned to it | The vendor's fallback target for biology from Opus 5.5, Opus 5.6 and Fable 5.2 | Subscription, exact id only |
| [claude-sonnet-5-6](models/claude-sonnet-5-6.md) | Cost tier: gated coding, no-gate mechanical work, high-volume checks | Half Opus 5.6's price; AA Intelligence Index 59 against Opus 5.5's 55 (AA-run); FrontierCode 52.1 at $1.61 per task (Cognition-run) | Subscription: `sonnet` alias, `llmx --subscription` |
| claude-haiku-5-5 | Cheapest Claude: classification, routing, extraction, hook judges | $0.10/$0.50 under 100K prompt tokens (10× below Haiku 4.5), 1M context; most robust to new coding attacks on the bare API (5.6 card §5.2.2.4) | Subscription: `haiku` alias, `llmx --subscription` |
| [gpt-6.3-astra](models/gpt-6.3-astra.md) | Default GPT. Use `high`/`xhigh`/`max` for complex/unattended coding, formal checks and consequential audits; `medium` only for routine bounded edits/reviews; `low` for short chat and scouts | OpenAI's flagship for demanding coding and reasoning. Standard API costs $8/$40 per million tokens | API or codex-cli subscription (`llmx --subscription`, `codex exec`) |
| [gpt-6.2-sol](models/gpt-6.2-sol.md) | Metered bulk work at low, verified reasoning at medium and scout fallback at high | Standard API costs $2/$10 per million tokens | Codex subscription + API |
| [grok-4.7](models/grok-4-7.md) | Opt-in read-only repo critique axis; Grok Build headless | Separate lab with workspace access; cost and speed edge | cursor-agent `grok-4.7-<effort>[-fast]`; `grok` CLI; xAI API unverified |
| [gemini-4-carbon](models/gemini.md) | Closed-book factual questions at `high` when a wrong answer costs more than an omission | Fewest outright errors in the supplied AA-Omniscience snapshot | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| [gemini-4-neon](models/gemini.md) | Redesign and exploration at `xhigh`. The `arch` critique axis uses `deep_review` at `high` alongside other reviewers | Strong factual recall with few outright errors at `xhigh`. Verify the scope of repository claims independently | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| [gemini-4-hydrogen](models/gemini.md) | Registered and priced, not routed: Google's fast everyday Gemini (2026-11-12) | $1.50/$7.50 with a free tier | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| DeepSeek V4.1 Flash on LithosAI | Metered bulk and opencode `lane` work where price or wall time beats quality | Cheapest metered reasoning lane; same weights at three speeds (measured 2026-10-24, effort high: base 92 t/s, fast 123, ultra 288). Calibration unread for V4.1 Flash; DeepSeek V4 Pro abstained on only ~6% of misses (BENCHMARKS.md), so facts come from tools | `llmx -p lithosai -m deepseek-flash` / `-fast` / `-ultra` ($0.15/$0.60, $0.25/$1.00, $0.35/$1.40 early-access); opencode lanes |
| [GLM-5.2](models/glm-5-2.md) | Opt-in review cosigner and epistemic guardrail; not an extractor | Separate training lab; 72% non-hallucination in the June 2026 snapshot | OpenRouter/zai metered, `--axes …,glm` |
| [kimi-k3](models/kimi-k3.md) | Opt-in long-horizon coding probe | Open-weight model from a separate lab; cache-cheap repeated context | `llmx -p kimi` metered; Kimi Code CLI |

Older / pinned only: `gemini-3.8-flash` (cheap diverse reviewer; still llmx's `-p google`, vision and batch default), `gemini-3.1-pro-preview` (explicit `-m` one-offs), `gemini-3.5/3.1-flash-lite` (priced, not routed). DeepInfra retired 2026-10-26 (operator: "no more deepinfra ... lithos is the goat").

Retired 2026-09-25 (operator: allowlists hold the Pareto frontier only): every model not in this table; git history keeps their old guidance. Retired 2026-10-07 (operator: "outdated"): composer-2.5 and composer-2.5-fast; successor gpt-6.3-astra at `low` effort, with gpt-6.2-sol at `high` when Astra's plan limit binds. Retired 2026-11-10 (dominated): `claude-fable-5-1`, `claude-sonnet-5`, `claude-haiku-4-5` → their 5.2/5.5 successors. Retired 2026-12-15 (operator: unused): SubQ (`subq-savant-1.4`, `subq-snap-1.2`).
