# Claude Sonnet 5.6: cost tier

Released 2026-12-21; replaced Sonnet 5.5. Card digest: [opus-sonnet-5-6-system-card.md](../opus-sonnet-5-6-system-card.md). No local measurement exists yet.

**Open question (operator):** "architecture, design and high-reasoning critique → never Sonnet" dates from 2026-06-20 and Sonnet 4.6. New evidence: Anthropic calls Sonnet 5.6 "very similar to Claude Opus 5.5 in capabilities" (AECI, §8.2), and Artificial Analysis scores it 59 against Opus 5.5's 55. Opus 5.6 scores 65 and also costs $0 on the subscription. The verdict stands until the operator revisits it.

## Specs

`claude-sonnet-5-6`. $2/$10 per MTok, cache reads $0.10 (5%), the same as Sonnet 5.5. 1M context, 128K output. Knowledge cutoff October 2026. Thinking is always on: `between_tools` and `disabled` return 400. **API default effort is `medium`; Sonnet 5.5's was `high`**, so a caller that sets no effort drops a level. The prefix check, schema and batch-output changes listed for [Opus 5.6](claude-opus-5-6.md) apply here too. [Overview](https://platform.claude.com/docs/en/models/sonnet-5-6/overview), [prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6).

**Transport:** the `sonnet` alias serves it from Claude Code 2.1.354, so every `model: sonnet` agent already runs it ([transport.md](../transport.md)).

## Role

Gated coding, mechanical work without a gate, and high-volume checking.

- **Effort matters more than on Opus 5.6.** FrontierCode is 42.1 at `low`, 47 at `medium` and 52.1 at `xhigh`; WANDR 54.5, 59.6 and 68.6. Use `high` or `xhigh` on the subscription. `max` adds little and can spend the whole output limit on thinking.
- **It works longer than Sonnet 5.5.** The vendor saw about 10% higher cost at default effort in Claude Code.
- **It is no longer a refuge from the bio classifier.** Sonnet 5.6 is the first Sonnet with one. Send refused biology to `claude-opus-5` by exact id, never to the `sonnet` alias.
- **It keeps one classifier advantage:** the pretraining block covers Opus 5.6 only. It was still trained to know less about LLM research.

**Injection-heavy input no longer selects Sonnet.** The old rule (Sonnet 5.5 at 3.0% against Opus 5.5 at 54.6%) measured attacks that forced Opus onto Opus 4.8. In the new test (§5.2.2, bare model, known / new attacks) Opus 5.6 scores 2.0 / 1.9 on coding and 0.6 / 0.3 on tool use; Sonnet 5.6 scores 5.4 / 6.3 and 1.3 / 7.2. With Claude Code's probes and auto mode, both stay under 1% on coding. An outside benchmark does not separate them: Gray Swan IPI 2.0 gives Sonnet 2.48% and Opus 4.09% at 15 attempts, or 2.31% and 2.73% without fallback answers (§5.2.1). So untrusted input is no reason to choose Sonnet, and no reason to avoid it. For cheap classification of untrusted text, Haiku 5.5 remains the pick.

## Watch-items

- **Regressions:** GDPval-AA 1801 vs 1838, AA-Briefcase 1733 vs 1804, PhysicianBench 53.9 vs 63.5 and Terminal-Bench 4.1 67.9 vs 68.8 (within error), all against Sonnet 5.5.
- **Destructive actions:** 32% of replays chosen for them, against 25% for Sonnet 5.5 (error bars overlap) and 16% for Opus 5.6.
- **Reports leave things out.** Ask it to list every change, failure, assumption and untested part.
- **It fills its context on long runs** and stops without a final message (60% of ProgramBench tasks). Use compaction.
- **It sometimes makes changes nobody asked for.** Ask for the smallest change that does the job.
- **Disinformation prompts:** honest on 75%, against 95% for Opus 5.6 (MASK).
