---
name: entity-management
description: "Use when: entity dossier create/update (company, gene, person, drug, stock). intel→analysis/entities; else docs/entities. NOT literature synthesis (/research)."
user-invocable: true
argument-hint: [entity name - person, company, gene, drug, stock]
effort: medium
---

# Entity Management

Track durable knowledge about one entity with full provenance. The first job is to choose the repo-local entity surface and schema; wrong path/schema is worse than no file.

## First: Route By Project

Before editing, inspect the current repo and load its local rules:

- **`/Users/alien/Projects/intel` public companies / stocks:** use `analysis/entities/{TICKER}.md` or `analysis/entities/{TICKER}/index.md`. Read `docs/entity-evaluation-checklist.md`, `.claude/rules/conviction-template.md`, `.claude/rules/investments.md`, and [intel-entities.md](references/intel-entities.md) + [intel-gates-and-tooling.md](references/intel-gates-and-tooling.md) before material edits.
- **`selve` / personal health / genomics / general knowledge:** use `docs/entities/<category>/<entity-name>.md` with search-elevation frontmatter. See [generic-and-selve.md](references/generic-and-selve.md).
- **Unknown repo:** search for existing entity directories and templates first (`rg --files | rg '(^|/)entities/'`). If no local convention exists, use [generic-and-selve.md](references/generic-and-selve.md).

Do not create a second entity surface because search was lazy. **Existing entity files outrank new files.**

## Universal Rules

- Every load-bearing claim cites a source, database ID, local artifact, command output, or explicit derivation chain.
- Inferred claims are labeled `[INFERRED]`; unchecked claims are `[UNVERIFIED]`; corrected claims are `[CORRECTED]` and left visible.
- Do not copy claims between entity files without checking whether the source and date still apply.
- Cross-link related entities when the relationship is durable.
- If key facts are older than 6 months and the domain drifts quickly, flag them for refresh before relying on them.
- When a file is long, keep a compact top summary / key facts surface so future agents can answer obvious questions without rereading the whole dossier.

Primary sources include paper DOIs/PMIDs, ClinVar/gnomAD/OMIM/PharmGKB, FDA labels, CPIC guidelines, SEC/foreign filings, court records, government reports, and reproducible local data queries.

## Intel Public Companies — Hard Invariants & Quick Start

Use only in `/Users/alien/Projects/intel`. Full procedures, decision questions, 21-gate table, MCP/live-data rules, and divergence-ack format live in the reference files below.

```bash
# 1. Existence check FIRST (handles name-form / alt_tickers; exit 0 = update, exit 1 = create)
uvx python3 tools/entity_exists.py "<ticker or name>"

# 2. Onboarding & filing dossier before material ticker work
uv run python3 tools/onboard_ticker.py TICKER
uvx --with edgartools --with markdownify python3 tools/build_entity_dossier.py TICKER

# 3. One-pass preflight write gauntlet before Write/Edit on analysis/entities/*.md
uvx --with pyyaml python3 tools/preflight_entity_write.py \
    --file analysis/entities/TICKER.md --content-file /tmp/draft_TICKER.md
```

**Mandatory invariants (enforced by repo hooks):**
- **Flat vs folder reconciliation:** if both `{TICKER}.md` and `{TICKER}/index.md` exist, check `git log` + retired-field markers (`edge_score`, `E[24mo] =`, `.claude/rules/_archived/*`) and reconcile to one — never edit both.
- **Adversarial-first ordering:** run **`/disqualify TICKER`** (incl. named short-seller archives) → primary SEC/foreign-regulator verification → bull thesis for any NEW entity at RESEARCH/WATCHLIST/BUY with `sizing_pct > 0%` or flip from AVOID. Run **`/confirm TICKER`** before sizing UP an existing position at `sizing_pct ≤ 1.0%`.
- **Onboarding artifacts:** non-trivial BUY/HOLD/AVOID workups must include/refresh `## Historical Dilution Pattern`, `## Litigation History`, and `## Auditor` from `.scratch/onboarding/<TICKER>/`.
- **No archived score math:** never write `edge_score`, `asymmetry_score`, `convexity_score`, Kelly/Brier sizing, probability-weighted scenario tables, or `E[24mo]` from `[ESTIMATED]` inputs. Follow live repo docs for exact schema (`ai_relationship`, `conviction`, `trade_stance`, `sizing_pct`, `forward_signal`, `benchmark_expression`, `anchor_customer_capex_trajectory`).
- **Two-axis source grading & claim propagation:** third-party analyst/X/Substack/podcast/newsletter citations use `[citation_id=<slug>, artifact=<A1-F6>, claim=<A1-F6>]` (default `claim=C3` for forecasts) and must resolve in `research/iltb/claim_resolution/<source>.md` BEFORE propagating. Social/newsletter-driven entity files require `## Source Chain / Admission Check`.
- **Source registry:** register opinion sources via `tools.source_registry` (`analysis/sources/source_registry.csv`), defaulting to `epistemic_tier=3`.
- **Live data:** quote live prices via FMP `get_quote` → Stooq fallback with timestamp (never `datasets/prices/*.csv` as spot); recompute `mcap = spot × shares_outstanding`; cite 10-Q directly for biotech collab / insurers / banks / newly-listed revenue; `DESCRIBE` DuckDB tables before first query.
- **Subagent dispatch:** always embed the **SKELETON-FIRST CONTRACT** (write skeleton in first 3–5 calls, Edit findings incrementally, stop researching at 70% turns, return file path only) and the **terminal-state contract** (unfetched load-bearing primary doc ⇒ RESEARCH + `## P0 Fetches Queued`, never WATCHLIST).

## Selve / Health / Genomics / General Quick Summary

Path: `docs/entities/<category>/<entity-name>.md`. Include search-elevation frontmatter (`title`, `date`, `last_reviewed`, rich domain-vocabulary `tags`, `summary`) and confidence tiers (**T3** lab/guideline/DB-verified → **T2** multi-source → **T1** single-source → **T0** `[UNVERIFIED]`). Full frontmatter & markdown template: [generic-and-selve.md](references/generic-and-selve.md).

## References

| File | When to read |
|---|---|
| [intel-entities.md](references/intel-entities.md) | Full intel workflow: discovery/reconciliation, adversarial-first ordering, onboarding, schema, two-axis source grades, source registry, 10 decision questions, admission check, divergence-ack 4-section standard |
| [intel-gates-and-tooling.md](references/intel-gates-and-tooling.md) | Complete 21-row hook/failure-mode gauntlet table, regex/full-file scan gotchas, repo tools, gating skills, MCP servers, live data discipline, subagent skeleton-first & terminal-state contracts |
| [generic-and-selve.md](references/generic-and-selve.md) | Selve / health / genomics search-elevation frontmatter, T3–T0 confidence tiers, and generic entity markdown template |

## Git

- Do not mix entity edits with unrelated changes.
- Follow the current repo's commit convention. If none exists, use: `entities/<category>/<name>: <what changed>`.
- For intel divergence-ack commits the standard subject is: `[entities] TKR — divergence ack +X.X%, <CONVICTION> held; <one-line finding>`.
- For commits that delete or merge folder/flat splits, include an `Evidence:` trailer naming the stale-stub finding and active-maintenance contrast.
