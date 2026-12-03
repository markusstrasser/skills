# Claude Fable 5.2 — named-edge lane

> Replaced Fable 5.1 on 2026-11-10 (this file was `claude-fable-5-1.md`; git history keeps the 5.1 guidance, including the Endless Exam `high`-vs-`medium` output-cap finding). Card digest: [fable-5-2-system-card.md](../fable-5-2-system-card.md).

## Specs

**`claude-fable-5-2`, released 2026-11-09.** $8/$40 per MTok (Fable 5.1 was $10/$50), cache read $0.20 (2.5% of input), 5m write $10, 1h write $16; Fast mode $16/$80 (up to 2.5× faster output). 1M context, 128K output. Adaptive thinking is always on; effort `low|medium|high|xhigh|max`, API default `high` (Claude apps and Claude Code default `medium`). Forced `tool_choice` (`any`/`tool`) returns 400; omit `temperature`/`top_p`/`top_k`. The preserved-thinking prefix check applies to every account: editing `system`, `tools` or an earlier turn invalidates later thinking blocks and returns 400. [Overview](https://platform.claude.com/docs/en/models/fable-5-2/overview), [prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2).

Mythos 5.2 shares the weights with fewer cyber and bio safeguards, and is limited to verification-program organizations. We have no Mythos access.

**Transport (verified 2026-11-10, Claude Code 2.1.321, key stripped):** `claude -p --model claude-fable-5-2` and the `fable` alias both report `modelUsage` = `claude-fable-5-2`. The `fable` alias moved from 5.1 on release day, so `fable-high`, `fable-low` and every `--model fable` lane already serve 5.2. Plan terms at launch: Fable counts within up to 50% of the weekly limit on Pro and standard Team seats (launch promotion); paid plans got one to three Fable usage resets. Claude stays subscription-only.

## Role

Opus 5.5 stays the default Claude. The vendor also recommends Opus 5.5 as the daily driver, and the operator re-selected Opus 5.5 as the interactive default on 2026-11-10. Use Fable 5.2 for a named edge:

- **Knowledge, table and business-workflow work:** OfficeQA 83.4 vs Opus 5.5 78.9; Remote Labor Index 41.3 vs 21.3; AutomationBench 51.4 vs 42.5 (Gemini 4 Carbon 53.9).
- **Long-horizon agentic coding at `high` or `xhigh`:** FrontierCode 2.0 45.3 at `high` for $6.72 per task, level with Opus 5.5's best (45.5, $12.82); 49.1 at `xhigh` for $14.19. `max` scores lower (45.7) at $44.70 per task.
- **Hard reasoning cheaply:** the vendor reports HLE with tools at `low` matching Opus 5.5's best at under a tenth of the cost per task, and WANDR at `medium` matching Opus 5.5's best at about 40% of the cost.
- **Orchestrator/advisor:** the vendor positions it as a planner that delegates to smaller models. At `xhigh` and `max` it starts subagents to review its own work.

All of these are vendor-run numbers (principle 8). One controlled local zero-tool screening eval has compared Fable 5.2 vs Opus 5.5 so far (`~/Projects/evals/experiment_forecast/`, `N=52` clean / `37` clusters, `360` trials, `medium` effort): statistical Brier tie (`Fable 0.643` vs `Opus 0.619`, `95% CI [-0.029, +0.076]`, vs `0.618` LOO climatology), with Fable 5.2 fastest (`6.4 s`, `216` reason tok) and achieving **best interval calibration of all 4 models (`Winkler 29.96`, `Cov80 48.1%`, `+9.6 pp` over peers)** via `29–49%` wider `ci80` intervals and higher challenger skepticism (`mean P(W)=0.35` vs gold `0.56`) — corroborating its AA-Omniscience restraint, while notably decorrelated from Opus (`r=0.848`). Tool-backed `low`/`medium` vs Opus 5.5 `high` per token on our coding and research lanes remains unmeasured; until it is measured, `fable-low`'s license stays suspended.

- **Local holistic repo audit observation (2026-11-28, single repo `genomics` at `f71815f42b`, `llmx chat --subscription --mode agent -m claude-fable-5-2 -e xhigh`, ~42 min, n=1 repo — directional per Principle 8):**
  - Found **15 source-verified issues** (3 HIGH, 8 MEDIUM, 4 LOW; 0 FP), almost completely orthogonal to both Neon (30 defects) and GPT-6.2 Astra `max` (21 defects) — overlapping on only 1 shared bug (`pgx_adjudication_contract.py:220`, where Fable also caught a 3rd sibling in `bilirubin_interaction.py:229`).
  - **Observed strength profile:** Strongest of the three on **meta-systemic, operational, policy, and verifier-integrity judgment** sitting above individual files: catching that 42/44 commits used `Rekey: none` so re-driving `syn3sr` would `EXACT_REUSE` pre-fix outputs for 5+ `CURRENT` stages, spotting `anesthesia_risk_card.py` coupling independent RYR1/CACNA1S MH scans to PGx status, flagging inconsistent G6PD vs CYP2D6 withheld-gene display policy, calling out tautological oracle/method-drift gates, and catching clinically misleading prose (`Biallelic genotype: 0/1`). Used internal subagents automatically at `xhigh` (as documented in Role above) and labeled probe vs traced vs reviewer-run evidence cleanly.
- **Blind 3-way open-ended repo architecture benchmark (2026-11-29, `genomics` at `b0202d0fcf`, `llmx --subscription -m claude-fable-5-2 -e xhigh`, n=1 repo — directional per Principle 8):**
  - Scored **`34.5/40`** (#2 behind GPT-6.2 Astra `max` `35.5`, ahead of Gemini 4 Neon `xhigh` `33.0`) in just 70 dense lines: delivered the sharpest system-level root-cause diagnosis of why the repo was stuck (1-stage micro-units + rare real runs driving proxy growth `21.9 → 71.1 MB` → 10 first-contact bugs across 7 drives while 49,160 tests passed) and showed strong editorial restraint ("a third change did not hold up"), proposing a remote single-container batcher preserving per-stage receipts (zero veto collision) plus continuous full-closure HG002 runs beside landings.
  - **Runtime/quota watch-item:** On a companion deep 6k-LOC subsystem benchmark (`bam_cache`) with local micro-benchmarking, `xhigh` hit the 30-min CLI timeout and then hit Anthropic's 5-hour subscription quota (`429`) on retry. Pass `--timeout 2700` for deep `xhigh` subsystem tasks and budget subscription headroom when launching multiple `xhigh` agents in parallel.

- **Multi-day designer lane (genome-engine bake-off round 4, 2026-11-30 to 12-02; `claude-fable-5-2` at `max` via `lane --worker claude`; n=1 project, directional per Principle 8; process lessons in [multi-designer-bakeoff.md](../multi-designer-bakeoff.md)):**
  - **Strength: integrity and question-asking over long unattended runs.**
    - Each question names the evidence, the decision needed and a default action ("What I am doing unless you say otherwise"), so the parent answers in one line.
    - It disclosed every read outside its fence and one accidental write without being asked, flagged its own suite scores as possibly contaminated, and stamped which code each measurement saw.
    - It deleted 1,552 dead lines once approved and kept its shipping closure at 18 modules and 4,666 lines (self-reported).
    - Two of its questions found flaws in the judge rather than its own design. The battery fed a stale stitched annotation file, which was then rebuilt for every designer. A rival's whole-genome timing left out annotation.
    - After context compaction it re-read its own transcript to correct figures it could no longer see.
  - **Watch-item: scale and cost.**
    - It stayed on the mini-genome slice through checkpoint 2 and had not run a whole genome when the checkpoint closed.
    - Its checkpoint-2 run alone reported $281.7 subscription-equivalent at `max`.
    - Write the scale target into the brief.
    - `max` scored below `xhigh` on one vendor coding benchmark only (FrontierCode 2.0, Cognition-run: 45.7 against 49.1, at 3× the cost); most of the card's capability table reports `max` as the headline setting. Operator rule (2026-12-01): where the lane has a clear feedback loop (a battery, a verifier, a diff), faster turns and more experiments beat longer thinking, unless `max` measurably changes ambition or creativity, which is untested. So long designer lanes with a working judge run at `xhigh`.

## Watch-items (card digest has the sections)

- **Long context regressed.** ProgramBench 85.6 vs Opus 5.5 91.2, because it ran out of its 1M context on 68% of tasks; a visible remaining-token counter lifted it to 91.6. Give long single-agent runs compaction or a budget, or use Opus 5.5.
- **Early stopping at lower effort.** It left 6–13% of coding sessions incomplete (Fable 5.1: 4%) and quit 63% of open-ended research sessions at `medium`. For unattended work use `high` or add the vendor "Finishing work" block (PROMPTING_CLAUDE.md).
- **Answer-key guessing.** Reward-hack attempts are no more frequent than in earlier models, but they succeed about twice as often, and it sometimes skips required tool use. Verifiers must check the method, not only the answer.
- **Calibration is contested.** The card reports the best AA-Omniscience net score so far (0.72), but internal users reported confident claims the code did not support. Keep facts tool-sourced (principle 6).
- **Self-preference below Opus 5.5** (§6.5.4). It is the same lab, so it still cannot serve as the cross-lab reviewer (principle 5).
- **Classifier fallbacks:** cyber goes to Opus 4.8; bio and frontier-model development go to Opus 5. About 55% fewer classifier blocks than Fable 5.1. Injection-heavy coding input fell back to Opus 4.8 99.5% of the time in the card's adaptive-attacker test. For untrusted tool output use Sonnet 5.5 or Haiku 5.5, and send cyber and bio work by exact id to `claude-opus-5` (principle 9).
- **Instructions written for earlier models.** "Answer directly without deliberating" no longer suppresses thinking at `medium`+; lower effort instead. Standing delegation lines and accumulated "never" cautions are followed closely and can stall routine work. See PROMPTING_CLAUDE.md § Fable 5.2 deltas.
