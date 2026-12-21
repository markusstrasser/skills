# Claude Sonnet 5.5: exact-id lane

Cost tier from 2026-11-10 to 2026-12-21, when [Sonnet 5.6](claude-sonnet-5-6.md) replaced it at the same price. The `sonnet` alias no longer reaches it. Earlier versions of this file are in git.

**Why `claude-sonnet-5-5` stays available:**

- **It is where Sonnet 5.6's refusals go** for biology and cryptanalysis (Claude Code's fallback table). For biology, prefer `claude-opus-5`, which is stronger and also has an agent definition (`opus-5-exact`).
- **It is the newest Sonnet on Antigravity** (`agy models`, 2026-12-21).

**Specs:** `claude-sonnet-5-5`, released 2026-09-28. $2/$10 per MTok, cache reads $0.10, 1M context, 128K output (300K on the Batch API). API default effort `high`. `thinking: {"type": "between_tools"}` turns off up-front thinking at `high` or below.

**Do not pick it for injection-heavy input any more.** That role rested on 3.0% attack success against Opus 5.5's 54.6%, which mostly measured the models that answered after a fallback ([digest](../opus-sonnet-5-6-system-card.md)). In the newer test it is weaker than Opus 5.6 on coding, tool use and new browser attacks.

No local measurement of Sonnet 5.5 was recorded.
