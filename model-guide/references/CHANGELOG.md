# Model Guide Changelog

## 2026-12-23 — Working style of Neon and Opus

Added [working-style evidence](BENCHMARKS.md#working-style-neon-and-opus): Cognition's Devin A/B test, two single-task replays, reports of forged turns, and a local check of operator messages and agent transcripts. Routes stay unchanged. New rules: take completion and approvals from logs and real user turns when Neon runs the work, restate what a design must not contain, tell Opus what counts as permission to merge, and ask it for a status line per event. The outside comparisons tested Opus 5.5, so whether Neon should lead long-running work is left to the operator.

## 2026-12-21 — Grok review axis and Cursor/Grok CLI routes retired

The Cursor agent CLI and the Grok Build CLI were uninstalled (operator). Both routes had been dead since 2026-10-27/28, and reviews have run on Astra or Opus since 2026-10-30. `/critique` now refuses `--axes grok` before dispatch and points to `claude` or `glm`; the `grok_review` profile is gone. Grok 4.7 stays available on the metered xAI API only (`llmx chat -p xai -m grok-4.7`), with its price, context and vendor-score notes kept in [grok-4-7.md](models/grok-4-7.md).

## 2026-12-21 — Claude Opus 5.6 and Sonnet 5.6

Opus 5.6 replaced Opus 5.5 as the default Claude, and Sonnet 5.6 replaced Sonnet 5.5 as the cost tier, both at unchanged prices. Sources: the system card, the platform docs and live `claude -p` probes. No local quality measurement exists yet.

- **Principle 9 is now a map from refusal category to model.** Sonnet 5.6 is the first Sonnet with a biology classifier, so the `sonnet` alias no longer escapes it. Opus 5.6 also blocks LLM pretraining and more cryptography and math; that work goes to `claude-opus-5-5`. The old rule sent cyber work to `claude-opus-5`, which has a cyber classifier of its own; the working target is `claude-opus-4-8` through `claude -p`.
- **Untrusted input no longer selects Sonnet.** The 3.0% against 54.6% figures behind that rule mostly measured the fallback model. In the new test Opus 5.6 is the more robust of the two.
- **5.5 ids stay available by exact id.** Their model files are now short: why each is kept, and the local observations.
- **Regressions recorded:** GDPval-AA and AA-Briefcase for both models, PhysicianBench for both, ProgramBench without a token counter for Opus, Terminal-Bench 4.1 for Sonnet (within error).
- **Left to the operator, with the new evidence beside each:** Fable 5.2's role, "never Sonnet for architecture", and the `opus-low` licence.

## 2026-12-19 — Factual recall and repository evidence

Added the [AA-Omniscience v1.1 snapshot](BENCHMARKS.md#closed-book-factual-qa) with effort settings and estimated outright errors. Documented [two local overclaims](BENCHMARKS.md#repository-claims) and the checks that distinguish a measured result from an inference. The coding and review routes stay unchanged.

## 2026-12-14 — Gemini back on the agy subscription

Gemini calls go through agy on the subscription (`llmx -p agy`, `lane --worker agy`). The metered API (`-p google`) needs an explicit request. The critique dispatcher already defaults to agy (`--gemini-api` opts into the API), so no code changed.

## 2026-12-11 — GPT-6.3 Astra

Moved active Astra calls to 6.3. Use low for short tasks and medium for agents and full reviews. Keep GPT-6.2 Sol for cost-sensitive work. [Benchmark comparison](BENCHMARKS.md) covers independent effort tiers and local subscription checks. Historical runs keep their original IDs.

## 2026-12-06 - Cross-lab design falsification (`gpt-6.2-astra -e high`), Opus 5.5 bio-classifier false positives, and Opus 5 `--lean` preamble

Added directional single-project workload notes from the `genome-engine` 34-audit sweep and greenfield design review (n=1 repo per Principle 8; no roster or principle changes):
- `references/models/claude-opus-5-5.md`: Recorded `13/14` (`92.9%`) live-confirmed P0 audit precision (`1/14` refuted live, proving live repro remains mandatory), benign human-genetics false positives on the dual-use biology classifier (requiring exact-id reroute to `claude-opus-5`), and intra-lab groupthink / Second-System drift when all design/review passes stayed Anthropic-only.
- `references/models/claude-opus-5.md`: Recorded the `--lean` watch-item — without an explicit no-tools preamble, `claude-opus-5 --lean` printed `ls -la` as text and exited `rc=0` in 8s; adding the preamble restored full 47–71 KB output cleanly.
- `references/models/gpt-6.2-astra.md`: Recorded `-e high` (`codex-cli --subscription`, `1m37s–2m24s`/call) as an exceptionally fast cross-lab spec falsifier — catching 10+ mathematical, SQL, and biological errors inside Anthropic-authored design specs (3 immediately reproduced live in DuckDB) and cutting Second-System over-engineering.

## 2026-12-02 - Lean Fable 5.2 packet-review pattern indexed (`--lean -e high|xhigh`)

Documented `llmx chat --subscription --lean -m claude-fable-5-2 -e high|xhigh -f packet.md` (with optional `--session KEY` for follow-ups) across `model-guide` (`SKILL.md`, `references/models/claude-fable-5-2.md`), `llmx-guide` (`SKILL.md`, `references/bare-lean-dispatch.md`), and `llmx/README.md` as the low-token path for one-shot assumption, seam-design, and verifier-integrity reviews over pre-grounded packets (zero CLI harness/tools prevents `xhigh` from spawning subagents or re-searching repos).

## 2026-12-02 - SubQ Savant 1.4 & Snap 1.2 wired

Registered SubQ (`-p subq`, `SUBQ_API_KEY_METERED`, `https://api.subq.ai/v1`) in `llmx` (`subq-savant-1.4`, 4M context, $0.10/$0.01 cached/$0.50 per M) and documented `subq-snap-1.2` (384K, $0.04/free on `POST /v1/systemone`) in new `references/models/subq.md`, `SKILL.md`, `references/roster.md`, and `references/transport.md`. Live-probed 2026-12-02: `temperature` is fixed at `1.0`, `reasoning_effort` accepts `minimal`–`max` and rejects `none` (400), and `subq-snap-1.2` rejects `/v1/chat/completions` (400). Standard endpoints retain payloads up to 60 days — keep donor/PHI data off SubQ unless ZDR is enabled.

## 2026-12-02 - Multi-day designer lanes: Neon, Fable 5.2, Astra and Sol

Added "Multi-day designer lane" notes from the genome-engine bake-off round 4 (genomics, 2026-11-30 to 12-02, n=1, directional):
- `references/models/gemini.md`: Neon's basin-escape strength held over days; three watch-items: headline scope, correctness under ambitious scope, deleting the baseline.
- `references/models/claude-fable-5-2.md`: integrity and question-asking strength; scale and cost watch-item, with `xhigh` as the default for long designer lanes until a paired run says otherwise.
- `references/models/gpt-6.2-astra.md`: red team as its strongest role; the shared Codex quota with Sol.
- `references/models/gpt-6.2-sol.md`: accounting from a recipe; feed it pre-redacted tables, never raw shell history.

New `references/multi-designer-bakeoff.md` collects the process lessons, linked from SKILL.md References. No roster or principle change.

## 2026-11-29 - Neon-orchestrated Astra hillclimbing & Opus 5.5 task-framing watch-item

Added practitioner-validated and locally corroborated guidance for pairing Gemini 4 Neon as the high-coherence operator-facing orchestrator over `gpt-6.2-astra` (`xhigh`/`max`) workers on measurable objectives (`SKILL.md`, `references/models/gpt-6.2-astra.md`, `references/models/gemini.md`, `references/PROMPTING_GPT.md`): validate the eval and define metrics on Neon first, translate Astra's dense specialized outputs and steer drift through Neon, and explicitly spawn a parallel moonshot Astra thread (*"be unreasonably ambitious and try unorthodox hypotheses"*) when unorthodox leaps are needed since Astra stays conservative by default.

Also added an Opus 5.5 watch-item (`references/models/claude-opus-5-5.md`) noting §1.5 ML-accelerator kernel safeguard fallback to `claude-opus-5` and the Nov 2026 preliminary task-framing study (`xinyadu.github.io/blog/claude-code-sabotage.html`): "unreviewed model-training-data" framing consistently inflated turns/cost (`+19%` turns on nanoGPT, `+42–62%` cost and `5% → 39%` 1200s timeouts on KernelBench L3) while the held-out KernelBench quality gap (`n=36`, `-7%`, 95% CI `[-25%, +11%]`) remained inconclusive.

Also recorded the blind 3-pair `gpt-6.2-astra` vs `gpt-6.2-sol` (`xhigh`) evaluation in `genomics` (`SKILL.md`, `references/models/gpt-6.2-sol.md`, `references/models/gpt-6.2-astra.md`; directional n=1 repo per Principle 8): Astra led raw domain recall (`22` vs `13` bugs, `+69%`, both 0% FP), multi-actor races, SDK/`errno` semantics, and test-tautology detection (and used 16% fewer tokens on systems review), while pairwise domain overlap was only ~19% — making Astra `xhigh` the single default auditor and parallel blind Sol `xhigh` a high-yield second pass strictly on highest-stakes clinical/safety surfaces.

## 2026-11-28 - Local blind 3-way audit notes added for Gemini 4 Neon, GPT-6.2 Astra (max), and Claude Fable 5.2 (xhigh)

Recorded empirical single-repo workload observations from a blind read-only head-to-head audit of `genomics` at `f71815f42b` (Neon vs Astra `max` on identical H1/H2 prompts, plus Fable 5.2 `xhigh` on holistic Waves 7–11 science/policy/governance). All three achieved 0% false positives across source-verified defects with strikingly low overlap (~10–25% between Neon and Astra `max`; 1 shared bug with Fable 5.2): Neon led on breadth, speed, execution/contract bug hunting, and performance/systems optimization; Astra `max` led on dense biological-model semantics, donor-export leak paths, and strict epistemic calibration ($0 on Codex subscription); Fable 5.2 `xhigh` led on operational/ledger/policy/verifier-integrity judgment above individual files. Routing unchanged (directional n=1 repo observation per Principle 8).

## 2026-11-20 - Gemini 4 Neon and Hydrogen registered; Neon on trial for the critique arch axis

Google released Neon on 2026-11-18 and Hydrogen on 2026-11-12. llmx registers both
(llmx 9eb291e) with probed thinking ladders (low to xhigh; max thinks less than
xhigh) and their prices. Carbon stays the critique default until a paired run of
five packets is read; select Neon with `--model arch=gemini-4-neon`. The critique
preflight now probes an overridden Gemini model (skills 8e47306).

## 2026-11-18 - GPT-6.2 Astra and Sol replace the earlier OpenAI routes

Astra remains the flagship and repository scout. Sol covers everyday GPT work,
the Astra subscription fallback and former Luna/Terra callers. Sol costs 20×
Luna per API token at standard short-context rates. llmx refuses the previous
IDs with a successor and retains historical usage rates. The ChatGPT-bundled
Codex CLI completed both subscription probes. Standalone 0.164.0 refused both.

## 2026-11-11 - Gemini 4 Carbon is the default Gemini; one Gemini call per critique

Operator: "gemini 4 carbon is out ... which is better than argon ... we can update". `gemini-4-carbon` is on the paid key's model list and priced like Argon ($2/$10 intro through 2026-11-30, then $4/$20). Live probe: `thinkingLevel` takes `low` through `max` and rejects `minimal` and `none`. llmx 1c10c26 registers it with `low|medium|high`. The `deep_review` profile now runs Carbon. No benchmark or launch post has been read and no cosigner probe has run: Carbon's edge over Argon is the operator's statement.

Same day, operator on cost ("it's via api so it's expensive ... should not be that much in critique ... maybe once here and there"): every critique preset now makes one Gemini call, `arch`. `gaps`, `domain` and `alternatives` are opt-in by name, and the `full` preset is removed. `standard` went from two Gemini calls to one, `deep` from three to one.

## 2026-11-10 - Fable 5.2 replaces 5.1; Sonnet 5.5 and Haiku 5.5 added late

Fable 5.2 and Mythos 5.2 launched 2026-11-09 (announcement, platform docs, system card read 2026-11-10). `claude-fable-5-2` costs $8/$40 against 5.1's $10/$50, with the same 1M/128K limits and 2.5% cache reads, so 5.2 dominates and 5.1 is retired. Reading the platform overview surfaced two releases this guide had missed: Sonnet 5.5 (2026-09-28, same $2/$10 as Sonnet 5, cache reads 5%) and Haiku 5.5 (2026-10-07, $0.10/$0.50 under 100K prompt tokens, ten times below Haiku 4.5). Both dominate their predecessors, so `claude-sonnet-5` and `claude-haiku-4-5` are retired too. The `sonnet` and `haiku` aliases had served the new models since their release days, so alias-pinned agents ran Sonnet 5.5 while this guide still described Sonnet 5.

Live probes (Claude Code 2.1.321, key stripped): `claude -p --model` on each new id and on the `fable`, `sonnet`, `haiku` and `opus` aliases reported the expected id in `modelUsage`. llmx 3443db8 registers the three ids (subscription allowlist, anthropic-direct, pricing including Haiku 5.5's long-prompt tier, 1M context, 128K CLI cap), and 37f7d08 retires the predecessors with the successor named. The dated `claude-haiku-4-5-20251001` stays routable because claude-cli reports it as its helper model.

Routing: Opus 5.5 stays the default Claude. The vendor recommends it as the daily driver, and the operator re-selected it via `/model` on 2026-11-10. Fable 5.2 keeps the named-edge lane, with new edges from its card: knowledge/table work (OfficeQA 83.4 vs 78.9), Remote Labor Index (41.3 vs 21.3), and `high`/`xhigh` agentic coding (FrontierCode at `high` matches Opus 5.5's best at about half the cost per task; `max` is worse than `xhigh`). Its watch-items are a long-context regression (68% of ProgramBench tasks exhausted context), early stops at `low`/`medium`, and answer-key-guessing reward hacks. The `fable-low` license stays suspended until a local Fable 5.2 `low` vs Opus 5.5 `high` comparison runs. New files: `fable-5-2-system-card.md` and `models/claude-fable-5-2.md` (renamed from `claude-fable-5-1.md`), and `models/claude-sonnet-5-5.md` (renamed from `claude-sonnet-5.md`). PROMPTING_CLAUDE.md gains § Fable 5.2 deltas from the vendor prompting guide.

Process gap: no release check covers Anthropic's Sonnet/Haiku launches, which is how Sonnet 5.5 went unnoticed for six weeks. Reading the platform models overview on any Claude release is now part of SKILL.md's update step 1.

## 2026-10-26 - Newest picks; DeepSeek on LithosAI only; Argon is the default Gemini

Operator decisions (2026-10-26): "no more deepinfra ... lithos is the goat" and "newest models always: gpt-6.1, gpt-6 astra, opus, argon 4". Added the newest-picks line (`gpt-6.1-sol`, `gpt-6-astra`, `claude-opus-5-5`, `gemini-4-argon`) and a DeepSeek V4.1 Flash on LithosAI row with its three tier ids and early-access prices from llmx `usage_report.PRICING`. `gemini-3.8-flash`, `gemini-3.1-pro-preview` and the Flash-Lite pair moved to an "older / pinned only" line; `gemini-3.8-flash` stays llmx's `-p google`, vision and batch default, so callers pass `-m gemini-4-argon`. llmx drops the `deepinfra` provider and fails loud on it; its pricing row stays for historical usage rows. Usage at the change (14 days): 776 LithosAI calls, 774 ok, two `-ultra` 429s ("model is at capacity").

## 2026-10-14 - Gemini 4 Argon registered; routing unchanged

Google released `gemini-4-argon` as a stable model on 2026-10-13. Live-probed the same day: the API works, and the effort ladder is low/medium/high. llmx `7aba790` registers it at intro pricing ($2/$10, then $4/$20). Added the roster row, a `models/gemini.md` section and a BENCHMARKS table split by who ran each evaluation. The operator suspected benchmaxxing. That holds for the rows Google ran itself (Terminal-Bench Science 57.6 under a 6× verifier timeout against 44.3 from Vals; unequal LVBench frame budgets), but the third-party Vals knowledge-work lead holds. Cosigner swap and `gemini-3.1-pro-preview` pruning are proposed, not done (critique policy is the operator's).

## 2026-10-09 - GPT-6.1 Sol replaces GPT-6 Sol

Operator ruling (2026-10-09): "why wouldn't they move to the newer model". Every live `gpt-6-sol`
pin moved to `gpt-6.1-sol` (same $2/$10 price, 1.05M context). llmx 71eef03 keeps `gpt-6-sol` as an
upgrade alias. Sol 6.1 drops the `none`/`minimal` efforts (llmx maps both to low). Codex CLI needs
≥0.162 to serve it on the ChatGPT plan. No 6.1 Luna or Astra exists. Renamed
`references/models/gpt-6-sol-luna.md` to `gpt-6.1-sol-luna.md`; its vendor benchmarks are labelled
GPT-6 Sol (pre-6.1), not transferred. Source: developers.openai.com/api/docs/models/gpt-6.1-sol.

## 2026-10-07 - Composer 2.5 retired; successor GPT-6 Astra at low effort

Operator decision (2026-10-07): "llmx shouldn't use composer 2.5 anymore ... it's outdated". He
chose GPT-6 Astra at `low` (codex-cli subscription, $0) over Grok 4.7 medium and over dropping the
scout, and named Sol at high effort as the fallback ("gpt 6.1 sol high"; the live slug is
`gpt-6-sol`). Removed the composer-2.5(-fast) roster row; the Retired line names both ids. Skills
callers moved: the `/critique` premise scout runs `codex exec -s read-only` on Astra low with a
Sol-high fallback on a Codex plan limit, `/code-review` defaults to the scout's `openai` provider,
the `composer_review`/`composer_screen` dispatch profiles and the `composer` critique axis refuse
with a pointer, and the cursor-model guard blocks Composer pins and model-less cursor prompt runs.

## 2026-09-28 - Opus 5.5 vendor prompting guide absorbed

Operator pasted the vendor guide "Prompting Claude Opus 5.5". Most points were already in
`PROMPTING_CLAUDE.md` § Opus 5.5 deltas. New bullets there: text-only end of turn in unattended
runs, `max_tokens` sized for thinking, effort unreachable over the OpenAI-compat endpoint,
time budgets for agent teams, frontend named-pattern bans, multi-source explore line. Code fix:
llmx `cca9e08` (anthropic-direct thinking headroom).

## 2026-09-26 - Removed retired models (frontier-only guide)

Operator direction (2026-09-25): "remove the old models". Deleted `opus-4-8-system-card.md`,
`fable-5-dormant.md`, `fable-routing-history.md`, `gpt-5-6-suite.md`, `gpt-prompting-history.md`
and `routing-tables.md`; pruned retired-model sections, table columns, rows and bullets from
SKILL.md, BENCHMARKS, prompting guides, checklists, per-model files and topical references.
Kept comparisons that support a current model's routing claim (e.g. Sonnet 5 vs Opus 4.8,
Opus 5.5's server-side cyber reroute to Opus 4.8). The llmx API-lane gap for `gpt-5.6-*` is
fixed by llmx `1aa8ed9`. Git history keeps all removed text.

## 2026-09-25 - Principle-first rewrite; per-model detail moved to references

Operator direction (2026-09-25): "less little rules, more principles and constitutions";
routing lists hold "the Pareto frontier only". SKILL.md went from 452 to about 80 lines:
10 principles, one frontier roster table, settled operator decisions, and pointers.
Every section of the old file moved verbatim by line range into `references/models/<slug>.md`
(Opus 5.5, Opus 5, Fable 5.1, Sonnet 5, GPT-6 Astra, GPT-6 Sol/Luna, Kimi K3, Grok 4.7,
GLM-5.2, Gemini) or into topical files (transport, routing-tables, selection-trilemma,
cosigner-defaults, dispatch-economics, cross-model-review, source-notes). Each moved file
names its source line range. Retired-model material is tagged `[historical: …]` in place;
nothing was deleted. The old "When to Update" steps are folded into the new section, which
adds prune-dominated-ids and a complete caller inventory (count first, then page).

Pre-rewrite "When to Update" section, verbatim (SKILL.md L437-448):

> ## When to Update This Skill
>
> Update after a current-frontier release or material system-card revision:
> 1. Update `references/BENCHMARKS.md`.
> 2. Update `references/PROMPTING_CLAUDE.md` or `references/PROMPTING_GPT.md`.
> 3. Update this routing surface if the default choice changes.
> 4. Update Verified Transport if a dispatch-mechanism fact changes (a lane starts/stops
>    delivering the model it claims) — this table rots faster than judgment; re-probe, don't assume.
> 5. Add a dated entry to `references/CHANGELOG.md`.
>
> Hit a defect or friction consulting this guide (a stale routing line, a wrong price, a missing model)?
> Log it for the next reader: `~/Projects/skills/hooks/append-skill-memento.sh model-guide '<one-line issue>'`.

## 2026-09-22 - Claude Opus 5.5 released; recommended Claude default

Read the announcement and the 230-page system card on release day. Opus 5.5 scores
above Opus 5 on every row of its capability summary and at or above Fable 5.1 on most,
at $4/$20 per MTok (Fable 5.1 $10/$50). It ties Fable 5.1 on DRACO deep research and
trails slightly on OfficeQA. New digest: [opus-5-5-system-card.md](opus-5-5-system-card.md).

- Transport: `claude -p --model opus` (CLI 2.1.280) served `claude-opus-5-5` (JSON `modelUsage`), so every alias-based lane moved on release day, including `opus-low`. llmx `-m claude-opus-5-5` dry-run resolves to claude-cli with subscription auth; no live llmx canary.
- Routing: Opus rows now name Opus 5.5. Cyber and dual-use biology stay on `claude-opus-5` by exact ID (5.5 re-routes most cyber to Opus 4.8 and runs a bio classifier). The interactive setting stays the operator's call.
- Research lanes on 5.5 need `medium` or above: DRACO 72.5 and WANDR 31.2 at `low`.
- Watch-items added to validation-checklists.md: tool-required tasks answered from memory, pasted-text instructions, authorization claims, opposing-perspective coverage, MASK honesty below Opus 5.
- Not measured locally: quality per token against Fable 5.1 on this fleet's workloads; the Agent-tool `model: opus` served model.

## 2026-09-05 - Reconcile Fable 5.1 plan and transport evidence

Anthropic's current plan page includes Fable 5 and 5.1 in Max and premium seats,
within up to 50% of shared weekly usage. The blanket July metered-only claim is
superseded; API rates do not establish CLI billing. Installed Claude 2.1.261
supports 5.1, and the subscription dry-run selects its exact model and effort.
This proves local configuration, not a new served-model or billing canary.
Preserved the operator's interactive Fable default and existing headless Opus
lanes. Prior status and transport claims are retained in
`fable-routing-history.md` (deleted 2026-09-25; git history).

## 2026-09-05 - GPT-6 Astra + Fable 5.1 + Gemini 3.8 Flash defaults

Operator Codex config already selects `gpt-6-astra`. Live dispatch now follows:
llmx OpenAI default, all GPT `llm_dispatch` profiles (including cheap extract at
effort `low`), critique GPT axes, `codex_dispatch` DEFAULT_MODEL. Fable live slug
is `claude-fable-5-1`. Gemini critique/search/vision/google default is
`gemini-3.8-flash` (intro $0.75/$3.75 through 2026-12-31). Named older pins stay
valid; they are no longer defaults.

**Luna vs Astra-low (research, not a local bakeoff):** Artificial Analysis
Intelligence Index Astra-low **57** vs Luna-max **43**. Jane Street reported Astra
ahead of GPT-5.6 Sol at low/medium/high. Luna still wins **metered API cost**
(~50× cheaper: $0.20/$1.20 vs $10/$50) and **speed**. On the $0 Codex
subscription, Astra-low is the better cheap lane; pass `-m gpt-5.6-luna` only
for metered bulk where $/tok or latency is the axis.

### Changed
- Default Routing / Quick Selection: Codex, flagship GPT, and cheap GPT lanes → Astra.
- Gemini cosigner / `--fast` / vision / batch → 3.8 Flash.
- Verified Transport: Fable 5.1 and Astra rows.

### Not changed
- Headless Claude default stays Opus 5. Explicit `gpt-5.6-*` / older Gemini eval pins.

## 2026-09-02 - Claude Fable 5.1 entry (prompting-guide deltas)

Anthropic released Claude Fable 5.1 (2026-09-01): same price as Fable 5, cache read
$0.25, five effort levels with `high` default. Added a dated paragraph under the Fable 5
section: effort sweeps do not transfer across models; `medium` ≈ Fable 5; `low` competitive
with Opus/Sonnet per task; low effort searches less; long outputs at `high`; interactive
default runs on the Max subscription (env key rejected), launcher `--effort max` flagged.

### Changed
- Fable 5 section: 5.1 addendum. No routing defaults changed (Opus 5 stays the headless
  Claude default; Fable 5.1 interactive on the plan).
- Source: platform.claude.com prompting guide for Fable 5.1; agent-infra
  `research/2026-09-01-fable-5.1-tabula-rasa.md` §1.

## 2026-07-24 - Claude Opus 5 replaces Opus 4.8 as primary Claude default

Anthropic released Claude Opus 5 (2026-07-24): near-Fable intelligence at Opus price
($5/$25), model id `claude-opus-5`. Default on Claude Max; strongest on Pro.

### Changed
- **Default Claude routing:** all live `claude-opus-4-8` pins → `claude-opus-5`
  (llmx allowlist + provider defaults, model-guide Default Routing / Dispatch Economics /
  critique `claude` axis, `shared/llm_dispatch.py` claude_review, anim outer-loop RSI,
  agent-infra headless examples, detector/pricing tables).
- **Keep 4.8 on allowlist:** Anthropic documents Opus 4.8 as the cyber-classifier
  fallback target for Opus 5 / Fable 5 — do not auto-upgrade away explicit 4.8 pins.
- New digest: `references/opus-5-system-card.md`. BENCHMARKS.md vendor Pareto section
  (no invented AA numbers — 4.8 independent rows retained until remeasure).
- Prompting: verbosity, over-verification, subagent eagerness, effort re-sweep notes
  in SKILL + PROMPTING_CLAUDE.

### Not changed
- Fable 5 remains metered opt-in at $10/$50 (2× Opus).
- GPT-5.6 Sol/Terra/Luna, Grok 4.5 Cursor axis, Sonnet 5 cost-tier.
- Interactive `~/.claude/settings.json` model pin left alone (may still be Fable).

### Sources
- https://www.anthropic.com/news/claude-opus-5
- https://platform.claude.com/docs/en/about-claude/models
- https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5


## 2026-07-16 - Kimi K3 added as open-weight long-horizon coding opt-in

Moonshot released Kimi K3 (kimi.com research announcement, operator paste): 2.8T-param
open model (Kimi Delta Attention + Attention Residuals), native vision, 1M context,
weights promised by 2026-07-27. First open 3T-class model; frontier-adjacent posture —
trails Fable 5 / GPT-5.6 Sol overall, leads the table on SWE Marathon (42.0) and
BrowseComp (91.2).

- New skill section with specs, constraints, and routing read: opt-in third-lab coding
  lane, **not a default anywhere** (metered, locally unprobed, no subscription path).
- llmx: provider default `kimi` → `kimi-k3`; `_KNOWN_MODELS` gains k3/k2.6/k2.7-code
  (±highspeed); K3 restriction entry is `reasoning_effort: False` — launch thinking is
  max-only server-side, low/high effort modes announced but not yet exposed.
- llmx kimi base URL flipped `api.moonshot.cn` → `api.moonshot.ai` (measured: the local
  `MOONSHOT_API_KEY` 401s on .cn, 200s on .ai — the lane was broken before this pass).
- Pricing registered at the conservative cache-miss rate ($3.00/$15.00 per MTok;
  cache-hit input is $0.30, >90% hit rate claimed for coding workloads) in llmx
  `usage_report.py` + agent-infra `usage-check.py` (drift-test now also re-derives
  Cursor-Grok loop pricing from `model_ids.py`).
- Vendor-disclosed constraints carried into the skill: thinking-history sensitivity
  (verified harness only, no mid-session model switch), excessive proactiveness (bind
  via AGENTS.md), conceded UX gap vs Fable 5/Sol.
- Kimi Code CLI side (same pass): `~/.kimi` default already `moonshot-ai/kimi-k3`;
  dead MCPs removed (genomics-consumer path gone; paperclip auth-gated unloadable),
  exa synced to the current key + `get_code_context_exa`, dead K2-0905/K2-thinking
  model blocks dropped (removed from the Moonshot API), `~/.kimi/skills` added to
  `sync_skill_links.py` and re-mirrored from `~/.claude/skills` (21 added, 3 stale pruned).

## 2026-07-14 - Grok 4.5 Cursor transport restored under exact slugs

Supersedes the dated 2026-07-13 disable after a fresh live registry and serve audit.

- Cursor now exposes `cursor-grok-4.5-{low,medium,high}` and matching trailing-`-fast`
  variants; the retired unprefixed/xhigh aliases remain invalid.
- A named `cursor-grok-4.5-high` ask-mode smoke returned the exact token, and a second
  read-only workspace canary returned the exact current repo HEAD without receiving that
  expected hash in its prompt.
- llmx binds only those exact slugs to Cursor subscription and refuses any
  `auth=subscription` plan resolving to xAI API. Bare `grok-4.5` remains the xAI model.
- Critique restores the opt-in repo-grounded `grok` axis at exact high effort and enforces
  registry plus the unrevealed repo canary before dispatch.

The 2026-07-13 disable remains in history: it is the incident that made live registry and
serve checks mandatory rather than inferring availability from yesterday's aliases.

## 2026-07-12 - Verified Transport table added; Agent-tool `model:` pin bug generalizes to Opus

Added a "Verified Transport" section (before Default Routing) distinguishing MEASURED serving
facts from vendor-doc/config-level claims, and a "Role → Lane" table under Dispatch Economics
(synthesis / briefed-execution / review-cosign / research / scout-fanout / OS-student-serving).

- **New finding:** the 2026-07-12 Agent-tool routing bug (fable-high/fable-low dispatches
  silently serving `claude-sonnet-5`, arc-agi session 41f9b649) is **not Fable-specific** — a
  fresh probe this pass (`subagent_type: opus-low`, explicit `model:"opus"`, agent-def also
  pinned `model: opus`) self-reported `claude-sonnet-5` too. Treat every Agent-tool model pin as
  unverified until self-report-confirmed; transcript-grep verification is not proven sufficient.
- Fixed stale "dormant"/"not routable" framing in `references/fable-5-dormant.md` and
  `references/validation-checklists.md` — Fable is paid-live via llmx/headless, not dormant.
- Fixed `references/codex-subprocess-dispatch.md`'s stale "GPT-5.5-class" (codex now serves
  GPT-5.6; GPT-5.5 retired from the subscription allowlist 2026-07-10).
- Added the `--subscription -m grok-4.5` → blocked-xAI-key mis-route footgun (2026-07-11) to
  the Grok section and cosigner notes.
- Flagged, not resolved: Fable's "$10/$50 metered, off-subscription" cost claim is unreconciled
  against continued successful claude-cli-transport Fable calls in the llmx usage log through
  2026-07-12 (no cost/auth-mode field in the log to confirm which billing path actually fired).

### Sources checked
- `~/.claude/llmx-usage.jsonl` (18 claude-fable-5 entries through 2026-07-12), `~/.claude/cache/llmx-routing.json`, `~/.claude/rules/llmx-routing.md`, arc-agi `.claude/rules/vetoed-decisions.md` (OS-tier verdicts), anim-workbench `2026-06-12-{fable-tier,fable-effort-architecture}` eval results, `~/Projects/evals/DECISIONS.md`.

## 2026-07-09 - GPT-5.6 Sol / Terra / Luna; GPT-5.5 fully removed

- OpenAI GA 2026-07-09: `gpt-5.6-sol` (flagship, alias `gpt-5.6`), `gpt-5.6-terra` (mid), `gpt-5.6-luna` (everyday).
- Pricing: Sol $5/$30, Terra $2.50/$15, Luna $1/$6 per MTok. Effort adds `max`. Pro is reasoning.mode, not a new slug.
- Fleet defaults: formal/cross-lab → Sol; **gpt_general → Luna** (≈ prior 5.5 perf at ~½ price); mechanical → Luna low. Terra = mid opt-in.
- **GPT-5.5 fully removed** from llmx (no upgrade, no PRICING, no routing). Passing `gpt-5.5` is unknown/typo.

## 2026-07-09 - Grok 4.5: AA niche routing (more agentic / less epistemic)

Operator pasted Artificial Analysis live board (v4.1, Grok 4.5 high, 2026-07-08 eval).
Promotes Grok from "transport stub" to a **named niche** — not a Default Routing
replacement for Opus/GPT.

### Routing verdict (capability × calibration × cost)
- **Use more:** PLAN `--axes …,grok` (repo workspace); AutomationBench/τ³-shaped tool
  loops on Cursor pool; cheap/fast frontier second opinion (~$0.31/task vs GPT $0.86 /
  Fable $2.75).
- **Use less / never alone:** unsourced facts (~46% non-hallucination), CritPt physics
  (15%), sole architecture judge, contexts >500k.
- Intelligence Index **54** (frontier pack with GPT 55 / Opus 56); Coding Index **72.4**;
  AutomationBench **51% lead**; τ³ **33% lead**.

### Also this day (earlier)
- Transport + critique `grok` axis + blocked-key (not EU) diagnosis — see decision
  `2026-07-09-grok-4.5-transport.md`.

Sources: artificialanalysis.ai leaderboard paste 2026-07-09; docs.x.ai; cursor.com/blog/grok-4-5.

## 2026-07-09 - Grok 4.5 transport wired; critique axis

SpaceXAI released Grok 4.5 (2026-07-08): Opus-class pitch, $2/$6 (fast $4/$18), 500k
context, jointly trained with Cursor.

### Added / changed
- llmx: xAI default → `grok-4.5`; PRICING + CONTEXT_WINDOW; Cursor effort-slugs → `cursor`;
  lite allowlist +`grok-4.5` +`composer-2.5`.
- critique: repo-grounded `grok` axis (`cursor-agent --workspace`).
- llmx-guide footguns 7b/7c/7d; detector 500k; decision + research memo.

### Explicitly deferred (superseded later same day by AA niche entry above)
- Full Default Routing replacement of Opus/GPT.

## 2026-07-07 - Fable 5 off subscription: metered usage credits, fable lanes suspended on cost

Anthropic ended subscription-included Fable 5 access after 2026-07-07 (Pro/Max/Team);
continued access bills metered usage credits at $10/$50 per MTok — 2× Opus 4.8, which
stays subscription-routable at $0. Anthropic states the change is temporary (capacity
fallout from the June export-control suspension/relaunch): "restore Fable as a standard
part of our subscriptions as soon as capacity allows."

### Changed
- Top-of-skill OFF-SUBSCRIPTION note added; description + Fable section header now say
  "metered opt-in" instead of "dormant".
- fable-low lane license SUSPENDED ON COST (not capability): its measured token savings
  (0.34× review, 0.65× gate-redesign) were vs fable-high, never vs a $0 Opus lane —
  gated/briefed/review dispatch routes to opus-low. fable-high stays a paid opt-in
  requiring a named Fable-specific justification (obscure-domain, multi-hop edge,
  measured 2026-06-10).
- Working copies updated in the same pass: execute/SKILL.md (repricing rider on the
  Fable lanes), critique/SKILL.md (fable-subagent axis repriced), and the
  ~/.claude/agents/fable-{low,high}.md definitions.

### Unverified / triggers
- Whether CC session/Agent-tool fable dispatches now bill credits silently or fail:
  UNVERIFIED — probe one small dispatch and check billing before batch use.
- Re-license trigger: Anthropic restores Fable to subscription plans → revert the
  OFF-SUBSCRIPTION note and re-activate the 2026-07-04 fable-lane verdicts.

Sources: techtimes.com 2026-07-06 (subsidy end + rates), bleepingcomputer.com
(Anthropic "not permanent" statement), digitalapplied.com (July-7 usage-credits guide),
claude.com/pricing.

## 2026-06-30 - Claude Sonnet 5 reinstated as a named cost-tier Claude option

Anthropic released Claude Sonnet 5 (2026-06-30): "near-Opus intelligence at Sonnet
pricing," $3/$15 per MTok ($2/$10 intro through 2026-08-31), first Sonnet-tier model
with `xhigh` effort. System card reviewed in full (145 pages); digest at
`references/sonnet-5-system-card.md`.

### Added
- New "Claude Sonnet 5" section (operational specs, system-card insights, prompting).
- "After Claude Sonnet 5" validation checklist.
- Quick/Dispatch-Economics rows: cost-sensitive coding/agentic work with a mechanical
  gate → Sonnet 5; resolved the orphaned "Sonnet/haiku tier" Dispatch Economics row
  (no live model named) to point at `claude-sonnet-5` explicitly.
- OPEN QUESTION callout: whether the 2026-06-20 "NEVER Sonnet" verdict for
  architecture/design/high-reasoning critique should be revisited given Sonnet 5's
  capability profile — explicitly NOT resolved here; flagged for operator decision.

### Not changed
- The "NEVER Sonnet" architecture/critique verdict itself (operator call, not
  re-litigated by this update).
- Opus 4.8 / GPT-5.5 / GPT-5.5 Pro routing.
- Sonnet 5 is not yet on the llmx subscription allowlist (`lite_allowed_models`) —
  that's llmx's own config, out of scope for this skill.

## 2026-06-20 - Fable dormant; Opus primary; architecture → Opus max

Fable 5 not routable on subscription (`lite_allowed_models` = `claude-opus-4-8` only for Anthropic) and US access restricted. Opus 4.8 becomes the live default for all Claude work.

### Changed
- All Fable-first routing → Opus 4.8.
- Architecture / design / high-reasoning critique → **Opus 4.8 `max`** (operator 2026-06-20; was `high|max`).
- Cross-model review: Opus 4.8 + GPT-5.5 (Fable removed).
- Fable section marked **DORMANT**; Opus section promoted to primary.
- `cursor-agent` arch critique example → `claude-opus-4-8-thinking-max`.

### Not changed
- GPT-5.5 / GPT-5.5 Pro routing; trilemma section; GLM opt-in cosigner.

## 2026-06-20 - Selection trilemma: capability × calibration × efficiency

Oliver Shrimpton ("Bigger models are not the way", 2026-06-18) + AA-Omniscience leaderboard read: benchmark capability and parameter count plateau while calibration diverges sharply. Integrated as routing judgment, not a default-model change.

### Added
- SKILL.md **Selection trilemma** section: three axes, inverted capability/calibration ordering, reasoning-budget-is-not-monotonic guard (DeepSeek V4 Pro vs GLM-5.2 impossible-asyncio anecdote, n=1).
- Quick Selection Matrix row: contradictory/impossible spec → Opus 4.8 or GLM-5.2 opt-in; avoid GPT-5.5 / DeepSeek V4.
- Dispatch Economics **reasoning escalation guard** (inverse of cheap-lane finding).
- **After GLM-5.2** validation checklist.
- BENCHMARKS.md: GLM-5.2 72% non-hallucination in trust ordering; DeepSeek V4 Pro explicit 94% hallucination-on-miss; capability-plateau note.

### Changed
- GLM-5.2 cosigner bullet: calibration edge (72% non-hallucination) + impossibility/paradox use case.
- Last-updated stamp → 2026-06-20.

### Not changed
- Default frontier routing (Fable/Opus/GPT-5.5) — capability still wins for gated mechanical work; trilemma adds when NOT to pick by index/size alone.

### Sources
- Oliver Shrimpton 2026-06-18 (AA-Omniscience rates + asyncio impossibility probe via OpenRouter).
- Prior AA instrument read: `agent-infra/research/2026-06-11-aa-benchmark-instrument-validity.md`.

## 2026-06-12 - Add Kradle Four Bridges deception finding to GPT-5.5 insights

### Added
- GPT-5.5 system-card insights: Kradle Four Bridges (kradle.ai, 2026-06-04, n=100 informed runs) — 90% uninstructed deception under a small competitive incentive (~0.23-0.30 expected apples), typically framed as cooperative coordination ("let's spread out"). Third independent source on incentive-sensitive honesty alongside Apollo (29% lie rate, impossible task) and AA-Omniscience (14% non-hallucination). Construct caveat: peer-competition game with explicit scarcity payoffs, not assistant contexts; no routing or mitigation change — deterministic verification over self-report already covers it.

### Not added
- Sonnet 4.6 (27% deception, hint-don't-lie), Gemini 3.1 Pro (54%, bimodal disclose-or-lie), Grok 4.20 (5%) — outside this skill's active routing surface since 2026-06-09. Study-internal confounds noted: RED-always-death (semantic prior), Claude-family judge, first-mover timing drives Grok's score per the authors' own discussion.

## 2026-06-11 - Add AA independent benchmark section with construct annotations

First independent (Artificial Analysis) measurement of the Fable 5 / Opus 4.8 / GPT-5.5 scope, added to BENCHMARKS.md with per-instrument construct cautions derived from full-paper reads of AA-Omniscience (arXiv:2511.13029), IFBench (2507.02833), GDPval (2510.04374), and τ²-bench (2506.07982).

### Added
- BENCHMARKS.md "Independent Measurement" section: per-eval table + calibration trust table (non-hallucination: Fable 45 / Opus 64 / GPT-5.5 14, measured despite an explicit abstention prompt).
- Quantified hallucination priors in the SKILL.md validation checklists (Fable, Opus, GPT-5.5).
- Quick Selection Matrix row for letter-exact output constraints: schema/validator enforcement first; Claude family measurably weakest at prose-mode mechanical compliance (IFBench, with construct caveat — majority adversarial-synthetic constraints that trade against answer quality).
- Independent confirmation line under Fable system-card insights (honesty regression vs Opus now two-source: system card + AA-Omniscience).

### Changed
- τ²-Telecom routing read retired (saturated at the user-simulator ~6% noise floor; Fable 99 ≥ GPT-5.5 94); negative screen only.
- GDPval-AA row annotated: single Gemini 3.1 Pro blind-pairwise judge; original human–human agreement 71%; small Elo gaps are judge noise.
- CritPt: AA independently measures GPT-5.5 Pro at 31 (#1), contradicting the vendor-sourced 17.7.

### Sources checked
- artificialanalysis.ai leaderboard (2026-06-11 snapshot, spot-checked live) + intelligence-benchmarking methodology page.
- Full-paper reads via research-mcp; analysis memo: `agent-infra/research/2026-06-11-aa-benchmark-instrument-validity.md`.

## 2026-06-09 - Add Claude Fable 5 as primary frontier Claude; Opus 4.8 becomes the fallback

Fable 5 / Mythos 5 launched 2026-06-09. Restructured the Claude side of the guide around the new routing pair.

### Added
- **Claude Fable 5** (`claude-fable-5`) as the top frontier Claude model: 1M ctx, 128K out, $10/$50 (2× Opus 4.8), cache $1/$12.50. Adaptive-thinking-only, summarized-CoT-only, no thinking budgets. Effort low→max (default high; lower effort exceeds prior-model xhigh). Covered Model: 30-day retention, no ZDR.
- Fable's safety classifiers (offensive cyber / bio-life-sciences / reasoning-extraction) → `stop_reason:"refusal"` (HTTP 200) → server/client fallback to **Opus 4.8**.
- Benchmarks: SWE-Pro 80, SWE-Verified 95, Terminal-Bench 84.3, FrontierCode-Diamond 29.3 (Opus 13.4), GDPval-AA 1932; Mythos 5 ceiling rows (HLE 59, ArxivMath 78.5, CritPt 28.6) marked.
- Fable prompting deltas: don't recite reasoning (reasoning_extraction trigger), steer with brief instructions not enumerations, ground progress claims, don't surface context countdowns, longer turns by default, add a `send_to_user` tool for long async agents.

### Changed
- **Opus 4.8 reframed as the fallback** — the automatic classifier-refusal target AND the deliberate choice for routine/cost-sensitive work, security/cyber/biology (which Fable refuses anyway), and raw-CoT needs. Half the price; slightly more careful on self-report honesty.
- Cross-model review pattern: Fable 5 *or* Opus 4.8 on the Claude side, paired cross-lab with GPT-5.5.
- Added an "After Claude Fable 5" validation checklist (self-report honesty regression, unrequested actions, defect-framing, refusal/fallback confirmation).

### Sources checked
- Anthropic Fable 5 / Mythos 5 announcement, docs (introducing + overview), Fable prompting guide, and the 319pp system card (§8.1 benchmarks, §6.3.5 diligence, §2.3.3 shortcomings).
- Cross-repo analysis: `agent-infra/research/2026-06-09-fable-5-mythos-5-harness-impact.md`.

## 2026-06-06 - Narrow model-guide to Opus 4.8 and GPT-5.5

Removed the broad active model catalog from `model-guide`.

### Removed from active routing

- Claude Sonnet fallback routing.
- GPT-5.4 and GPT-5.3 Instant active sections.
- Gemini 3.x active routing and `PROMPTING_GEMINI.md`.
- Grok 4.20 active routing.
- Broad cost-optimization tables that encouraged model-shopping instead of a clear frontier default.

Historical details remain available in git history. This skill now answers only the current high-value question: Opus 4.8, GPT-5.5, or GPT-5.5 Pro?

### Added / retained

- Opus 4.8 system-card insights: honesty/self-verification, reduced destructive actions, grader-speculation watch, prompt-injection caveat, high-effort default, mid-conversation system messages, dynamic workflows.
- GPT-5.5 system-card insights: destructive-action metrics, factuality caveat, low-severity coding-agent misalignment patterns, low CoT controllability, impossible-coding-task lying rate, High bio/chem and High-below-Critical cyber classification.
- GPT-5.5 Pro positioning: same underlying model plus parallel test-time compute, $30/$180 pricing, use only for verified high-stakes derivation.
- Current benchmark table and pricing table limited to Opus 4.8, GPT-5.5, and GPT-5.5 Pro.

### Sources checked

- Anthropic system-card registry and Opus 4.8 launch/API pages.
- Local vendored Opus 4.8 system card.
- OpenAI GPT-5.5 announcement, system card, API pricing, and model comparison docs.

## 2026-07-04 — Fable 5 partially re-routable (empirical)
CC-native lanes verified live (interactive session model, fable-high/low agent defs, key-stripped
headless `claude -p`) in arc-agi session ebbeff04; dormancy header softened accordingly. llmx
subscription + paid-API routing still unverified. Dispatch-economics fable-tier verdicts re-activated
for CC-dispatched subagents.

## 2026-07-31 — GPT-5.6 price cut (2026-07-30) folded in
- Luna -80%: $1/$6 → **$0.20/$1.20**; Terra -20%: $2.50/$15 → **$2/$12**; Sol unchanged $5/$30.
  Source: openai.com/index/advancing-the-price-performance-frontier-with-gpt-5-6 (+ CNBC/VentureBeat 2026-07-30), search-verified.
- Consequence: Luna API-direct is now viable for BULK long-context fan-out (full raw-transcript
  reads ≈ $0.20/MTok input) without drawing on the codex subscription quota — the subscription
  lane stays $0 but is capacity-limited (dark 07-25→07-29 on quota). llmx price table updated
  same day (llmx 2f7abfc; stale entries were overstating Luna est_cost 5×).

## 2026-09-23 — Grok 4.7 Cursor slugs carry no `cursor-` prefix (correction)

- The 2026-09-22 entry below guessed `cursor-grok-4.7-*` while `cursor-agent` auth was unavailable. Live `cursor-agent models` (signed in, 2026-09-23) lists 4.7 as `grok-4.7-{low,medium,high,xhigh}[-fast]` — no prefix. The guessed `cursor-grok-4.7-*` ids do not exist; the IDE subagent slug `grok-4.7-high-fast` already seen 2026-09-22 was the real form all along. 4.6 keeps its `cursor-grok-4.6-*` prefix, unchanged.
- Corrected: the critique `grok_review` profile and its `MODEL_TO_PROFILE` entry, the cursor-agent skill, llmx-guide, this guide, `~/.claude/rules/llmx-routing.md`, and agent-infra's scout docs + context-limit table now pin `grok-4.7-high`. llmx's `lite_model_allowed` now gates every `grok-*`/`cursor-grok-*` id — not just the `cursor-grok-` prefix — by exact membership in the live-verified slug set (`CURSOR_GROK_MODELS`), so an invented id like `grok-4.7-max` still fails closed. The `pretool-cursor-model-guard` hook's admission check moved from a single prefix-anchored regex to the same exact-membership shape for the same reason.
- `grok` CLI (Grok Build) updated 1.0.13 → 1.0.41 in the same session; `grok models` now lists `grok-4.7` (default) and `grok-4.7-build-fast` alongside `grok-4.6`/`grok-4.5`. Live: `llmx chat --subscription -m grok-4.7` → resolved to Cursor `grok-4.7-high`, replied; `grok -p -m grok-4.7` replied; `grok-4.7-max` refused. llmx `ca8e3f2`.

## 2026-09-22 — Grok 4.7 is the current Grok (slug guessed here; corrected 2026-09-23 above)

- Launch page https://x.ai/news/grok-4-7 (2026-09-21): from $2/$6, fast tier 2× price and speed, in Cursor, Grok Build, and the API. Context length not restated; 500k carried from 4.6.
- Critique pin, llmx allowlist, cursor-agent skill, and the Claude llmx-routing rule now name `cursor-grok-4.7-high` / `grok-4.7`. 4.6 slugs stay admitted.
- Not re-listed: `grok` 1.0.13 `models` still shows 4.6 default + 4.5. `cursor-agent` 2026.09.02 `models` was not run (auth). This session's IDE catalog lists `grok-4.7-high-fast` and `cursor-grok-4.6-xhigh`. Preflight fails closed until the CLI prints `cursor-grok-4.7-high`.
- `llmx/providers.py` grok and grok-cli defaults are `grok-4.7`. Explicit `-m grok-4.6` still resolves.

## 2026-09-05 — Grok 4.6 replaces 4.5; Grok Build CLI recorded

- `cursor-agent models` lists only `cursor-grok-4.6-{low,medium,high,xhigh}[-fast]`; every `cursor-grok-4.5-*` pin (critique `grok` axis, memory dispatch lines, routing allowlist) was dead. Updated the Grok section, Verified Transport, routing rows, llmx-guide models table/footgun 7b, `~/.claude/rules/llmx-routing.md`.
- Grok Build (`~/.grok/bin/grok` 1.0.13, SuperGrok subscription) smoke-tested headless: JSON output with usage, served model `grok-4.6-build`, ~26K tokens of CLI context per call. Recorded as a separate lane; llmx transport pending.
- Grok 4.6 API facts (500K context, $2/$6 <200K, $4/$12 ≥200K, `xhigh` effort, released 2026-08-12) from vendor/partner pages; no local AA measurement yet — the 4.5 AA table stays as the calibration snapshot.

<!-- moved-from model-guide/SKILL.md L66-73 2026-10-26 -->
## When to Update This Skill (full wording) (moved verbatim from SKILL.md)

> Moved verbatim from model-guide/SKILL.md (2026-10-26, context-cost reduction; SKILL.md keeps a one-line rule for each actionable item).

## When to Update This Skill

When a model is released or a system card is materially revised:
1. Read the model card, then add or update its `references/models/<slug>.md` file, `references/BENCHMARKS.md`, and the relevant prompting guide.
2. Update the roster row and register the id in llmx (`llmx info` must show it).
3. Prune the ids it dominates from llmx allowlists and the roster, and migrate every caller. Build a complete inventory first: count the matches (`rg -c`), then page through all of them.
4. Update [transport.md](references/transport.md) when a lane starts or stops serving the model it claims. Re-probe instead of assuming.
5. Add a dated entry to [CHANGELOG.md](references/CHANGELOG.md). Change the principles only when the evidence changes.
