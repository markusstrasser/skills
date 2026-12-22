# Grok 4.7 — metered xAI API

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L324-396.

## Grok 4.7

**Grok 4.7 (released 2026-09-21) is the current Grok.** [Launch page](https://x.ai/news/grok-4-7): same starting price and speed as 4.6 ($2 / $6 per million input / output tokens), plus a fast tier at twice the speed and twice the price. API id `grok-4.7`. The post does not restate context length; 500k (the prior Grok window) is the working assumption until docs.x.ai is re-read.

**Route:** `llmx chat -p xai -m grok-4.7 -e low|medium|high|xhigh`, billed to the metered xAI API. This is the only route. llmx refuses the effort-suffixed slugs (`grok-4.7-high` and similar) and the Cursor and Grok Build providers with exit 2. A 403 `API key is currently blocked` is a key-status problem: rotate or unblock the key.

**Role:** explicit requests only. It is not a review axis; reviews run on Astra or Opus.

**Vendor scores (launch page, xHigh vs peers — not an independent AA paste):**

| Benchmark | Grok 4.7 xHigh | Fable 5.1 Max |
|---|---:|---:|
| CursorBench 4.0 | 46.3% | 51.8% |
| DeepSWE v1.1 | 71.0% (high effort) | 70.0% |
| EEBench | 64.0% | 56.4% |
| AA Briefcase v1.1 | 1657 | 1678 |
| Terminal-Bench 4.0 | 38.0% | 57.9% |
| Harvey Legal Agent | 19.6% | 6.7% |
| HealthBench Professional | 56.7% | 62.1% |

Launch-page token prices in that same table: Grok $2/$6, Fable $10/$50. CursorBench stays contaminated-until-proven-otherwise. Calibration has no independent 4.7 measurement yet.

**Use less / never alone:**
1. **Unsourced facts / "should we even do this?"** — no independent 4.7 calibration read; tools + Opus/GLM for epistemic guardrails.
2. **Hard quantitative / CritPt physics**; use GPT-6.3 Astra at high effort.
3. **Sole architecture judge** — still Opus `max` + GPT cross-lab.
4. **Contexts >500k** — API window is 500k; Opus/GPT are 1M-class.
5. **CursorBench scores** — Cursor blog: training contamination; excluded from their table.
