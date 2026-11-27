# Entity Management — Intel Public Companies

> Moved faithfully from `entity-management/SKILL.md`. Use this path only in `/Users/alien/Projects/intel`. Read alongside [intel-gates-and-tooling.md](intel-gates-and-tooling.md) before writing or editing `analysis/entities/*.md`.

## Discovery and path

- Find existing files before creating anything. Valid paths are:
  - `analysis/entities/{TICKER}.md`
  - `analysis/entities/{TICKER}/index.md`
- **In the intel repo, run `uvx python3 tools/entity_exists.py "<ticker or name>"` FIRST.**
  It resolves ticker / name-form / `alt_tickers` / frontmatter-`name` across the
  mixed-convention corpus (e.g. `SKHYNIX.md` carries `ticker: 000660.KS`). A
  single-form grep like `000660` misses name-form files and risks a duplicate
  (the SK Hynix near-miss, 2026-05-28). Exit 0 = exists (UPDATE it); exit 1 =
  safe to create.
- If `tools/lib/entity_paths.py` exists, use tooling that imports it for flat
  and folder-form discovery. Any migration to folder form must update or verify
  discovery tooling in the same slice; tools that glob only
  `analysis/entities/*.md` miss folder-form entities.
- Folder form is preferred when the entity has substantial primary-source
  corpus, parsed filings, models, or model-review history.

### Flat vs folder reconciliation

If both `{TICKER}.md` and `{TICKER}/index.md` exist, they have diverged. The
operator may have re-created the flat file after a folder move, leaving the
folder stale (SNDK 2026-05-25 incident). Before editing either:

1. `git log --oneline -- analysis/entities/{TICKER}.md analysis/entities/{TICKER}/index.md` — newer commits = canonical.
2. Check for archived-rule references in the older file: `edge_score`,
   `asymmetry_score`, `convexity_score`, `mcap-veto`, `breakeven_threshold`,
   `E[24mo] =`, scenario tables with probability columns, citations of
   `.claude/rules/_archived/*` — any of these means the file is on a retired
   framework and is not safe to update in place. Reconcile to the form
   matching the current `.claude/rules/conviction-template.md`.
3. If folder form has no unique primary-source corpus beyond the flat file,
   delete the folder and keep flat. If flat is a stale stub and folder is
   maintained, delete flat and keep folder. Never edit both in parallel.

## Adversarial-first ordering (mandatory)

For any NEW entity at conviction RESEARCH/WATCHLIST/BUY with sizing > 0%, OR
any flip from AVOID → RESEARCH/WATCHLIST/BUY:

1. **`/disqualify TICKER`** first — Phase 1 kill-switch sweep. Produces a
   `disqualification_sweep:` frontmatter block (CLEAN / MIXED / FLAGGED) that
   `pretool-disqualification-required-gate.py` requires before any deployment
   language ships.
2. Primary-source verification — SEC EDGAR direct (not aggregators), foreign
   regulator equivalent (EDINET / SEDAR+ / RNS / DART / MOPS / KRX).
3. Bull thesis writing — only after 1 and 2.

Reversing this order is the documented 2026-05-23 failure mode: ATOM / EOS.AX /
IQE.L basket — 3 of 4 names had load-bearing problems that surfaced only on
round 4 because the bull thesis was written first.

For sizing UP an existing position at `sizing_pct ≤ 1.0%`: run
**`/confirm TICKER`** — symmetric upside sweep. Produces a `confirmation_sweep:`
block that `pretool-upside-trigger-gate.py` consumes. Documented under-exposure
failures (AAOI / AMD / MU / NBIS / HIMS) traced to skipping this phase.

## Before material ticker work

Run or verify the repo-local evidence setup:

```bash
uv run python3 tools/onboard_ticker.py TICKER
uvx --with edgartools --with markdownify python3 tools/build_entity_dossier.py TICKER
```

Check `.scratch/onboarding/<TICKER>/` for:

- `dilution.md`
- `litigation.md`
- `auditor.md`

For non-trivial BUY / HOLD / AVOID workups, include or refresh:

- `## Historical Dilution Pattern`
- `## Litigation History`
- `## Auditor`

If the bundle is missing, regenerate with `tools/onboard_ticker.py`. This is
the AAOI lesson: current-cycle dilution alone missed the longer refi,
litigation, and auditor risk pattern.

## Active intel decision schema

Follow the live repo docs, not this skill, for exact schema:

- `docs/entity-evaluation-checklist.md`
- `.claude/rules/conviction-template.md`
- `.claude/rules/investments.md`

The current pattern includes:

- `ai_relationship` classification.
- `conviction`, `trade_stance`, `sizing_pct`, `last_reviewed`.
- `forward_signal` for BUY compounder / bottleneck-rentier names.
- `benchmark_expression` for BUYs and trade-stance demotions.
- `anchor_customer_capex_trajectory` for supplier-class names with named
  anchor customers (HLIT 2026-05-23 — supplier "AI capex cycle" was
  contradicted by Comcast/Charter buyer-side capex peak).
- Evidence boxes: primary-source mechanism, falsifier date, edge pairing,
  best-expression route, liquidity, and adversarial review when size matters.
- Structured conviction-journal transition blocks for conviction or
  `trade_stance` changes.

Do not revive archived score math: no `edge_score`, `asymmetry_score`,
`convexity_score`, Kelly sizing, Brier sizing, automatic score-to-size caps,
probability-weighted scenario tables, or `E[24mo]` computation from
`[ESTIMATED]` inputs. The `pretool-archived-score-field-gate.py` hook blocks
revivals; `pretool-evidence-quality-gate.py` blocks the math.

## Source-grade ontology (two-axis)

For any third-party analyst / Twitter / Substack / podcast / newsletter
citation that propagates to an entity file, use the two-axis form:

```
[citation_id=<source_slug>, artifact=<A1-F6>, claim=<A1-F6>]
```

- `artifact` = source proximity (we have the recording / filing)
- `claim` = epistemic weight of the assertion in the source
  - `A1` primary fact about speaker's own knowledge
  - `C3` forward forecast / analyst projection (default for third-party
    forecasts until independently corroborated)
  - `C3-REFUTED` / `C3-CONTRADICTED` after primary-source fact-check fails

Single-tag `[A1]` is only acceptable for primary filings (SEC, EDINET, etc.),
reproducible DuckDB queries, or direct factual disclosure by the speaker
about their own firm. Background: 2026-05-18 Patel IltB propagation incident
— three forward forecasts tagged `[A1]` propagated to 10+ files; two later
refuted, one partial.

**Third-party forward forecasts** (Twitter/X, Substack, podcast, newsletter)
must land in `research/iltb/claim_resolution/<source>.md` with primary-source
verification BEFORE propagating to entity / theme files. Enforced by
`pretool-claim-propagation-gate.py`. See `.claude/rules/claim-propagation-workflow.md`.

## Source registry (canonical opinion-source identity)

Every named opinion source — 13F filers, Twitter accounts, Substack authors,
analyst firms, newsletters, conference pitchers, podcast hosts — routes
through `analysis/sources/source_registry.csv` (canonical 2026-05-24).

- New entries default to `epistemic_tier=3` (uncalibrated context-only). Do
  NOT assign tier 1 or 2 from narrative prior; promotion requires empirical
  backtest CSV at `analysis/sources/track_record/<class>/<source_id>.csv` +
  a grading-log entry summarizing N / hit rate / alpha.
- Use the CRUD library, not direct CSV edits:

```python
from tools.source_registry import SourceRow, add_source, update_grading

add_source(SourceRow(source_id="...", source_class="13f_filer", ...),
           evidence_summary="...", session_id="...")
```

- `pretool-source-registry-gate.py` enforces schema + audit-trail discipline
  (changes to grading fields require append to `source_grading_log.jsonl`).

## Intel decision questions that must be answerable

- What is the thesis, falsifier, and horizon?
- What is the asset's job: compounder, bottleneck rent, ballast, optionality,
  income, hedge, etc.?
- What is the best expression: common stock, starter, option, ETF, basket,
  waitlist, or explicit 0%?
- If the answer is no exposure, why does 0% beat a tiny starter?
- If a source event was early, specific, and tradable, what is the
  `## Source Conviction Disposition`?
- If a social, Substack, newsletter, or source-account claim is load-bearing,
  what is the `## Source Chain / Admission Check`?
- If the next proof event is earnings, customer acceptance, capacity
  energization, regulatory decision, or first revenue conversion, is it an
  entry gate or only a scale gate?
- If the user owns a large winner, is there a written trim/re-underwrite
  trigger before the next guidance or earnings reset?
- For supplier-class names: what is the named anchor customer's most recent
  capex guide direction (`peak | accelerating | flat | declining | mixed`)
  and 2026 envelope? (HLIT 2026-05-23 — buyer-side capex IS the demand
  denominator for equipment suppliers.)
- For "international / ROW diversification" claims: which axis does the
  filer's disclosure use (customer-count vs geographic-revenue vs reporting-
  segment)? Quote the actual definition before propagating. (HLIT 2026-05-23
  — "ROW +78%" was customer-taxonomy, not geographic.)

When an entity miss reveals a missing search prompt or checklist question, add
or update the prompt/checklist replay surfaces:

- `analysis/evals/prompt_checklist_registry.yaml`
- `tools/prompt_checklist_replay.py`
- `docs/prompts/upstream_search_prompts.md`

For Intel public-company work sourced from X/Twitter, Reddit, Substack,
newsletters, or named source accounts, entity files must include:

```markdown
## Source Chain / Admission Check

- source_claim_id: <stable local/source id>
- source_account_outcome: <starter|scale gate|entry gate|waitlist|avoid|re-underwrite>
- resolving evidence route: <10-K/10-Q/8-K, transcript, price artifact, DuckDB query, etc.>
```

The repo hook `.claude/hooks/pretool-source-chain-admission-gate.py` blocks
social/newsletter-driven entity writes that omit this section or its required
fields.

For misses or near-misses, append the durable admission-failure row with
`tools/append_admission_failure.py` (see [intel-gates-and-tooling.md](intel-gates-and-tooling.md)).

## Divergence-acknowledgment pattern (5/24 standard)

When a coverage-gap-scanner divergence flag hits an entity file and the
operator decides to hold conviction, the acknowledgment commit format
codified across the 21-name 2026-05-24 cohort is:

```
[entities] TKR — divergence ack +X.X%, <CONVICTION> held; <one-line finding>
```

The file gains four sections (in addition to existing content):

1. `## Conviction Divergence Acknowledged YYYY-MM-DD`
2. `## Workup Completeness YYYY-MM-DD` (attest load-bearing primary docs were fetched)
3. `## Bidirectional Falsifier YYYY-MM-DD` (downside re-entry + upside escalation triggers)
4. `## P0 Fetches Queued` (ONLY if turn budget exhausted mid-fetch; non-empty list forbids WATCHLIST per `buy-workup-terminal-state.md`)

`pretool-disqualification-required-gate.py` has an exemption (commit
`f6439ed1` 2026-05-24) for divergence-ack rework on entities with
`sizing_pct=0` AND `trade_stance ∈ {TRACKING, NO_POSITION}` — the body-text
"starter" / "deploy" scan skips when frontmatter confirms no deployment.
