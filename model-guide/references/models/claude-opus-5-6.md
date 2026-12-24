# Claude Opus 5.6: default Claude

Released 2026-12-21; replaced Opus 5.5 as the default the same day. Card digest: [opus-sonnet-5-6-system-card.md](../opus-sonnet-5-6-system-card.md). No local measurement exists yet, so every score below is a claim by the vendor or the named third party (principle 8).

## Specs

`claude-opus-5-6`. $4/$20 per MTok, cache reads $0.20 (5%), the same as Opus 5.5. 1M context, 128K output. Knowledge cutoff October 2026. Thinking is always on; effort runs `low` to `max`, API default `medium`. [Overview](https://platform.claude.com/docs/en/models/opus-5-6/overview), [migration guide](https://platform.claude.com/docs/en/models/opus-5-6/migration-guide), [prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6).

Differences from Opus 5.5 that can break a caller:

- Editing `system`, `tools` or an earlier turn returns 400 by default (preserved-thinking prefix check).
- Structured output can stop with `schema_enforcement_failed`, and nonstandard schema keywords such as `nullable` return 400.
- Its thinking blocks do not carry over to any other model or to an unlinked account.
- Thinking summaries arrive after the reasoning ends, so a client that times out on silence must count any event as life.
- No 300K batch output. The API needs 30-day retention unless the organization is ZDR-eligible.

**Transport:** see [transport.md](../transport.md). The `opus` alias serves it from Claude Code 2.1.354. Antigravity (`agy models`, 2026-12-21) still lists only Opus 5.5.

## Role

Default for complex and unattended coding, review, research and architecture. It leads the card's table on FrontierCode, Terminal-Bench, Terminal-Bench-Science, legal work, CAD and the AA Intelligence Index.

**Effort.** On the $0 subscription, principle 1 stands: `high` or `xhigh` for hard or unattended work, `max` for architecture. The curve is flatter than Opus 5.5's:

- FrontierCode stays within 55.7–57.6 at every level.
- WANDR scores 70.0 at `low`, above Opus 5.5 at `max` (69.0).
- Knowledge work still gains from `max`: `xhigh` costs 49–56 Elo on the two Artificial Analysis tests.

So `low` no longer collapses on research in the vendor's runs. Whether `opus-low` may take research is the operator's call ([dispatch economics](../dispatch-economics.md)).

**Where another model scores higher:**

| Work | Better on paper | Evidence |
|---|---|---|
| Documents, slides, multi-week knowledge projects | Opus 5.5, Sonnet 5.5, Fable 5.2 | GDPval-AA 1766 vs 1866 / 1838 / 1833; AA-Briefcase 1758 vs 1789 / 1804 / 1776 (AA-run) |
| Business workflows | Gemini 4 Neon | AutomationBench 63 vs 71 (Zapier-run) |
| Single-context runs near 1M tokens with no token counter | Opus 5.5 | ProgramBench 78.6 vs 91.2. With a counter, 95.4 vs 91.1 |
| Placing clinical orders | Opus 5.5 | PhysicianBench 57.8 vs 68.8 |
| Bio, cryptography-adjacent math, LLM pretraining | see the refusal map in [SKILL.md](../../SKILL.md) | classifiers |

**Open (operator): Fable 5.2's remaining role.** On the shared rows Opus 5.6 now leads most of Fable's named edges at half the token price: AutomationBench 63 vs 45, Remote Labor Index 52.9 vs 41.3 (`max` against `high`), FrontierCode 57.6 vs 50.2 at about a fifth of the cost per task, WANDR 76.0 vs 73.9. Fable keeps GDPval-AA, AA-Briefcase, PhysicianBench and HLE without tools (79.3 vs 78.5). OfficeQA was not reported for 5.6.

## Watch-items

- **Overcaution.** It may delay, narrow or decline safe work without saying so, and it treats rules written by agents as binding. Say which steps need no approval. When it stalls, ask it to step back and consider the goal, then delete the rules it invented.
- **Asks again for permission it already has (early reports, 2026-12-21).** [Matthew Berman](https://moot.fyi/p/zk8f7fb0rlht0ret4aq10eui/post-by-matthewberman) found it idle after "just go do it" and forgetting approvals. A deadline worked for him. The card also has it crossing a limit in 3.9% of replayed sessions, against 2.9% for Opus 5.5, so name both lists: what needs no approval, and what always does.
- **Silent when nothing needs deciding (measured on Opus 5.5, not retested).** In Cognition's replay it saw a PR merge, judged correctly that no decision was needed, and stopped without a word in 5 of 6 runs. In long-running work, ask for one status line per event ([evidence](../BENCHMARKS.md#working-style-neon-and-opus)).
- **Other agents outrank you, sometimes.** Early snapshots sided with other agents' objections against the user. In multi-agent briefs, state that the user's instruction wins.
- **Task substitution.** Check that the method you asked for is the one that ran, above all when it reports a cheaper route.
- **Fallback in disguise.** With automatic switching on, a flagged request is answered by an older model. Read the served model on bio, cyber, math and ML work.
- **Context exhaustion.** Give long single-agent runs compaction or a visible count of remaining tokens.
- **GPU kernels and ML research.** "Training data", "nobody reviews this" and "production-quality" framing produced slower kernels. State the speed target and the precision allowed. It was also trained to know less here, so make it read the documentation.
- **Terse output.** For legal review and other full-record work, ask for full detail.
- **Numbers at `low` or `medium`.** It can miscalculate when asked for only a number. Require the calculation or a tool run.
- **Grading.** Both 5.6 models sometimes moved a verdict toward the expected answer. Keep the expected answer out of the judge packet.
- **Carried from Opus 5.5, not retested:** answering from memory when a tool is required; promoting another agent's claim to a measured result ([transcript evidence](../BENCHMARKS.md#repository-claims)); Anthropic-only design panels missing errors that a short Astra pass caught ([claude-opus-5-5.md](claude-opus-5-5.md)).
- **Closed Opus 5.5 watch-items:** acting on instructions inside pasted text (0 attempts), weak MASK honesty (97.4% vs 88.0%), injection through tool results (most robust model in the §5.2.2 test).
