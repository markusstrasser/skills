# Selection trilemma — capability × calibration × efficiency

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L86-102.

## Selection trilemma (capability × calibration × efficiency)

A model can answer more questions correctly and still give more wrong answers if it guesses more often. Choose according to the cost of an error, the cost of an omission and the time needed to verify the result.

| Axis | What it measures | Routing mistake |
|---|---|---|
| **Capability** | Closed-set benchmark scores, index composites | Picking the #1 index model for every task |
| **Calibration** | How well confidence predicts correctness. AA-Omniscience instead reports how often misses are partial answers or non-attempts | Assuming a high non-hallucination rate guarantees reliable code review |
| **Efficiency** | Tokens, latency, $ to a verified outcome | Escalating reasoning effort on a poorly calibrated model |

**Closed-book recall.** Use the [AA-Omniscience v1.1 table](BENCHMARKS.md#closed-book-factual-qa) for the exact effort settings. Carbon minimizes wrong answers in this snapshot. Neon gains a little coverage. Fable leads on correct answers. An invitation to decline a trivia question tests a different behavior from checking whether a benchmark actually exercised every stage.

**Repository work.** Keep Neon for ambitious redesigns and Opus or Astra for code review. For every model, trace the active caller, distinguish measured from projected results, and check what was omitted or reused. Preserve attribution when repeating another agent's finding until independently verified. [Local examples](BENCHMARKS.md#repository-claims) establish that both Neon and Opus overclaimed. Their relative frequency is unknown.

**Fable 5.2 card (2026-11-09; Anthropic's own run on the public split):** Mythos 5.2 (the Fable 5.2 weights) scores net 0.72 (correct minus incorrect), "ahead of all previous models", and is the least likely to state an incorrect answer (§6.5.5.1). The per-model breakdown is only in a figure, so no abstention rate is recorded here. The same card reports internal users seeing confident claims the code did not support (§2.3.3); keep facts tool-sourced.

**Reasoning budget is not monotonic.** On badly calibrated models, more reasoning often buys longer confident wrong answers, not better ones. Anecdotal corroboration (Shrimpton 2026-06-18, n=1, high effort, temp 1): an impossible asyncio event-loop spec — DeepSeek V4 Pro ~7.7k reasoning tokens, 3m52s, full wrong implementation; GLM-5.2 ~800 tokens, 12s, correctly flagged the paradox. Don't throw `xhigh`/`max` at poorly calibrated GPT or DeepSeek for epistemic guardrails; use Opus, GLM (opt-in), or deterministic impossibility checks.

**Consumer rule:** match model to the axis that matters for the task — capability for gated mechanical work with a verifier; calibration for unsourced facts, paradox detection, and "should we even do this?"; efficiency for throughput. Never select on size or index rank alone.
