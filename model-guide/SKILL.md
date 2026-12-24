---
name: model-guide
description: "Choose model and effort: highest quality on $0 subscriptions (never ration to low/medium on hard/unattended work), cheapest passing tier on metered API, cross-lab review for consequential judgment, facts from tools. Roster (Opus 5.6, GPT-6.3 Astra, GPT-6.2 Sol, Gemini 4, Fable 5.2, Grok 4.7, DeepSeek/LithosAI). Flags: /llmx-guide."
user-invocable: true
argument-hint: '[task description or model name]'
---

# Model Guide

Choose a model and effort from the principles below, then read the model's reference file for prompting and watch-items. Transport mechanics belong to `/llmx-guide` and the live mirror `llmx info`.

## Principles (full wording and evidence: [principles.md](references/principles.md))

1. **Subscription ($0): choose strictly by quality — never ration or downgrade to `low`/`medium` on hard, complex, or unattended work.** Use `high`/`xhigh` (or `max` for formal proofs, architecture, and deep audits); reserve `low`/`medium` strictly for fast bounded chat/scouts or trivial mechanical edits with a strict gate. Ignore low-quota warnings and never ration around remaining %; switch only on a hard limit (429 / exit 6). Claude runs on the subscription only; metered Anthropic API needs an explicit request.
2. **Metered API: use the cheapest frontier model and effort that passes the task's verifier.** The brief's verifier sets the tier, not how hard the task feels; a gate-less brief makes your review the gate ([Dispatch Economics](references/dispatch-economics.md)).
3. **Route only to the Pareto frontier: retire dominated models and migrate their callers.** A dominated id left in an allowlist gets picked by accident.
4. **Effort is a per-model dial tuned against the verifier. Never switch to a weaker model as a fix.** Effort names do not carry across models: Opus 5.5 collapses on research at `low`, and Opus 5.6 does not in the vendor's runs. Prefer tools and in-loop checks over extra thinking ([trilemma](references/selection-trilemma.md)).
5. **Cross-model review for consequential judgment; a model grading its own output is not review.** Run a second diverse pass and check every fact a reviewer asserts ([review pattern](references/cross-model-review.md)).
6. **Check facts at the source.** For [closed-book factual questions](references/BENCHMARKS.md#closed-book-factual-qa), favor Carbon `high` to minimize wrong answers, Neon `xhigh` for slightly more correct answers, or Fable 5.2 `max` for the most correct answers within its budget limits. For [repository claims](references/BENCHMARKS.md#repository-claims), trace the caller and require a run record for computed numbers. Check what was timed, what was reused and which results were independently reproduced.
7. **Probe the live transport and read back the served model before trusting config.** Aliases and dry-runs prove configuration only; a self-report is not proof ([transport](references/transport.md)).
8. **Vendor benchmarks are claims. Check `~/Projects/evals/DECISIONS.md` before any bake-off.** A fresh n=1 probe must not overturn a settled eval. Treat CursorBench as contaminated.
9. **When a safety classifier refuses, change the model by category, by exact id.** Biology goes to `claude-opus-5`; cryptography and LLM pretraining go to `claude-opus-5-5` ([map](#when-a-claude-classifier-refuses)).
10. **Work the principal verifies (taste, voice, conviction) stays with the operator.** Models draft and critique; a model judge does not make taste verifiable.

## When a Claude classifier refuses

Do not resend the packet to the same model. For benign work, change the model by category, by exact id. With `switchModelsOnFlag: false` (our settings), `claude -p` ends in the refusal and an Agent-tool subagent fails. A headless call that loads no user settings can switch to an older model and answer from it, so read the served model.

| Category | Rerun on | Notes |
|---|---|---|
| `bio` | `claude-opus-5` (Agent tool: `opus-5-exact`) | Opus 5.5, Opus 5.6 and Sonnet 5.6 all have this classifier, and it has flagged benign human genetics. The `sonnet` alias is no longer a way around it |
| `cryptanalysis` (cryptography, number theory, complexity) | `claude-opus-5-5` | Its own cryptanalysis classifier is narrower |
| `frontier_llm` (pretraining, architectures, optimizers, accelerator kernels) | `claude-opus-5-5`; for a kernel it also refuses, `claude-opus-5` | The pretraining block covers Opus 5.6 only |
| `cyber` | `claude -p --model claude-opus-4-8` | Claude Code's own fallback target; answered a live probe 2026-12-21. llmx refuses that id as retired and points to a newer Opus with the same cyber policy. Opus 5 has a cyber classifier too |
| `reasoning_extraction` | same model, changed prompt | Remove the request to write out its reasoning |
| `general_harms` | nothing | Do not reword it to get through |

Targets follow [Claude Code's fallback table](https://code.claude.com/docs/en/model-config#automatic-model-fallback). Antigravity serves only Opus 5.5 and Sonnet 5.5 (`agy models`, 2026-12-21).

## Roster (Pareto frontier, 2026-12-21; why each is on the frontier: [roster.md](references/roster.md))

**Newest picks:** `claude-opus-5-6` and `claude-sonnet-5-6` (2026-12-21, no local measurement yet), `gpt-6.2-sol` and `gpt-6.3-astra` (2026-12-11). Gemini is back on the default menu since 2026-12-01 (operator: "gemini is on the default again if needed"): `gemini-4-neon` at `xhigh` via agy subscription quota (`lane --worker agy`, `llmx -p agy`) is the pick for generative basin escape, redesigns, deletion/simplification and breakthrough research (gemini.md); pair it with an Astra `max` adversarial check before merge, and keep Astra/Opus for agentic coding and terminal work. Other Claude tiers: `claude-fable-5-2`, `claude-haiku-5-5` (2026-11-10). Pin an older id only when an eval or a classifier niche (principle 9) requires it.

| Model | Role | Transport |
|---|---|---|
| [claude-opus-5-6](references/models/claude-opus-5-6.md) | Default Claude: complex/unattended coding, review & research (`high`/`xhigh`), architecture (`max`), untrusted tool output; `medium` only for routine bounded edits (never pre-ration on `$0` sub) | Subscription: `opus` alias, Agent tool, `llmx --subscription` |
| [claude-opus-5-5](references/models/claude-opus-5-5.md) | Work Opus 5.6 refuses as `cryptanalysis` or `frontier_llm`; newest Opus on agy | Subscription, exact id only; agy |
| [claude-fable-5-2](references/models/claude-fable-5-2.md) | **Expensive: reserve for big designs and irreversible, important calls** (operator 2026-12-09); routine reviews, labeling and checks go to Astra or Gemini Neon. Named-edge lane: knowledge/table/workflow work, long agentic coding at `high`/`xhigh` (not `max`), orchestrator, and **low-token `--lean` packet reviews** (`-e high` routine brief/assumption checks, `-e xhigh` one-shot meta-systemic/seam/verifier audits over pre-grounded packets); vendor claims unmeasured locally | Subscription (`fable` alias, `llmx --subscription`, `llmx --subscription --lean`), Fable allowance |
| [claude-opus-5](references/models/claude-opus-5.md) | Biology and genetics that the newer classifiers stop; lanes pinned to it | Subscription, exact id only (Agent tool: `opus-5-exact`) |
| [claude-sonnet-5-6](references/models/claude-sonnet-5-6.md) | Cost tier: gated coding, no-gate mechanical work, high-volume checks (`high`/`xhigh`; it gains more from effort than Opus 5.6). [Sonnet 5.5](references/models/claude-sonnet-5-5.md) stays by exact id | Subscription: `sonnet` alias, Agent tool, `llmx --subscription` |
| claude-haiku-5-5 | Cheapest Claude: classification, routing, extraction, hook judges ($0.10/$0.50 under 100K prompt tokens, $0.50/$2.50 above; adaptive thinking, default `medium`) | Subscription: `haiku` alias, `llmx --subscription` |
| [gpt-6.3-astra](references/models/gpt-6.3-astra.md) | Default GPT. Use `high`/`xhigh`/`max` for complex/unattended coding, formal checks, and consequential audits; `medium` only for routine bounded edits/reviews; `low` for quick chat, extraction, and scouts. | Codex subscription or API |
| [gpt-6.2-sol](references/models/gpt-6.2-sol.md) | Metered bulk extraction at `low`, cost-sensitive reasoning with a verifier at `medium`, premise scout fallback at `high`. Keep a second reviewer for conceptual work. [Task costs](references/BENCHMARKS.md) | Codex subscription or API |
| [grok-4.7](references/models/grok-4-7.md) | Explicit xAI requests only; not a reviewer (reviews run on Astra or Opus) | Separate lab; $2/$6 per million tokens, 500K context | Metered xAI API: `llmx chat -p xai -m grok-4.7` |
| [gemini-4-carbon](references/models/gemini.md) | Closed-book factual questions at `high` when a wrong answer costs more than an omission | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| [gemini-4-neon](references/models/gemini.md) | Redesign and exploration at `xhigh`. The `arch` critique axis uses `deep_review` at `high` alongside other reviewers. Take completion and approvals from logs and real user turns, never from its text ([why](references/BENCHMARKS.md#working-style-neon-and-opus)) | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| DeepSeek V4.1 Flash on LithosAI | Metered bulk and opencode `lane` work where price or wall time beats quality; facts from tools (V4 Pro calibrated badly) | `llmx -p lithosai -m deepseek-flash` (base, $0.15/$0.60) / `deepseek-flash-fast` ($0.25/$1.00) / `deepseek-flash-ultra` ($0.35/$1.40, 429s under concurrency) |
| [GLM-5.2](references/models/glm-5-2.md) | Opt-in review cosigner and epistemic guardrail; not an extractor | OpenRouter/zai metered, `--axes …,glm` |
| [kimi-k3](references/models/kimi-k3.md) | Opt-in long-horizon coding probe | `llmx -p kimi` metered; Kimi Code CLI |

Older / pinned only: `gemini-3.8-flash` (still llmx's default for `-p google`, vision and batch: pass `-m gemini-4-carbon`), `gemini-4-argon` (superseded by Carbon), `gemini-4-hydrogen` (fast everyday model, registered 2026-11-20, not routed), `gemini-3.1-pro-preview`, `gemini-3.5/3.1-flash-lite` (priced, not routed). llmx refuses `-p deepinfra` (retired 2026-10-26).

Retired 2026-09-25 (operator: allowlists hold the Pareto frontier only): every model not in this table; git history keeps their old guidance. Retired 2026-10-07 (operator: "outdated"): composer-2.5 and composer-2.5-fast; successor gpt-6.3-astra at `low` effort, with gpt-6.2-sol at `high` when Astra's plan limit binds. Retired 2026-11-10 (dominated: successor is cheaper or same price): `claude-fable-5-1` → `claude-fable-5-2`, `claude-sonnet-5` → `claude-sonnet-5-5`, `claude-haiku-4-5` → `claude-haiku-5-5`. Kept by exact id on 2026-12-21, not retired: `claude-opus-5-5`, `claude-sonnet-5-5` (refusal targets). Retired 2026-12-15 (operator: unused): SubQ (`subq-savant-1.4`, `subq-snap-1.2`).

## Settled operator decisions

- Claude runs on the subscription only; the metered API requires an explicit request.
- Architecture, design and high-reasoning critique use Opus `max` plus GPT-6.3 Astra, with the current Astra version tracking the release. **Open:** whether Sonnet 5.6 changes "never Sonnet for architecture" is the operator's call. Artificial Analysis scores it 59, above Opus 5.5 (55) and below Opus 5.6 (65) ([details](references/models/claude-sonnet-5-6.md)).
- Allowlists hold the Pareto frontier only (2026-09-25). llmx refuses retired ids with the successor named.
- Gemini runs on the agy subscription; the metered API (`-p google`) needs an explicit request (operator 2026-12-14: "no more gemini agy on api ... subscription is back").
- DeepSeek runs on LithosAI only (2026-10-26); DeepInfra is retired.
- GLM-5.2 is an opt-in cosigner, not an extractor (2026-06-19).
- The interactive model is the operator's call: Opus 5.6 since 2026-12-21 (`/model`), Opus 5.5 from 2026-11-10, Fable 5.1 before. Two token-conserving ways to tap Fable 5.2 without burning a full agent allowance: (1) **`--advisor fable`** during multi-turn Opus agent work (operator, 2026-11-30; Fable reads the conversation only when called; on a one-shot chat it reads as much as running Fable directly); (2) **`llmx chat --subscription --lean -m claude-fable-5-2 -e high|xhigh -f packet.md`** (operator, 2026-12-02) for one-shot **taste, epistemic judgment, and policy-ruling checks** on big designs or irreversible calls only (operator 2026-12-09: "fable is expensive"; routine checks go to Astra or Neon) (`-e high` interactively ~4 min; `-e xhigh` unattended only with `--timeout 1800`+) over pre-grounded packets — pair with **Gemini 4 Neon (`xhigh`)** for bold unification/breakthrough exploration and **Opus (`high`/`xhigh`)** for technical/code correctness review (2026-12-03, set on Opus 5.5). `llmx` streams `claude-cli` NDJSON and saves recovered partial thinking/text to `~/.cache/llmx/timeout-claude-streams/` on timeout (`da6a835`). Flags and measured costs: llmx-guide.
- **Open: Neon as the agent you talk to in long-running work.** Cognition measured fewer repeated instructions and scope complaints with Neon than with Opus 5.5. Local messages show no detectable difference, and nobody has compared Neon with Opus 5.6 ([evidence](references/BENCHMARKS.md#working-style-neon-and-opus)). Routes stay as they are: Neon for redesign and bottlenecks, Opus or Astra to implement and verify.
- **Open: Fable 5.2's role.** Opus 5.6 now leads Fable on most of its named edges at half the token price, in vendor and third-party runs; Fable keeps the two Artificial Analysis knowledge-work tests ([evidence](references/models/claude-opus-5-6.md#role)). The Fable rules above stand until the operator changes them.
- `opus-low` is licensed for briefed, gated execution only; research and synthesis run at `medium` or higher. **Open:** the reason was Opus 5.5's collapse at `low`, which Opus 5.6 does not show in vendor runs ([evidence](references/dispatch-economics.md#opus-low-on-opus-56)). Widening the licence is the operator's call.

## References

- Per-model specs, prompting and watch-items: [references/models/](references/models/). Prompting guides: [Claude](references/PROMPTING_CLAUDE.md), [GPT](references/PROMPTING_GPT.md).
- Choosing an executor tier (the "Dispatch Economics" section other skills cite): [dispatch-economics.md](references/dispatch-economics.md). Cosigner defaults: [cosigner-defaults.md](references/cosigner-defaults.md).
- Verified lanes and llmx facts: [transport.md](references/transport.md).
- Scores: [BENCHMARKS.md](references/BENCHMARKS.md). System-card digests: [Opus 5.6 and Sonnet 5.6](references/opus-sonnet-5-6-system-card.md), [Fable 5.2](references/fable-5-2-system-card.md), [Opus 5.5](references/opus-5-5-system-card.md), [Opus 5](references/opus-5-system-card.md), [Sonnet 5](references/sonnet-5-system-card.md).
- Several models as rival designers over days (casting by layer, a boundary judge, fair timing, quotas): [multi-designer-bakeoff.md](references/multi-designer-bakeoff.md).
- Checks after output: [validation-checklists.md](references/validation-checklists.md). Sources: [source-notes.md](references/source-notes.md). History: [CHANGELOG](references/CHANGELOG.md).

## When to Update This Skill

When a model is released or a system card is materially revised (full wording: end of [CHANGELOG.md](references/CHANGELOG.md)):
1. Read the model card and the platform models overview (it lists every current tier, so it catches sibling releases); update `references/models/<slug>.md`, `references/BENCHMARKS.md` and the prompting guide.
2. Update the roster row here and in [roster.md](references/roster.md); register the id in llmx (`llmx info` must show it).
3. Prune dominated ids from llmx allowlists and the roster and migrate every caller; inventory first (`rg -c`, then page through all matches).
4. Update [transport.md](references/transport.md) when a lane starts or stops serving its claimed model; re-probe, don't assume.
5. Add a dated entry to [CHANGELOG.md](references/CHANGELOG.md). Change principles only when evidence changes.

To log a defect or point of friction: `~/Projects/skills/hooks/append-skill-memento.sh model-guide '<one-line issue>'`.

## Known Issues

For matching failures, read [incident history](references/known-issues.md). The memento helper appends there.
