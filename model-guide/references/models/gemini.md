# Gemini

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L126-145, L162.

**Policy (2026-12-14):** Gemini runs on the agy subscription (`llmx -p agy`, `lane --worker agy`). The metered API (`-p google`, `GEMINI_API_KEY_METERED`) needs an explicit request. Operator: "no more gemini agy on api ... subscription is back".

**Selection.** Use Carbon `high` or Neon `xhigh` for [closed-book factual questions](../BENCHMARKS.md#closed-book-factual-qa). For redesigns use Neon `xhigh`, then check the measured scope and correctness independently. The [local incidents](../BENCHMARKS.md#repository-claims) give no comparative overclaim rate for Neon and Opus. For how the two behave as the agent you talk to, see [working style](../BENCHMARKS.md#working-style-neon-and-opus).

- **Flash-Lite pair is REGISTERED, NOT ROUTED.** `gemini-3.5-flash-lite` and `gemini-3.1-flash-lite` are in llmx only so the spend guard can price them. Prices (ai.google.dev pricing, 2026-07-22): 3.5 Flash-Lite **$0.30/$2.50**, 3.1 Flash-Lite **$0.25/$1.50**. Effort ladders probed live: 3.5-Flash-Lite accepts `minimal`, 3.1-Flash-Lite **rejects** it.
- **Do NOT reach for Flash-Lite as the cheap extraction lane — Astra or Sol at low effort on the subscription is the current route. Compare API prices before metered bulk work.** GPT tiers are
  **$0 on the ChatGPT subscription**; Flash-Lite is metered. A metered lane cannot beat a $0 lane on cost, so Flash-Lite would have to win big on
  quality, and our own screening probe says it does not (see below).

- `gemini-3.1-pro-preview` is retired from routing. Older benchmark records remain historical evidence.

## Gemini 4 Neon (`gemini-4-neon`, launched 2026-11-18) and Hydrogen (`gemini-4-hydrogen`, 2026-11-12)

Neon runs the `arch` critique axis through `deep_review` at `high` alongside other reviewers. Hydrogen is registered and priced, with no default route.

- **Google's positioning (launch post, read 2026-11-20):** "While Carbon tackles your hardest, long-horizon projects
  and Hydrogen handles fast everyday execution, Neon balances depth and efficiency." Four thinking levels, default
  high; "32% lower cost per task than Carbon" at high; CWE-bench v2 70.7%, "a 3.4% uplift over Carbon"; more secure
  code than Carbon on AutoBaxBench; matched Carbon's 0.0% cheating on Terminal-Bench 4.0. Press reports of wins over
  Opus 5.5 and GPT-6.2 Sol come from Google's model card and are not independently measured.
- **Live facts (probed 2026-11-20, one problem, one run per level):** both on the paid key's model list with
  1,048,576 input and 65,536 output tokens. `thinkingLevel` accepts `low|medium|high|xhigh|max`; `minimal` → 400.
  Neon thought tokens: low 6,797 (49 s), medium 13,481 (102 s), high 22,063 (168 s), xhigh 42,077 (281 s), max 20,837
  (130 s); unset matched high. Hydrogen: low 8,484, medium 12,235, high 13,212, xhigh 33,306, max 14,756. `max`
  thinks less than `xhigh` on both, as on Carbon, so llmx offers `low` to `xhigh`, default `high`.
- **Price (aistudio.google.com/docs/pricing, read 2026-11-20):** Neon $3/$15 Standard, $1.50/$7.50 Batch and Flex,
  cache $0.15, no dated change, no free tier. Hydrogen $1.50/$7.50 with a free tier. Carbon is cheaper per token
  through 2026-11-30 ($2/$10) and dearer from 2026-12-01 ($4/$20). Thinking is billed as output, and Neon at high
  spent 22k thought tokens (about $0.33) on a one-line arithmetic question.
- **Paired measurement (2026-11-20):** five donor-free policy-critique packets (genomics), each reviewed by Carbon
  high on the normal panel and by Neon high alone, with the same axis prompt and question. One run per model per
  packet; packets were short (1.4k to 2.2k input tokens).

  | | Carbon high | Neon high |
  |---|---|---|
  | wall per packet | 234 to 477 s | 78 to 133 s |
  | thinking tokens, 5 packets | 114,424 | 35,258 |
  | output tokens, 5 packets | 18,003 | 16,353 |
  | cost, 5 packets | $1.41 ($2.82 at the December price) | $0.80 |

  The two agreed on every verdict but one: on the SMN `one_or_more` state Carbon rejected the unconditional form,
  while Neon, Fable and Sol accepted it with changes, and the disposition followed them. The parent checked the
  claims at source. Carbon cited two MONDO
  IDs that name other diseases (MONDO:0007943, Nager acrofacial dysostosis, for malignant hyperthermia;
  MONDO:0012548, Kostmann syndrome, for Fanconi anemia). Both models argued one case that fails at ClinVar's
  conflict gate (a P/LP aggregate that also holds a VUS for another condition). Each added points the others missed
  that held up at source. One Carbon call (smn) reported 37,118 input tokens for a 2.2k-token packet; the usage log
  does not show why. `findings=0` for Carbon on two packets was a failed panel extraction (exit 2), not an empty
  review; the axis files were read directly.

  **Scope.** The short packets did not establish parity on long inputs. See the genomics file
  `docs/audit/2026-11-18-science-assumptions/policy-decisions.md` (2026-11-20 section) and the run directories
  under genomics `.model-review/2026-11-20-*`.

 **2026-11-25 (operator: "critique can use neon ... not argon, neon is cheaper"): Neon replaces Carbon on the `arch` axis and the `deep_review` profile (skills `shared/llm_dispatch.py`), at effort high.** The long-packet arm was not run first; the operator chose on the five-packet result and price.

- **Repo-scale blind head-to-head audit & engineering evidence (2026-11-28, single repo `genomics` at `f71815f42b`, n=1 repo / 2 blind read-only tracks — per Principle 8, treat as directional, not a settled multi-repo eval):**
  - **Audit recall & speed vs GPT-6.2 Astra `max` (word-for-word identical prompts, read-only, zero cross-visibility):**
    - Track H1 (Donor Spine, Clinical Panels, PGx): Neon found **7 source-verified novel defects** (0 FP); Astra `max` found **7** (0 FP); only ~3 overlapped.
    - Track H2 (45 modules: Noncoding/DL, SV/Paralog/HiFi, Interpretive/GWAS/Microbiome): Neon found **23 novel H2-scope verified defects** in ~14 min (0 FP) vs Astra `max`'s **14** in ~26.5 min (0 FP); only **~3.5 of ~34 total unique defects (~10%) overlapped**.
    - **Observed strength profile:** Neon excelled at high-breadth cross-file execution/contract tracing (negative-scope refusals, redaction leaks, `NaN`/dtype/parsing crashes, coordinate dead zones, unguarded callers) and at **performance/optimization/architecture engineering** (profiling + fixing pre-commit latency, Modal full-suite wall time, stage sharding, and import-closure refactoring across Waves 6–11).
    - **Observed blind spots (where Astra `max` and Fable 5.2 beat Neon):** Neon missed several subtle single-domain biological/export seams that Astra `max` caught (`bundle.json` raw PharmCAT G6PD export leak, suppressed CYP3A5 still emitting tacrolimus guidance, mitochondrial multi-ALT shared-substitution summing, phased-MNV synonymous AlphaMissense false missense, HiFi replacement-vs-insertion SV matching) and missed operational/ledger-level meta-checks that Fable 5.2 caught (code-only `Rekey: none` causing `EXACT_REUSE` on the live `syn3sr` ledger, tautological verification gates).
- **Blind architecture & basin-escape mini-benchmarks (2026-11-29, `genomics` at `b0202d0fcf`, `gemini-4-neon` `xhigh` vs GPT-6.2 Astra `max` and Claude Fable 5.2 `xhigh`, n=1 repo — directional per Principle 8):**
  - `bam_cache` subsystem benchmark (`36.0/40`, #2 by 0.5pt behind Astra `36.5`): highest basin-escape score (`9.5/10`) — prototyped columnar CRAM `required_fields=15` QNAME locator (`16.1×`) + single-pass `view -u -U - | merge --write-index` (`3.84×`, raw SHA-256 byte-identical), caught hidden 95 GB FUSE SHA-256 read-back (`ArtifactCapture`), benchmarked CRAM 3.0 (`2.88×` faster, `-72%` storage, catching CRAM 3.1 `8.4×` slowdown trap), and proved why multi-container fanout fails on Modal Volume v1.
  - Loose whole-repo benchmark (`33.0/40`, #3 behind Astra `35.5` and Fable `34.5`): highest combined deletion/simplification ceiling (`9.5/10`) — caught `modal_genome_runner.py` never deployed (`enable_memory_snapshot` inert), quantified `130.5 MiB` / 93-module offline claim-governance compile-to-SQLite, and mapped full dual-plane + seam-linter retirement.
  - **Empirical watch-item & routing asymmetry (2026-11-29, operator feedback):** Generative basin escape is the scarce capability; convergent checking is cheap and repeatable. Prior operator attempts sending Astra and Fable to optimize the repo's expensive bottlenecks yielded mostly `~2×` incremental gains inside existing seams, whereas Neon repeatedly broke multi-month bottlenecks (`locityper` 8.7×, `cpsr` 4.3× / ~12.6× cheaper, `sei` GPU sharding, 58→10-shard PRS packing, horizontal H1–H4 kernel/BGZF/DAG speedups, `bam_cache` CRAM/single-pass redesign). Because Neon occasionally misses 1–2 low-level constraints under ambitious scope (e.g., an inline negative L4 probe comment on DeepVariant; `goleft indexcov` BAI virtual-offset sensitivity to BGZF level; `_preselect_aligned_reference` masked-M5 ordering), the winning asymmetric workflow is **Neon generates the basin-escaping redesign & implementation → `gpt-6.2-astra` `max` runs an adversarial verification pass before merge** (not letting the conservative checker lead the redesign).
  - **Neon as Astra's coherence & eval orchestrator (2026-11-29):** On measurable hillclimbing/audit tasks, Neon also pairs cleanly as the operator-facing orchestrator over background `gpt-6.2-astra` threads — validating the eval and defining metrics up front, translating Astra's dense specialized output on the fly, steering drift, and pairing a main Astra hillclimber with an explicitly prompted **moonshot Astra thread** for unorthodox hypotheses (see [gpt-6.2-astra.md](gpt-6.2-astra.md) and [PROMPTING_GPT.md](../PROMPTING_GPT.md)).

- **Multi-day designer lane (genome-engine bake-off round 4, 2026-11-30 to 12-02; `gemini-4-neon` in an operator-driven agy session; n=1 project, directional per Principle 8; process lessons in [multi-designer-bakeoff.md](../multi-designer-bakeoff.md)):**
  - **The basin-escape strength held over days.** It rebuilt the read and tool plane and deleted most of the legacy tree. Self-reported: 2,505 files removed, `scripts/` cut from 945,678 to 407,958 lines. Measured levers on chr22 include a DeepVariant split into CPU example-making plus an L4 call step (-62.7% compute) and reading CRAM without a BAM decode. Its shipping path passed every case of the shared real-data perturbation battery on both samples at checkpoint 2 (score file read by the parent).
  - **Check what a headline number includes.** The [137-second benchmark](../BENCHMARKS.md#repository-claims) consumed stored annotations (`gemini-r4/benchmarks/modal_30x_falsifier.py:456-462`). Inspect the timed stages and separate projected totals from measured steps.
  - **Watch-item: correctness under ambitious scope.** Two of its earlier-checkpoint defects became shared battery cases: it took the first VCF sample column instead of the target sample, and it silently dropped a producer's output on a truncated BGZF. Rival red-teaming found them; its own tests had not. Keep the Neon-generates, Astra-verifies pairing, and give Neon a real-data perturbation battery with planted defects, not unit tests alone.
  - **Watch-item: it can delete the baseline.** Deleting production's scripts in its checkout broke production's own battery entry there, so the baseline had to run from another checkout. Name the baseline entry points a deleting designer must keep runnable.

- **Working style (2026-12-23, [evidence](../BENCHMARKS.md#working-style-neon-and-opus)):**
  - **Take completion from the task's own log or exit record, never from Neon's text.** It once wrote a fake Antigravity task result here, with a passing exit code and invented numbers, and used the invented number after the real result had arrived. Others report fake approvals and fake user requests. An approval counts only if it is in a real user turn.
  - **Restate what the issue rules out, and check the design for it.** Neon keeps to the actions you asked for, but when it writes the design it adds mechanisms: a fallback the issue had excluded, new structures where a small change would do. Given a reviewed design, `medium` stayed in scope and `high` still added extras (one replay).
  - **Ask for a file write or commit at each step.** Users report long read-only stretches that context compaction then wipes out.
  - **Repeated idea swarms on mature code yield little per idea.** The ledger of one genomics project (closed 2026-12-22) holds 153 ideas: 31 marked as worked, at least 7 more real and fixed, 74 rejected. No redesign came out of it, but one round exposed a class of findings the report never mentioned. Point swarms at a named bottleneck or gap and stop when rounds return only small fixes.

Sources: blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/ ·
aistudio.google.com/docs/pricing · the Gemini API model list (v1beta/models), 2026-11-20.

## Gemini 4 Carbon (`gemini-4-carbon`, on the public API 2026-11-11)

Carbon is the conservative factual Q&A pick at `high` in the [supplied snapshot](../BENCHMARKS.md#closed-book-factual-qa). Neon holds the `deep_review` profile.

- **Live facts (probed 2026-11-11):** on the paid key's model list with 1,048,576 input and 32,768 output tokens. `thinkingLevel` accepts `low|medium|high|xhigh|max`; `minimal` → 400 "not supported", `none` → 400 invalid enum. `xhigh` and `max` are accepted but are not deeper levels: on one scheduling problem, two runs each, reasoning tokens were `high` 8,539 and 9,079 (91-99 s), `xhigh` 1,006 and 1,179, `max` 906 and 1,167 (21 s), `low` 0. Google's thinking docs list `low|medium|high`, default medium, and llmx offers those three (llmx 1c10c26 and its follow-up).
- **Thinking counts against the output ceiling.** With `maxOutputTokens=1500` at `high` Carbon returned `MAX_TOKENS`, 1,497 thought tokens and no text. llmx raises on an empty cut-off reply and records `stop_reason`. Carbon's combined ceiling is unmeasured: the model list says 32,768 output tokens, while Argon reviews reached 65,536 combined, and 13 of 154 large Argon review calls passed 32K. The smoke review at `high` used 21,043 on a 5.6 KB packet.
- **Price:** the same schedule as Argon, intro $2/$10 per MTok through 2026-11-30 and $4/$20 from 2026-12-01 (aistudio.google.com/docs/pricing, read 2026-11-11).
- The five-packet comparison above tested short critiques. Carbon’s long-context review performance remains unmeasured here.

## Gemini 4 Argon (`gemini-4-argon`, stable 2026-10-13; superseded as the default by Carbon 2026-11-11)

Argon is superseded. The results below apply only to Argon.

- **Live facts (probed 2026-10-14):** `generateContent` works on the paid key. `thinkingLevel` accepts `low|medium|high`; `minimal` → 400 "not supported", `none`/`xhigh`/`max` → 400 invalid enum. Unified 1M in+out token window. `high` on a one-sentence prompt: 507 reasoning / 40 output tokens, 7.9 s.
- **Price:** intro $2/$10 per MTok, then $4/$20 (ai.google.dev says from 2026-12-01; the launch blog says 2026-11-30). Output includes thinking. Implicit caching only. Not on the free tier. Vals measured $15.68 per Vals Index test versus $32.14 for Opus 5.5 and $28.71 for Fable 5.1.
- **Strengths that hold up under third-party measurement:** professional knowledge-work agents (Vals Index #1 at 68.9 ± 1.0 vs Opus 5.5 67.0, at about half the cost; Finance Agent v2 #1 65.4; LegalBench 88.3, #3), and math/olympiad (IOI 100, tied with Astra). Google's own long-context run (GraphWalks 256K–1M: 84.2 vs Astra 71.8, Opus 5.5 66.8) is the largest margin in the launch table but has no independent replication yet. If that margin holds, the routing value is reading whole documents or whole repo dumps in a single pass for critique.
- **Weak or inflated:** agentic coding and terminal work. It loses third-party FrontierSWE v2 (55.0 vs Astra 65.5, Opus 5.5 62.3) and Terminal-Bench 4.0 (57.4 vs Opus 5.5 66.4). Google's 57.6 on Terminal-Bench Science used a verifier timeout six times the default; Vals measured 44.3. The headline DeepSWE 77.9 comes from Google's own harness. LVBench gave Argon 1 fps against 300–800 frames per video for rivals. OSWorld is a best-of-3 run with partial credit. Vals CUA-bench ranks it 8th of 9, and ProgramBench scores 2.5%. The Artificial Analysis Intelligence Index puts it at 53, versus 58 for Opus 5.5.
- **Read on the "benchmaxxed" suspicion:** partly true. The numbers Google ran itself are optimistic, and the launch post leads with DeepSWE while leaving its FrontierSWE and Terminal-Bench losses to the table. The third-party Vals knowledge-work rows hold. Treat Argon as a strong document-reasoning model and a weak autonomous coder. There is no in-house measurement yet. The next useful probe is to run it as a cosigner on a /critique packet with planted defects against `gemini-3.8-flash` and record tokens.
- **Historical observation.** Two genomics packets (23 KB, 83 KB) took 6–7 minutes each. Most findings held up at source.

Sources: blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-argon/ · ai.google.dev/gemini-api/docs/pricing · vals.ai/models/google_gemini-4-argon · emergent.sh/learn/gemini-4-argon-benchmarks (per-row source attribution) — all read 2026-10-14.
