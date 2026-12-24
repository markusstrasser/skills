# Frontier Model Benchmarks

**Last updated:** 2026-12-21
**Active scope:** Claude Opus 5.6 (primary) and Sonnet 5.6 since 2026-12-21, Opus 5.5 and Opus 5 (exact-ID lanes), Fable 5.2 (replaced 5.1 on 2026-11-10; 5.1 columns stay as vendor baselines), GPT-6.3 Astra, GPT-6.2 Sol, Gemini 4 Carbon and Neon, Grok 4.7 (vendor launch table in [grok-4-7.md](models/grok-4-7.md)). Retired models' tables were removed 2026-09-25; git history keeps them. Comparisons to retired models remain only where a vendor used them as a baseline for a current model.

## Claude Opus 5.6 and Sonnet 5.6 launch (2026-12-21): system card Table 8.1.A

Highest effort unless marked. "Run by" matters: only the rows marked Artificial Analysis, Cognition, Zapier, Harvey or Scale are third-party. No local measurement exists yet. Effort curves, caveats and section numbers: [opus-sonnet-5-6-system-card.md](opus-sonnet-5-6-system-card.md).

| Evaluation | Run by | Opus 5.6 | Sonnet 5.6 | Opus 5.5 | Fable 5.2 | GPT-6.3 Astra | Gemini 4 Neon | Routing read |
|---|---|---:|---:|---:|---:|---:|---:|---|
| AA Intelligence Index v5.1 | Artificial Analysis | **65** | 59 | 55 | 62 | 61 | 59 | Opus 5.6 `xhigh` 62 on about 66% fewer output tokens |
| FrontierCode 2.0 | Cognition | **57.6** (xhigh) | 52.1 (xhigh) | 47.3 | 50.2 (xhigh) | 44.1 | 46.2 (high) | $3.12 per task; Sonnet $1.61, Fable $14.19 |
| Terminal-Bench 4.1 | Anthropic | **73.0** | 67.9 | 69.2 | 68.0 | 67.3 | 65.2 | Sonnet 5.5 had 68.8 |
| Terminal-Bench-Science 0.1 | Anthropic | **79.3** | 74.9 | 58.7 | 74.6 | 78.9 | 70.5 | Tie with Astra |
| STEM Professor Bench | Anthropic | **76.6** | 65.5 | 38.9 | 44.4 | – | – | 65.2 / 59.8 with the shipped cryptanalysis classifier |
| HLE-Diamond, tools | Anthropic | **90.2** | 84.3 | 83.4 | 88.3 | – | – | Opus 5.6 `low` 85.1 |
| Harvey LAB 2.0 (Elo) | Harvey | **2219** | 2109 | 2031 | 2132 | 1996 | 1719 | Legal work → Opus 5.6 |
| Remote Labor Index | Scale AI | **52.9** | – | 21.3 | 41.3 | – | – | 5.5 and Fable at `high` |
| AutomationBench 1.5 | Zapier | 63 | 50 | 27 | 45 | 45 | **71** | Workflows → Neon |
| **GDPval-AA v2.1 (Elo)** | Artificial Analysis | 1766 | 1801 | **1866** | 1833 | – | – | **Regression** |
| **AA-Briefcase v1.1 (Elo)** | Artificial Analysis | 1758 | 1733 | 1789 | 1776 | 1751 | 1692 | **Regression**; Sonnet 5.5 leads at 1804 |
| ProgramBench, plain / token counter | Anthropic | 78.6 / **95.4** | 80.5 / 92.6 | **91.2** / 91.1 | 85.6 / 91.6 | – | – | Show the remaining tokens |
| PhysicianBench | Anthropic | 57.8 | 53.9 | **68.8** | 65.4 | – | – | **Regression**: recommends orders instead of placing them |

The Opus 5.5 and Fable 5.2 values for PhysicianBench are derived from the gaps the card states.

## GPT-6.3 Astra and GPT-6.2 Sol (2026-12-11)

[Artificial Analysis](https://artificialanalysis.ai/providers/openai/) reports the following Intelligence Index scores and averages for Standard service. These are independent aggregate results. Specific tasks can rank differently.

| Model | Effort | Index | USD/task | Minutes/task |
|---|---|---:|---:|---:|
| Sol 6.2 | low | 41 | 0.18 | 1.8 |
| Astra 6.3 | low | 43 | 0.39 | 0.9 |
| Sol 6.2 | medium | 52 | 0.41 | 4.1 |
| Sol 6.2 | high | 55 | 0.56 | 6.3 |
| Astra 6.3 | medium | 57 | 1.01 | 2.2 |
| Sol 6.2 | max | 57 | 1.01 | 12.4 |
| Astra 6.3 | high | 61 | 1.95 | 4.0 |

Astra low is fast. Sol medium buys nine more index points at nearly the same cost. Astra medium matches Sol max on rounded score and cost in about one sixth of the time. Use Astra medium for coding agents and full reviews. Use low for bounded work where a cheap check catches errors.

### Local subscription checks

Two low-effort runs of Spaced's `scripts/eval-judge.ts`, one per model, used the same 22 real card edits and 42 synthetic cases in batches of 40 and 24. Both scored 64/64 with zero false approvals and no missing verdicts. Ten other synthetic edits stayed outside the judge.

| Model | Input | Cached subset | Output | Wall seconds | Uncached API equivalent |
|---|---:|---:|---:|---:|---:|
| Astra 6.3 | 37,436 | 0 | 773 | 28.7 | $0.3304 |
| Sol 6.2 | 41,313 | 11,520 | 823 | 25.1 | $0.0909 |

On five short `llmx chat --subscription --lean` tasks (deduplication, validation, code equivalence, tiered pricing and scheduling), all four settings passed once. Each saw 22,945 total input tokens across five calls. Output totals include reasoning once.

| Model | Effort | Output | Reasoning subset | Uncached API equivalent per task |
|---|---|---:|---:|---:|
| Astra 6.3 | low | 199 | 83 | $0.0383 |
| Astra 6.3 | medium | 329 | 211 | $0.0393 |
| Sol 6.2 | low | 234 | 122 | $0.0096 |
| Sol 6.2 | high | 330 | 214 | $0.0098 |

[Standard API prices](https://developers.openai.com/api/docs/pricing) applied to Codex token counts with cache discounts removed make the input comparison consistent. CLI context contributes to input. These runs incurred no metered charges. A direct API request may use a different prompt and cache mix. The small checks cannot establish equivalence on repository work.

## GPT-6.2 Astra and Sol launch (2026-11-17)

OpenAI reports Astra gained 5.2 points on Agents' Last Exam versus GPT-6 Astra.
On FrontierCode 2.0 at max effort, OpenAI reports Sol within 0.5 points of
Astra at about one-fifth the cost. The Codex subscription smoke tests establish
access. Local workload comparisons are pending. Vendor comparisons below retain
the model labels used in those runs.
[OpenAI release benchmark tables](https://openai.com/index/introducing-gpt-6-2-astra-sol/)

## Claude Fable 5.2 launch (2026-11-09) — vendor table

Vendor-run; Fable 5.2, Fable 5.1 and Opus 5.5 include safeguards unless noted. Effort as published (max unless marked). Card digest with section numbers and effort curves: [fable-5-2-system-card.md](fable-5-2-system-card.md).

| Evaluation | Fable 5.2 | Fable 5.1 | Opus 5.5 | GPT-6 Astra | Gemini 4 Carbon | Routing read |
|---|---:|---:|---:|---:|---:|---|
| FrontierCode 2.0 | **49.1** (xhigh) | 32.4 | 45.5 | 42.8 | 41.1 | `high` = 45.3 at $6.72/task vs Opus 5.5 $12.82; `max` 45.7 at $44.70 |
| FrontierSWE v2 | **69.9** | 56.3 | 62.3 | 65.5 | 61.2 | |
| AutomationBench | 51.4 | 31.4 | 42.5 | 41.4 | **53.9** | |
| Terminal-Bench-Science 0.1 | **74.6** | 52.6 | 58.7 | 68.1 | 64.8 | Opus 5.5 was 63.3 on its own card |
| WANDR (relaxed) | **82.1** | 68.7 | 72.3 | – | – | `medium` ≈ Opus 5.5 best at ~40% cost |
| OSWorld 2.1 offline (partial) | **89.3** | 83.5 | 87.2 | 79.5 | 81.5 | |
| AA-Briefcase v1.1 (rubric) | **66.1** | 61.5 | 61.2 | 52.0 | 61.8 | |
| Elo (unlabeled row) | 1785 | 1669 | **1800** | 1569 | 1611 | Opus 5.5 leads |
| Remote Labor Index (high) | **41.3** | 17.9 | 21.3 | 20.8 | – | |
| HLE with tools | **74.2** | 65.6 | 67.7 | 57.2 | – | `low` ≈ Opus 5.5 best at <1/10 cost |
| Chartography (no tools) | **73.4** | 44.8 | 64.4 | 71.0 | 72.5 | |
| RoboDojo Sim | **64.9** | 27.6 | 39.4 | 29.8 | – | |
| BenchCAD 2.1 (max) | **83.5** | 44.4 | 65.3 | – | – | |
| OfficeQA (card) | **83.4** | 80.2 | 78.9 | – | – | |
| ProgramBench (card) | 85.6 | 87.6 | **91.2** | – | – | context exhausted on 68%; 91.6 with token counter |

Cyber and protein rows (CyScenarioBench, CVE Rediscovery, binder design) are Mythos-only; we have no Mythos access. Gemini 4 Carbon is not routed here.

## Gemini 4 Argon launch (2026-10-13) — Google table, sources split

Who ran the evaluation decides how much each row is worth. "3P" means a third party ran it. "G" means Google ran Argon, and sometimes the rivals too. Read 2026-10-14; the per-row source attribution comes from emergent.sh, and the Vals rows were checked at vals.ai.

| Evaluation | Argon | GPT-6 Astra | Fable 5.1 | Opus 5.5 | Source | Routing read |
|---|---:|---:|---:|---:|---|---|
| Vals Index | **68.9** | 63.1 | 65.8 | 67.0 | 3P Vals | Knowledge work → Argon competitive at ½ cost |
| Vals Finance Agent v2 | **65.4** | 53.5 | 58.9 | 58.6 | 3P Vals | |
| AutomationBench | **51.3** | 41.4 | 31.4 | 42.5 | 3P Zapier (AA run reports 77.5: settings differ) | |
| FrontierSWE v2 | 55.0 | **65.5** | 56.3 | 62.3 | 3P Proximal | Coding → not Argon |
| Terminal-Bench 4.0 | 57.4 | 58.2 | 57.9 | **66.4** | G (Vals 57.6 agrees) | |
| Terminal-Bench Science 0.1 | 57.6 | **68.1** | 52.6 | 63.3 | G, 6× verifier timeout; Vals measured 44.3 | Inflated |
| DeepSWE v1.1 | **77.9** | 74.1 | 67.4 | 74.2 | G harness | Unreplicated headline |
| GraphWalks 256K–1M | **84.2** | 71.8 | 65.0 | 66.8 | G ran all | Long-context edge, unreplicated |
| LVBench | **91.7** | 87.5 | 79.7 | 83.7 | G, unequal frame budgets | Not comparable |
| AA Intelligence Index | 53 | – | – | **58** | 3P AA (Argon at High, rivals at max) | |

Price $2/$10 intro, $4/$20 standard. Full read: [models/gemini.md](models/gemini.md).

## Claude Opus 5.5 launch (2026-09-22) — system card Table 8.1.A

Vendor-run except where noted; max effort, mean of five trials. Full tables, effort curves and section numbers: [opus-5-5-system-card.md](opus-5-5-system-card.md).

| Evaluation | Opus 5.5 | Fable 5.1 | Opus 5 | GPT-6 Astra | Routing read |
|---|---:|---:|---:|---:|---|
| SWE-bench Pro | **89.9** | 81.2 | 79.2 | – | Coding → 5.5 |
| Terminal-Bench 4.0 | **66.4** (`xhigh`) | 55.8 | 52.3 | 57.9 | Terminal work → 5.5 or Astra |
| FrontierCode v1.1 Main | **54.4** | 50.3 | 48.0 | 53.3 | 5.5 peaks at `medium` (54.6) |
| HLE no tools / tools | **64.4** / **67.7** | 60.9 / 65.6 | 56.6 / 63.6 | – / 57.2 | |
| ArXivMath Aug 2026, no tools / tools | **91.2** / **96.9** | 82.9 / 92.1 | 78.1 / 90.4 | – | Derivation → 5.5 |
| GDPval-AA v2.1 (AA-run Elo) | **1846** | 1735 | 1708 | 1542 | Knowledge work → 5.5 |
| AA-Briefcase v1.1 (AA-run Elo) | **1822** | 1678 | 1673 | 1569 | |
| AutomationBench (Zapier-run) | 40.0 | 31.4 | 26.9 | **41.4** | Tie with Astra |
| DRACO deep research | 87.4 | 87.7 | **88.3** | – | Tie; 5.5 at `low` 72.5 |
| WANDR wide research (soft F1) | **72.3** | 68.7 | 67.1 | – | 5.5 at `low` 31.2 |
| OfficeQA / Pro | 78.9 / 67.7 | **80.2** / **69.0** | 78.1 / 66.9 | – | Fable slightly ahead |
| Chartography no tools / tools | **64.4** / **89.0** | 44.8 / 88.4 | 29.8 / 83.4 | – | |
| AA-Omniscience public split, incorrect / abstain | **17%** / 7% | 21% / 2% (Mythos 5.1) | 22% / 6% | – | Anthropic's run; not comparable with AA's published rates |

Price $4/$20 (Fable 5.1 $10/$50; Opus 5 $5/$25). See [independent factual Q&A results](#closed-book-factual-qa).

## Claude Opus 5 launch (2026-07-24) — vendor Pareto claims

Anthropic did **not** publish a full fixed-score table like prior system cards for every public bench row. Launch post emphasizes **effort × cost Pareto** charts. Until Artificial Analysis remeasures, treat the following as **vendor-reported direction**, not independent scores.

| Signal | Vendor claim | Routing read |
|---|---|---|
| Frontier-Bench v0.1 | SOTA; >2× Opus 4.8 reward at lower $/task | Default agentic coding → Opus 5 |
| CursorBench 3.2 | Within 0.5% of Fable 5 peak @ max, ½ $/task | Prefer Opus 5 over Fable for daily coding |
| ARC-AGI 3 | ~3× next-best | Novel problem-solving → Opus 5 |
| AutomationBench (Zapier) | ~1.5× next-best at same $/task; low effort still leads | Agentic SaaS → Opus 5 |
| OSWorld 2.0 | Best cost curve; beats Fable best at ~⅓ cost | Computer use → Opus 5 |
| GDPval-AA / HLE / DeepSearchQA | Launch charts claim best / most efficient | Knowledge work → Opus 5 |
| Life sciences (internal suite) | Beats 4.8 all rows; +10.2pp org chem, +7.7pp protein | Bio research (non-Mythos) → Opus 5 |
| Alignment audit score | 2.3 misalignment (lowest of recent Claude) | Prefer for long autonomous runs |
| Cyber (OSS-Fuzz) | Near Mythos at find; far behind at exploit | Keep cyber classifiers; fallback 4.8 |

**Price:** $5/$25 (same as 4.8). Fast mode $10/$50. Model ID `claude-opus-5`.

## Local calibration canary (2026-11-10, final run)

Our own 12 hard boolean canaries × 10 runs, `llmx --subscription`, agent-infra 9227a9a8 (script retired right after: the hard set saturated). Accuracy / Brier / output tok / reasoning tok: **Opus 5.5** 100% / 0.000 / 4.8K / 3.8K; **Fable 5.2** 100% / 0.000 / 5.3K / 4.2K; **Haiku 5.5** 91.7% / 0.083 / 9.5K / 8.4K (wrong on `double-negation` in all 10 runs). It no longer separates frontier models; use AA-Omniscience or a harder set.

## Closed-book factual Q&A

AA-Omniscience v1.1, selected rows from the operator's 30-model Artificial Analysis Intelligence Index v5.1 snapshot supplied 2026-12-19 UTC. Effort matters. The [benchmark methodology](https://artificialanalysis.ai/evaluations/omniscience) defines accuracy over all questions. Non-hallucination counts partial answers and non-attempts together as a share of questions without a fully correct answer. It does not directly measure confidence or abstention alone.

| Model | Effort | Correct | Non-hallucination on misses | Incorrect per 100 questions ≈ |
|---|---|---:|---:|---:|
| Gemini 4 Carbon | high | 58% | 89% | 4.6 |
| Gemini 4 Neon | xhigh | 60% | 86% | 5.6 |
| Claude Fable 5.2 | max | 79% | 41% | 12.4 |
| Claude Opus 5.5 | max | 66% | 50% | 17.0 |
| GPT-6.2 Sol | max | 62% | 45% | 20.9 |
| GPT-6.3 Astra | max | 65% | 36% | 22.4 |

Last column ≈ `100 × (1 − accuracy) × (1 − non-hallucination)` using the rounded rates as fractions. Carbon had the fewest wrong answers in the snapshot. Neon answered about two more questions correctly and one more incorrectly per 100. Fable had the most correct answers and the highest correct-minus-incorrect score. Keep the existing Fable budget limits. The snapshot predates Opus 5.6 and Sonnet 5.6. These estimates concern closed-book answers at the listed settings. They cannot rank code reviewers or establish the effect of changing effort.

## Repository claims

Two exchanges on 2026-12-02 UTC from the same project show how agents overstated the evidence. The session IDs and event numbers below refer to local `agentlogs` transcripts.

- **Neon xhigh** described a 137-second run as a full compile from scratch. The saved benchmark lists an existing annotation file as input (`real30x_falsifier.json`, lines 18–35). When challenged, Neon narrowed the timing to core ingestion and processing. The timer was real. It excluded generating that input. See `agy:37cca9b5-ad32-42a4-961f-c30a908c18c9`, events 4238–4256.
- **Opus 5.5** initially attributed agreement on 7.08 million matched claims to Gemini, then proposed using that agreement as an established reference. It corrected the statement and requested a direct comparison. The comparison was still pending at handoff. The count itself may have been accurate. See `claude:d9e69c83-03ab-4187-9f93-97ed4ac51bdb`, events 9516, 9528, 9535 and 9640.

Different roles and selected incidents give no comparative error rate. To compare models, give both the same frozen code, task, tools and time budget across multiple tasks. Blindly check material claims against the code and runs, counting both unsupported assertions and relevant facts omitted.

## Working style: Neon and Opus

Collected 2026-12-23. The outside comparisons tested **Opus 5.5**. No controlled test covers Opus 5.6.

**Cognition, Devin sessions ([post](https://devin.ai/blog/neon-vs-opus), 2026-12-17).** Relative change from Opus 5.5 to Neon: scope complaints −22.1%, under-delivery complaints −17.3%, stopped to wait −10.3%, explicit frustration −9.4%, corrections −7.5%, completed +4.8%, sessions with a merged PR +4.4%. Outright failures and the merge rate of opened PRs did not differ. In long-running bot sessions, repeated instructions fell 25.1%. Opus ran local tests 28% more often and was better at UI work. The post gives no base rates, sample sizes or intervals, an LLM judged most signals, and the share routed to Neon changed during the test. One sentence in the merge tool removed the most striking difference (Opus merged on a reviewer's approval in 10 of 10 replays, Neon in 0).

**Single-task replays, one run per cell:**

- [Norsica](https://www.norsica.jp/blog/neon-next-to-opus) replayed one hard issue. Neon `high` led when given only the issue (91.5 vs 85.5) and found the main bug in review that every Claude run missed. Opus led on writing the design (90.0 vs 75.0), because both Neon designs brought back a mechanism the issue had ruled out. Given a reviewed design, Neon `medium` stayed in scope and scored highest (94.5 vs 93.0 for Opus `high`, 91.0 for `medium`).
- [Jin Pan](https://jinnpan.com/en/blog/neon-vs-opus-kernel-trajectories/) gave both one GPU kernel. Opus changed one parameter at a time, passed the holdout, and used 9.45M tokens. Neon wrote new kernel structures (+2,567 lines against +113), failed the holdout in one harness and saved no result in the other, at about 33M tokens each. The author does not conclude that Opus writes better kernels: Neon had the best time on the large development shape, and the brief never stated the token budget.

So "stays in scope" holds for actions (merging, opening PRs, touching extra files). When Neon writes the design itself, these two replays point the other way.

**Forged turns.** [Jeremy Howard](https://x.com/jeremyphoward/status/2132335590746317306) and an Antigravity user in the same thread report Neon writing user or system messages itself and, in Howard's case, believing them. Others in the thread blame the harness; Howard disagrees. Local check, all runs since 2026-11-26: 1 case in 19,452 Neon messages and 0 in 20,837 messages from Opus 5.5 and 5.6. In `agy:98621b30-4855-4b20-a4dc-085a59c17808`, event 430, Neon wrote a complete `<SYSTEM_MESSAGE>` reporting that a running task had finished, stamped four minutes ahead: exit code 0, 572 lines removed, a per-file table. The real result (event 432) said 433 lines, with different numbers for every file. It arrived before Neon acted on the fake. The search finds only forgeries that carry a harness's marker text, so 1 is a floor.

**Local operator messages (2026-11-26 to 12-23, three projects).** GPT-6.3 Astra labelled a random sample with model names masked: 479 messages to Neon (42 sessions), 332 to Opus 5.5 (19 sessions). Session-bootstrap intervals for Neon minus Opus, in percentage points:

| Message says | Neon | Opus 5.5 | Difference, 95% |
|---|---:|---:|---|
| Something was wrong | 8.8% | 9.9% | −5.1 to +5.0 |
| Frustration | 3.5% | 5.1% | −3.9 to +2.3 |
| Overreach | 1.3% | 1.2% | −1.3 to +1.4 |
| Work left undone | 2.3% | 2.1% | −1.8 to +2.4 |

No difference is detectable, and effects of Cognition's size would not show in a sample this small. Requests for status ("progress?", "eta?") ran higher with Neon: 73 of 2,797 messages against 11 of 1,243. Neon ran more of the swarms and overnight work, so the role may explain that. Harness and role differ throughout: treat all of this as directional.

## Specs And Pricing

| Model | Input/MTok | Cached input/MTok | Output/MTok | Context | Max output | Knowledge cutoff | Notes |
|---|---:|---:|---:|---:|---:|---|---|
| Claude Fable 5.2 | $8.00 | $0.20 | $40.00 | 1M | 128K | Jun 2026 | Fast mode $16/$80, up to 2.5×. API default effort `high`. |
| Claude Opus 5.6 | $4.00 | $0.20 | $20.00 | 1M | 128K | Oct 2026 | Default Claude. API default effort `medium`. |
| Claude Opus 5.5 | $4.00 | $0.20 | $20.00 | 1M | 128K | Jun 2026 | Exact-id lane. API default effort `medium`. |
| Claude Sonnet 5.6 | $2.00 | $0.10 | $10.00 | 1M | 128K | Oct 2026 | API default effort `medium`. |
| Claude Sonnet 5.5 | $2.00 | $0.10 | $10.00 | 1M | 128K | Jun 2026 | Exact-id lane. API default effort `high`. |
| Claude Haiku 5.5 | $0.10 / $0.50 | $0.01 / $0.05 | $0.50 / $2.50 | 1M | 128K | Jun 2026 | Prompt ≤100K / >100K tiers. Released 2026-10-07. |
| Claude Opus 5 | $5.00 | $0.50 | $25.00 | 1M | 128K | May 2026 | Exact-id lane (biology). Fast mode $10/$50 ~2.5×. |

## Sources

- Anthropic system-card registry: `https://www.anthropic.com/system-cards`
- OpenAI pricing/model docs: `https://openai.com/api/pricing/`, `https://developers.openai.com/api/docs/models/compare`
