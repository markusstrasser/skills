# llmx cosigner / dispatch defaults

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L119-123, L125, L163.

## llmx Cosigner / Dispatch Defaults (judgment — transport in mirror)

- **Architecture critique.** `deep_review` uses `gemini-4-neon` at `high` alongside the GPT axes. Opus 5.6 `max` covers the Claude axis (since 2026-12-21). If a classifier stops it, use the [refusal map](../SKILL.md#when-a-claude-classifier-refuses). [Gemini measurements](models/gemini.md) cover the short-packet comparison. Verify findings independently.
- **Cheap classification / mechanical audits:** `gpt-6.2-sol` at `low` on the Codex subscription. The mechanical repo scout uses `gpt-6.3-astra` at `low`.
- **GPT-6.3 Astra default effort:** use `high` (or `xhigh`/`max`) for complex/unattended coding, formal checks, and consequential audits; `medium` only for routine bounded edits/reviews; `low` for quick chat and scouts (never pre-ration on the `$0` Codex subscription). Preserve explicit overrides. `none`/`minimal` map to `low`. Suite supports `max`; on metered API reasoning bills as output.

- **Grok 4.7 is the current Grok (released 2026-09-21).** Cursor CLI grammar for 4.7 is `grok-4.7-{low,medium,high,xhigh}[-fast]` — **no `cursor-` prefix**, verified live 2026-09-23; The opt-in critique `grok` axis pins `grok-4.7-high` and fails closed on registry or unrevealed repo-canary drift. Bare `grok-4.7` (no effort suffix) is the xAI / Grok Build id, not a Cursor slug.

- For [closed-book recall](BENCHMARKS.md#closed-book-factual-qa), the Neon result is for `xhigh`. It gives no error rate for the `high` review profile.
- GLM-5.2 opt-in cosigner bullet: [models/glm-5-2.md](models/glm-5-2.md). Gemini registration, Flash-Lite and 3.1-pro bullets: [models/gemini.md](models/gemini.md). `llmx vision` bullet: [transport.md](transport.md).
- For factual review, check each consequential claim against the primary source or a reproducible run. Agreement between reviewers can reflect a shared assumption.
