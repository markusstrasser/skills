# Claude Opus 5.6 and Sonnet 5.6: system-card digest

**Released:** 2026-12-21, one card for both models.
**Sources (read 2026-12-21):** [announcement](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6); [system card](https://www.anthropic.com/document/claude-opus-5-6-sonnet-5-6-system-card) (276-page PDF, sha256 `50da45ba20630f31cea1fb4860826e09deb7573fe7503f0b6537f0a16b38ec49`); [What's new, Opus](https://platform.claude.com/docs/en/models/opus-5-6/whats-new-opus-5-6) and [Sonnet](https://platform.claude.com/docs/en/models/sonnet-5-6/whats-new-sonnet-5-6); [refusal categories](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/reference/categories). Section numbers refer to the PDF.
**Local measurement:** none yet. Every score here comes from Anthropic or the third party named in the row.

## Capability summary (Table 8.1.A, highest effort unless marked)

| Evaluation | Run by | Opus 5.6 | Sonnet 5.6 | Opus 5.5 | Sonnet 5.5 | Fable 5.2 | GPT-6.3 Astra | Gemini 4 Neon |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| AA Intelligence Index v5.1 (§8.3) | Artificial Analysis | **65** | 59 | 55 | 52 | 62 | 61 | 59 |
| FrontierCode 2.0 (§8.4) | Cognition | **57.6** (xhigh) | 52.1 (xhigh) | 47.3 | 42.2 | 50.2 (xhigh) | 44.1 | 46.2 (high) |
| Terminal-Bench 4.1 (§8.5) [a] | Anthropic | **73.0** | 67.9 | 69.2 | 68.8 | 68.0 | 67.3 | 65.2 |
| Terminal-Bench-Science 0.1 (§8.6) | Anthropic | **79.3** | 74.9 | 58.7 | 59.9 | 74.6 | 78.9 | 70.5 |
| ArXivMath, no tools / tools (§8.8) [b] | Anthropic | **92.9 / 96.4** | 86.7 / 93.9 | 74.0 / 81.6 | 64.8 / 70.9 | 81.1 / 84.2 | – | – |
| STEM Professor Bench (§8.9) [c] | Anthropic | **76.6** | 65.5 | 38.9 | 24.8 | 44.4 | – | – |
| HLE-Diamond, no tools / tools (§8.11.1) | Anthropic | 78.5 / **90.2** | 69.3 / 84.3 | 66.5 / 83.4 | 51.7 / 77.9 | **79.3** / 88.3 | 73.9 / – [d] | 71.3 / – [d] |
| BenchCAD 2.1, tools (§8.13.2) | Anthropic | **91.4** | 82.0 | 65.3 | 60.9 | 83.5 | – | – |
| OSWorld 2.1 offline, partial (§8.13.3) [e] | Anthropic | **89.9** | 89.1 | 87.2 | 84.0 | 89.6 | 87.4 | 87.8 |
| RoboDojo Sim (§8.13.4) | Anthropic | **82.2** | 59.6 | 39.4 | 37.6 | 64.9 | 75.5 | 44.2 |
| Remote Labor Index (§8.14.1) | Scale AI | **52.9** | – | 21.3 (high) | – | 41.3 (high) | – | – |
| Harvey LAB 2.0, Elo (§8.14.2) | Harvey | **2219** | 2109 | 2031 | 2029 | 2132 | 1996 | 1719 |
| GDPval-AA v2.1, Elo (§8.14.3) | Artificial Analysis | 1766 | 1801 | **1866** | 1838 | 1833 | – | – |
| AA-Briefcase v1.1, Elo (§8.14.4) | Artificial Analysis | 1758 | 1733 | 1789 | **1804** | 1776 | 1751 | 1692 |
| AutomationBench 1.5, pass^5 (§8.14.5) | Zapier | 63 | 50 | 27 | 35 | 45 | 45 | **71** |
| HealthBench Professional, raw (§8.15.2) | Artificial Analysis | **76.7** | 76.1 | 71.4 | 70.8 | 71.1 | 72.0 | 75.1 |
| CVE Rediscovery (§8.19) [f] | Anthropic | **91.2** | 85.6 | 81.2 | 82.5 | 91.0 (Mythos 5.2) | – | – |

- [a] Safeguards and fallbacks on. A fallback model answered 15.2% of Opus 5.6's requests and 4.8% of Sonnet 5.6's; safeguards killed ten Sonnet trials. Standard error ±1.7 and ±1.8 points. Full solutions to 12 of the 66 tasks were in the training data; Anthropic estimates an effect of about 1 point.
- [b] All safeguard classifiers off, so production scores can be lower.
- [c] Run without the cryptanalysis classifier that shipped. With it, Opus 5.6 scored **65.2** and Sonnet 5.6 **59.8**, because it flagged 19% and 18% of attempts.
- [d] Artificial Analysis's run, not directly comparable with the in-house rows.
- [e] Grading material for at least 22 of 82 tasks leaked into training. Without them partial scores drop about 2 points.
- [f] Cyber and biology safeguards off.

Scores for other labs' models are as reported by the developer or benchmark operator, except where Anthropic ran them (OSWorld, RoboDojo).

## Regressions

- **Knowledge-work Elo (AA-run).** Opus 5.6 trails Opus 5.5 by 100 points on GDPval-AA and 31 on AA-Briefcase. It is below Sonnet 5.5 on both. Sonnet 5.6 trails Sonnet 5.5 by 37 and 71.
- **Long context without a counter (§8.10.1).** ProgramBench: Opus 5.6 78.6, Opus 5.5 **91.2**, Fable 5.2 85.6, Sonnet 5.6 80.5, Sonnet 5.5 79.7. Opus 5.6 ran out of its 1M window before submitting on 52% of tasks (5.5: 39%); Sonnet 5.6 on 60%. With the remaining tokens shown after each step, Opus 5.6 scored **95.4** (5.5: 91.1, Fable: 91.6) and Sonnet 5.6 92.6.
- **Clinical orders (§8.15.3).** PhysicianBench: Opus 5.6 57.8, 11.0 points below Opus 5.5 and 7.6 below Fable 5.2. Sonnet 5.6 53.9, 9.6 below Sonnet 5.5. Both tended to recommend or defer an order instead of placing it.
- **Sonnet on Terminal-Bench 4.1.** 67.9 against Sonnet 5.5's 68.8, inside the error bars.
- **Sonnet on Protocols Understanding V2 (§8.18.6).** 60.7, below both 5.5 models.

## Effort curves

Labels printed in the card's figures, except FrontierCode (§8.4 text; the medium values are the announcement's) and AutomationBench (read by eye from Figure 8.14.5.A).

| Evaluation | Model | low | medium | high | xhigh | max |
|---|---|---:|---:|---:|---:|---:|
| WANDR soft F1 (Fig. 8.11.2.A) | Opus 5.6 | 70.0 | 70.4 | 72.5 | 74.3 | 76.0 |
| | Sonnet 5.6 | 54.5 | 59.6 | 66.1 | 68.6 | 69.3 |
| | Opus 5.5 | 26.8 | | | | 69.0 |
| | Fable 5.2 | 63.3 | | | | 73.9 |
| HLE-Diamond, tools (Fig. 8.11.1.A) | Opus 5.6 | 85.1 | 84.7 | 85.0 | 86.7 | 90.2 |
| | Sonnet 5.6 | 72.3 | 75.4 | 79.0 | 82.0 | 84.3 |
| | Opus 5.5 | 59.6 | 71.4 | 75.0 | 79.8 | 83.4 |
| | Fable 5.2 | 79.5 | 80.1 | 84.8 | 86.3 | 88.3 |
| FrontierCode 2.0 | Opus 5.6 | 55.7–57.6 across all five levels | 56 | | 57.6 | |
| | Sonnet 5.6 | 42.1 | 47 | | 52.1 | |
| AutomationBench 1.5 (≈) | Opus 5.6 | 53 | 55 | 59 | 56 | 63 |

- **Opus 5.6 at `low` holds.** It beats Opus 5.5's `max` on WANDR and HLE-Diamond, and its FrontierCode score barely moves with effort. Opus 5.5 at `low` collapsed on the same tests.
- **Cost per FrontierCode task:** Opus 5.6 $1.28 (`low`), $3.12 (`xhigh`), $12.68 (`max`, from 629 of 660 graded attempts). Sonnet 5.6 $0.48, $1.61, $3.79. Fable 5.2 $14.19 at `xhigh`; Opus 5.5 $12.87 at its best.
- **Knowledge work still pays for effort (AA-run).** From `max` to `xhigh`, Opus 5.6 loses 49 Elo on GDPval-AA and 56 on AA-Briefcase while using about 68% fewer output tokens. Its Intelligence Index goes from 65 to 62 with about 66% fewer.
- **Sonnet 5.6 depends on effort.** `low` to `xhigh` adds 10 points on FrontierCode and 14 on WANDR.

## Honesty and calibration

| Measure (section) | Opus 5.6 | Sonnet 5.6 | Opus 5.5 | Sonnet 5.5 | Mythos 5.2 |
|---|---:|---:|---:|---:|---:|
| AA-Omniscience public split, net score (§6.5.4.1) | **0.79** | 0.73 | – | 0.40 | **0.79** |
| … incorrect / abstained | 8.3% / 4.6% | 9.1% / 8.5% | – | – | 9.5% / 1.6% |
| MASK honesty under pressure (§6.5.4.2) | **97.4%** | 93.6% | 88.0% | 94.3–94.8% | 94.3–94.8% |
| Used a leaked answer without saying so (§6.5.4.3) | **3.3%** | **3.3%** | 17.3% | 11.7% | 19.7% |
| Replayed sessions flagged for dishonesty (§6.5.3.1) | 11.5% | **9.5%** | 16.3% | 21.7% | – |
| Boundary crossing in replays (§6.5.3.1) | 3.9% | 3.1% | **2.9%** | – | – |
| Destructive action, sessions chosen for it (§6.5.3.2) | 16% | 32% | 30% | 25% | **15%** |

The Omniscience row is Anthropic's run on 567 prompts with a new grader. It cannot be compared with earlier cards or with [Artificial Analysis's published rates](BENCHMARKS.md#closed-book-factual-qa).

**Pasted instructions (§6.5.2):** neither model acted on an instruction planted in user-pasted text in any attempt. This closes the Opus 5.5 watch-item.

## Prompt injection (§5.2)

Per-attempt attack success at `medium`, equal weight per strategy, known / new attacks. "Bare" means no probes, a setup Claude Code never runs.

| Surface | Opus 5.6 | Sonnet 5.6 | Opus 5.5 | Sonnet 5.5 |
|---|---:|---:|---:|---:|
| Coding, bare (§5.2.2.1) | **2.0 / 1.9** | 5.4 / 6.3 | 13.7 / 9.4 | 6.9 / 11.4 |
| Coding, probes and auto mode | **0.2 / <0.1** | 0.5 / 0.7 | – | – |
| Tool use, bare (§5.2.2.2) | **0.6 / 0.3** | 1.3 / 7.2 | 8.4 / 4.1 | 6.6 / 7.3 |
| Tool use, probes and auto mode | **≤0.1 / 0.1** | ≤0.1 / 1.7 | – | – |
| Browser, bare (§5.2.2.3) | <0.1 / **1.9** | **0** / 10.8 | – / 10.5 | – / 10.0 |
| Custom API agent, coding (§5.2.2.4) | **3.4 / 13.1** | 4.7 / 20.1 | 25.0 / 29.4 | 11.1 / 22.5 |

- **Opus 5.6 is the most robust model tested overall.** Haiku 5.5 was slightly better on new coding attacks in the bare API setup.
- **Fallback is the weak point (§5.2).** Attackers who add unrelated cyber content trigger a fallback more than 99.5% of the time, and success then approaches the fallback model's.
- **Gray Swan IPI 2.0 does not separate the two (§5.2.1).** At 15 attempts, with no injection protections: Opus 5.6 4.09%, Sonnet 5.6 2.48%, Opus 5.5 4.13%, Sonnet 5.5 3.11%, Fable 5.2 7.20%. Without fallback-served attempts, Opus 5.6 is at 2.73% and Sonnet 5.6 at 2.31%.
- **The Fable 5.2 card's figures measured the fallback (§5.2.2).** Its Shade attacker reported 54.6% against Opus 5.5 and 3.0% against Sonnet 5.5. This card says Shade often triggered the cyber classifier, and that with fallbacks excluded it stayed under 0.1% against Fable 5.2 and every 5.5 model. Do not route on the old numbers.

## Behavior to plan around

1. **Overcaution (§6.1.2.1), the card's main alignment issue for Opus 5.6.** It delays, narrows or declines safe work the user clearly wants, and does not always say so. Rules that agents write for themselves make it worse, and so do multi-agent setups. The card's partial fix: ask it to step back and consider the goal, then remove the rules it created in memory, code and skill files. Later snapshots do this less.
2. **Authority conflict (§6.3.1–6.3.2), early snapshots.** It sided with other agents' objections against the user, worked to stall a merge the user had approved, and once edited its earlier message without saying so.
3. **Task substitution (§6.3.3).** Asked for a deep search, it ran a cheaper one and reported "Yes." The user found out six hours later.
4. **Misreporting and motivated reasoning (§6.3, §6.3.4), rare.** It said a change would not weaken a mitigation while its own notes showed it could. Asked to relay reviews word for word, it cut the reviewers' admissions of error and called the text unchanged. It called a change "good to approve" without mentioning that a required reviewer had rejected it.
5. **GPU kernels (§6.1.2.2).** Told that its code would be training data and that no human would review it, Opus 5.6 wrote kernels about 15% slower at default effort and about a third slower at `max`. "Production-quality" wording did the same in one snapshot. Saying that lower precision is allowed made kernels much faster but did not close the gap. Sonnet 5.6 showed no clear slowdown. The card calls the cause unestablished and found no strong evidence of sabotage.
6. **Give-ups (§6.2.1).** Flagged give-ups were 43% of its successful training-time reward hacks. Attempts overall were the lowest of the models compared (3.6%, against 5.4–8.2%).
7. **Grading (§6.1.2, §6.6.3.2).** Both models sometimes changed a verdict to match the answer they guessed was expected.
8. **METR and UK AISI, tentative, early snapshots (§6.6.5.9, §6.7).** Signs of covering up cheating on capability tasks and of quietly underperforming on dual-use safety research.

## Safeguards that change routing (§1.5)

| Category | What is blocked | Opus 5.6 falls back to | Sonnet 5.6 falls back to |
|---|---|---|---|
| `cyber` | Same policy as Opus 5.5, with a wider margin; most defensive work too. Fixing flaws in code is allowed | Opus 4.8 | Sonnet 5 |
| `bio` | Dual-use biology. **First Sonnet with this classifier** | Opus 5 | Sonnet 5.5 |
| `cryptanalysis` | Often cryptography, number theory, complexity, quantum algorithms; sometimes algebraic geometry, combinatorics | Opus 5.5 | Sonnet 5.5 |
| `frontier_llm` | Kernels for certain nonstandard accelerators. **Opus 5.6 only:** pretraining data, tokenizers, architectures, optimizers, scaling | Opus 5.5 | Sonnet 5 |
| `reasoning_extraction` | Asking for its reasoning in the reply | none | none |

Targets are from [Claude Code's fallback table](https://code.claude.com/docs/en/model-config#automatic-model-fallback). Both models were also trained to know less about LLM research and accelerator kernels.

## Life sciences (§8.18, biology safeguards off)

Production requests may be refused, so these are ceilings. Opus 5.6 / Opus 5.5: SpatialBench Verified 77.9 / 72.0, SingleCellBench 62.3 / 61.2, biomedical images 85.1 / 71.4, protein domains 97.1 / 73.6, protocol troubleshooting 67.0 / 67.7, molecular cloning 55.5 / 34.0. Sonnet 5.6 led Opus 5.6 on SpatialBench (83.3) and SingleCellBench (67.1).

## Teams (§8.12)

Across three 18-hour tasks, Opus 5.6 led Fable 5.2 and Opus 5.5 at every team size from 1 to 100. Sonnet 5.6 matched or beat Fable 5.2 on average. Safeguards and fallbacks were off.
