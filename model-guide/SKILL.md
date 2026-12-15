---
name: model-guide
description: "Choose model and effort: highest quality on $0 subscriptions (never ration to low/medium on hard/unattended work), cheapest passing tier on metered API, cross-lab review for consequential judgment, facts from tools. Roster (Opus 5.5, GPT-6.3 Astra, GPT-6.2 Sol, Gemini 4, Fable 5.2, Grok 4.7, DeepSeek/LithosAI, SubQ Savant/Snap). Flags: /llmx-guide."
user-invocable: true
argument-hint: '[task description or model name]'
effort: low
---

# Model Guide

Choose a model and effort from the principles below, then read the model's reference file for prompting and watch-items. Transport mechanics belong to `/llmx-guide` and the live mirror `llmx info`.

## Principles (full wording and evidence: [principles.md](references/principles.md))

1. **Subscription ($0): choose strictly by quality — never ration or downgrade to `low`/`medium` on hard, complex, or unattended work.** Use `high`/`xhigh` (or `max` for formal proofs, architecture, and deep audits); reserve `low`/`medium` strictly for fast bounded chat/scouts or trivial mechanical edits with a strict gate. Ignore low-quota warnings and never ration around remaining %; switch only on a hard limit (429 / exit 6). Claude runs on the subscription only; metered Anthropic API needs an explicit request.
2. **Metered API: use the cheapest frontier model and effort that passes the task's verifier.** The brief's verifier sets the tier, not how hard the task feels; a gate-less brief makes your review the gate ([Dispatch Economics](references/dispatch-economics.md)).
3. **Route only to the Pareto frontier: retire dominated models and migrate their callers.** A dominated id left in an allowlist gets picked by accident.
4. **Effort is a per-model dial tuned against the verifier. Never switch to a weaker model as a fix.** Effort names do not carry across models (Opus 5.5 at `low` collapses on research). Prefer tools and in-loop checks over extra thinking ([trilemma](references/selection-trilemma.md)).
5. **Cross-model review for consequential judgment; a model grading its own output is not review.** Run a second diverse pass and check every fact a reviewer asserts ([review pattern](references/cross-model-review.md)).
6. **Facts come from tools, not model recall.** Without a source, pick for calibration (willingness to abstain) over rank or size; require an execution receipt for computed numbers.
7. **Probe the live transport and read back the served model before trusting config.** Aliases and dry-runs prove configuration only; a self-report is not proof ([transport](references/transport.md)).
8. **Vendor benchmarks are claims. Check `~/Projects/evals/DECISIONS.md` before any bake-off.** A fresh n=1 probe must not overturn a settled eval. Treat CursorBench as contaminated.
9. **Route classifier niches by exact id.** Opus 5.5 re-routes most cyber work to Opus 4.8 and declines dual-use biology: send that work to `claude-opus-5` by exact id.
10. **Work the principal verifies (taste, voice, conviction) stays with the operator.** Models draft and critique; a model judge does not make taste verifiable.

## Roster (Pareto frontier, 2026-12-11; why each is on the frontier: [roster.md](references/roster.md))

**Newest picks:** `gpt-6.2-sol`, `gpt-6.3-astra`, `claude-opus-5-5` (OpenAI picks updated 2026-12-11). Gemini is back on the default menu since 2026-12-01 (operator: "gemini is on the default again if needed"): `gemini-4-neon` at `xhigh` via agy subscription quota (`lane --worker agy`, `llmx -p agy`) is the pick for generative basin escape, redesigns, deletion/simplification and breakthrough research (gemini.md); pair it with an Astra `max` adversarial check before merge, and keep Astra/Opus for agentic coding and terminal work. Claude tiers `claude-fable-5-2`, `claude-sonnet-5-5`, `claude-haiku-5-5` (2026-11-10). Pin an older id only when an eval or a classifier niche (principle 9) requires it.

| Model | Role | Transport |
|---|---|---|
| [claude-opus-5-5](references/models/claude-opus-5-5.md) | Default Claude: complex/unattended coding, review & research (`high`/`xhigh`), architecture (`max`); `medium` only for routine bounded edits (never pre-ration on `$0` sub; avoid `low` on research/unattended) | Subscription: `opus` alias, Agent tool, `llmx --subscription` |
| [claude-fable-5-2](references/models/claude-fable-5-2.md) | **Expensive: reserve for big designs and irreversible, important calls** (operator 2026-12-09); routine reviews, labeling and checks go to Astra or Gemini Neon. Named-edge lane: knowledge/table/workflow work, long agentic coding at `high`/`xhigh` (not `max`), orchestrator, and **low-token `--lean` packet reviews** (`-e high` routine brief/assumption checks, `-e xhigh` one-shot meta-systemic/seam/verifier audits over pre-grounded packets); vendor claims unmeasured locally | Subscription (`fable` alias, `llmx --subscription`, `llmx --subscription --lean`), Fable allowance |
| [claude-opus-5](references/models/claude-opus-5.md) | Cyber and dual-use biology work; lanes pinned to it | Subscription, exact id only |
| [claude-sonnet-5-5](references/models/claude-sonnet-5-5.md) | Cost tier: gated coding, no-gate mechanical work, injection-heavy input | Subscription: `sonnet` alias, Agent tool, `llmx --subscription` |
| claude-haiku-5-5 | Cheapest Claude: classification, routing, extraction, hook judges ($0.10/$0.50 under 100K prompt tokens, $0.50/$2.50 above; adaptive thinking, default `medium`) | Subscription: `haiku` alias, `llmx --subscription` |
| [gpt-6.3-astra](references/models/gpt-6.3-astra.md) | Default GPT. Use `high`/`xhigh`/`max` for complex/unattended coding, formal checks, and consequential audits; `medium` only for routine bounded edits/reviews; `low` for quick chat, extraction, and scouts. | Codex subscription or API |
| [gpt-6.2-sol](references/models/gpt-6.2-sol.md) | Metered bulk extraction at `low`, cost-sensitive reasoning with a verifier at `medium`, premise scout fallback at `high`. Keep a second reviewer for conceptual work. [Task costs](references/BENCHMARKS.md) | Codex subscription or API |
| [grok-4.7](references/models/grok-4-7.md) | Not a reviewer since 2026-10-30 (Markus: reviews run on Astra or Opus; Cursor subscription unverified). Was: opt-in read-only repo critique axis; Grok Build headless | cursor-agent `grok-4.7-<effort>[-fast]`; `grok` CLI; xAI API unverified |
| [gemini-4-carbon](references/models/gemini.md) | Default Gemini since 2026-11-11 (operator): the one Gemini call per critique (`arch`), never the sole reviewer; unmeasured here, Argon was a weak agentic coder | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| [gemini-4-neon](references/models/gemini.md) | Released 2026-11-18; the critique `arch` axis and `deep_review` profile since 2026-11-25 (operator: cheaper, equal on the paired run in gemini.md). $3/$15, no December rise | agy subscription (`llmx -p agy`, `lane --worker agy`); metered API (`-p google`) only on explicit request (operator 2026-12-14) |
| DeepSeek V4.1 Flash on LithosAI | Metered bulk and opencode `lane` work where price or wall time beats quality; facts from tools (V4 Pro calibrated badly) | `llmx -p lithosai -m deepseek-flash` (base, $0.15/$0.60) / `deepseek-flash-fast` ($0.25/$1.00) / `deepseek-flash-ultra` ($0.35/$1.40, 429s under concurrency) |
| [GLM-5.2](references/models/glm-5-2.md) | Opt-in review cosigner and epistemic guardrail; not an extractor | OpenRouter/zai metered, `--axes …,glm` |
| [kimi-k3](references/models/kimi-k3.md) | Opt-in long-horizon coding probe | `llmx -p kimi` metered; Kimi Code CLI |
| [SubQ Savant 1.4 / Snap 1.2](references/models/subq.md) | Ultra-long-context cached scout (`subq-savant-1.4`, 4M, $0.10/$0.01 cached/$0.50) & fast multimodal calibrated decision triage (`subq-snap-1.2`, 384K, $0.04/free); **no donor/PHI data without ZDR** (60d retention) | `llmx -p subq` (`subq-savant-1.4`); direct `POST /v1/systemone` (`subq-snap-1.2`); `SUBQ_API_KEY_METERED` |

Older / pinned only: `gemini-3.8-flash` (still llmx's default for `-p google`, vision and batch: pass `-m gemini-4-carbon`), `gemini-4-argon` (superseded by Carbon), `gemini-4-hydrogen` (fast everyday model, registered 2026-11-20, not routed), `gemini-3.1-pro-preview`, `gemini-3.5/3.1-flash-lite` (priced, not routed). llmx refuses `-p deepinfra` (retired 2026-10-26).

Retired 2026-09-25 (operator: allowlists hold the Pareto frontier only): every model not in this table; git history keeps their old guidance. Retired 2026-10-07 (operator: "outdated"): composer-2.5 and composer-2.5-fast; successor gpt-6.3-astra at `low` effort, with gpt-6.2-sol at `high` when Astra's plan limit binds. Retired 2026-11-10 (dominated: successor is cheaper or same price): `claude-fable-5-1` → `claude-fable-5-2`, `claude-sonnet-5` → `claude-sonnet-5-5`, `claude-haiku-4-5` → `claude-haiku-5-5`.

## Settled operator decisions

- Claude runs on the subscription only; the metered API requires an explicit request.
- Architecture, design and high-reasoning critique use Opus `max` plus GPT-6.3 Astra, with the current Astra version tracking the release. **Open:** whether Sonnet 5.5 changes that verdict is the operator's call ([details](references/models/claude-sonnet-5-5.md)).
- Allowlists hold the Pareto frontier only (2026-09-25). llmx refuses retired ids with the successor named.
- Gemini runs on the agy subscription; the metered API (`-p google`) needs an explicit request (operator 2026-12-14: "no more gemini agy on api ... subscription is back").
- DeepSeek runs on LithosAI only (2026-10-26); DeepInfra is retired.
- GLM-5.2 is an opt-in cosigner, not an extractor (2026-06-19).
- The interactive model is the operator's call: Opus 5.5 since 2026-11-10 (`/model`), Fable 5.1 before. Two token-conserving ways to tap Fable 5.2 without burning a full agent allowance: (1) **`--advisor fable`** during multi-turn Opus agent work (operator, 2026-11-30; Fable reads the conversation only when called; on a one-shot chat it reads as much as running Fable directly); (2) **`llmx chat --subscription --lean -m claude-fable-5-2 -e high|xhigh -f packet.md`** (operator, 2026-12-02) for one-shot **taste, epistemic judgment, and policy-ruling checks** on big designs or irreversible calls only (operator 2026-12-09: "fable is expensive"; routine checks go to Astra or Neon) (`-e high` interactively ~4 min; `-e xhigh` unattended only with `--timeout 1800`+) over pre-grounded packets — pair with **Gemini 4 Neon (`xhigh`)** for bold unification/breakthrough exploration and **Opus 5.5 (`high`/`xhigh`)** for technical/code correctness review (2026-12-03). `llmx` streams `claude-cli` NDJSON and saves recovered partial thinking/text to `~/.cache/llmx/timeout-claude-streams/` on timeout (`da6a835`). Flags and measured costs: llmx-guide.
- `opus-low` is licensed for briefed, gated execution only; research and synthesis run at `medium` or higher.

## References

- Per-model specs, prompting and watch-items: [references/models/](references/models/). Prompting guides: [Claude](references/PROMPTING_CLAUDE.md), [GPT](references/PROMPTING_GPT.md).
- Choosing an executor tier (the "Dispatch Economics" section other skills cite): [dispatch-economics.md](references/dispatch-economics.md). Cosigner defaults: [cosigner-defaults.md](references/cosigner-defaults.md).
- Verified lanes and llmx facts: [transport.md](references/transport.md).
- Scores: [BENCHMARKS.md](references/BENCHMARKS.md). System-card digests: [Fable 5.2](references/fable-5-2-system-card.md), [Opus 5.5](references/opus-5-5-system-card.md), [Opus 5](references/opus-5-system-card.md), [Sonnet 5](references/sonnet-5-system-card.md).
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
