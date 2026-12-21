# Source notes

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L421-435.

## Source Notes

Primary sources consulted for this update:
- Anthropic Opus 5.6 and Sonnet 5.6 (read 2026-12-21): [announcement](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6), [system card](https://www.anthropic.com/document/claude-opus-5-6-sonnet-5-6-system-card) (276-page PDF, sha256 `50da45ba20630f31cea1fb4860826e09deb7573fe7503f0b6537f0a16b38ec49`), [Opus migration](https://platform.claude.com/docs/en/models/opus-5-6/migration-guide), [Sonnet changes](https://platform.claude.com/docs/en/models/sonnet-5-6/whats-new-sonnet-5-6), [effort](https://platform.claude.com/docs/en/build-with-claude/effort), [refusal categories](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/reference/categories), [Claude Code fallback table](https://code.claude.com/docs/en/model-config#automatic-model-fallback)
- Anthropic: `https://www.anthropic.com/news/claude-opus-5`
- Anthropic Opus 5.5 (read 2026-09-22): `https://www.anthropic.com/claude-opus-5-5`; system card `https://anthropic.com/claude-opus-5-5-system-card` (230-page PDF)
- GPT-6.3 Astra (2026-12-11). [Model](https://developers.openai.com/api/docs/models/gpt-6.3-astra), [pricing](https://developers.openai.com/api/docs/pricing), [migration](https://developers.openai.com/api/docs/guides/latest-model), [independent effort comparison](https://artificialanalysis.ai/providers/openai/).
- GPT-6.2 launch and API migration (read 2026-11-18): [OpenAI announcement](https://openai.com/index/introducing-gpt-6-2-astra-sol/), [Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra), [Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol), [API migration](https://developers.openai.com/api/docs/guides/latest-model).
- OpenAI GPT-6 Sol/Luna (read 2026-09-25): `https://openai.com/index/introducing-gpt-6-sol-and-luna/`, model pages on developers.openai.com
- OpenAI GPT-6.1 Sol model page (read 2026-10-09): `https://developers.openai.com/api/docs/models/gpt-6.1-sol` — $2/$10, cached $0.10, 1.05M ctx, 128K out, effort low…max (no none/minimal), Chat Completions without tools; Codex CLI ≥0.162 for subscription
- Independent benchmarks: artificialanalysis.ai (2026-06-11) with instrument-validity reads of AA-Omniscience/IFBench/GDPval/τ² — `agent-infra/research/2026-06-11-aa-benchmark-instrument-validity.md`
- Calibration + reasoning-budget anecdote: Oliver Shrimpton, "Bigger models are not the way" (2026-06-18) — AA-Omniscience hallucination rates for GLM-5.2/DeepSeek V4 Pro; impossible-asyncio n=1 probe on OpenRouter
- Agent-tool routing-bug finding: arc-agi session 41f9b649, 2026-07-12 (fable ×5/5 self-reports; opus ×1 fresh probe, agent `a8afa4bad056a6f61`)
