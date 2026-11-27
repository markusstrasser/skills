# Entity Management — Intel Write Gauntlet, Tooling, MCP, and Subagent Contracts

> Moved faithfully from `entity-management/SKILL.md`. Consult before writing `analysis/entities/*.md`, calling intel tools/MCP servers, or dispatching subagents on ticker workups.

## Failure-mode replay surface

The hook fleet enforces these on Write/Edit to `analysis/entities/*.md`.
Read this list before dispatching a workup — it saves a round-trip per BLOCK.

**Before any entity write, run the gauntlet in ONE pass** instead of discovering
blocks one Write at a time (the 2026-06-01 5-bounce session). Draft to a temp
file, then:

```bash
uvx --with pyyaml python3 tools/preflight_entity_write.py \
    --file analysis/entities/TICKER.md --content-file /tmp/draft_TICKER.md
```

It auto-discovers and runs every live gate below from `settings.json` (so it can
never drift from the fleet) and returns the complete missing-list. Exit 0 =
clears the gauntlet. See `docs/entity-write-gauntlet.md`.

| Failure mode | Triggering incident | Hook / rule | What the file must include |
|---|---|---|---|
| Bull thesis before adversarial sweep | ATOM/EOS.AX/IQE.L 2026-05-23 | `pretool-disqualification-required-gate.py` | `disqualification_sweep:` frontmatter block |
| WATCHLIST as turn-budget fallback | ALAB 2026-05-10 (+48% in 14d) | `pretool-watchlist-completeness-gate.py` + `buy-workup-terminal-state.md` | `## Workup Completeness` attest OR convert to RESEARCH with `## P0 Fetches Queued` |
| One-sided downside-only WATCHLIST trigger | ARM 2026-05-07 (+25.7% in 15d); ALAB/ASTS/RKLB/PL cohort (+22–64% in 14d, 2026-05-24) | `pretool-asymmetric-falsifier-gate.py` — **BLOCK** mode as of 2026-05-24 (was WARN); subagent prompts must state this so the bidirectional falsifier is treated as required, not optional | `## Bidirectional Falsifier` with both downside re-entry AND upside escalation |
| Stale conviction vs tape | 21-name cohort 2026-05-24 (+15–42%) | `/divergence-update` skill + `tools/coverage_gap_scanner.py` (divergence scan) — no pretool hook | `## Conviction Divergence Acknowledged` section |
| AVOID/WATCHLIST without observable falsifier | (many) | `pretool-falsifier-required-gate.py` | concrete price / % / event / ISO date in falsifier section |
| Sycophantic same-session conviction flip | (multiple) | `pretool-unevidenced-flip-gate.py` (persisted unevidenced flips); in-chat same-session flips are instruction-level only per `.claude/rules/stance-stability.md` (`pretool-conviction-flip-gate.py` was never built — archived) | `## Stable View` section on second flip |
| Probability-weighted scenario tables / `E[X]` math | SNDK folder 2026-05-25, ARM 2026-05-22 | `pretool-evidence-quality-gate.py` | prose scenarios + bidirectional falsifier + plain operator call |
| AI-compute bear thesis with no denominator mechanism | ARM 2026-05-22 | instruction-level (the `pretool-ai-compute-bear-mechanism-gate.py` shadow hook was removed; discipline now lives in the workup, not a gate) | named denominator attack (agent ROI plateau, energy ceiling, named customer substitution, regulatory cap, etc.) |
| Supplier-class file with no anchor-customer capex check | HLIT 2026-05-23 | `pretool-anchor-customer-capex-trajectory-gate.py` | `anchor_customer_capex_trajectory:` frontmatter (or override section) |
| "ROW / international" claim without axis-definition quote | HLIT 2026-05-23 | `pretool-taxonomy-axis-gate.py` | inline-quote of filer's actual axis definition |
| Third-party analyst forecast cited as `[A1]` | Patel IltB 2026-05-18 | `pretool-claim-propagation-gate.py` | `research/iltb/claim_resolution/<source>.md` first; two-axis citation form |
| `[B2]` aggregator in primary-source-mechanism evidence box | (2026-05-10 finding #5) | `pretool-aggregator-in-load-bearing-section.py` | `[A1]` SEC / foreign-regulator filing for load-bearing claims |
| Stale entity vs recent news | META 2026-05-15 layoff miss | `pretool-recent-news-scan-gate.py` | `## Recent News Scan` section with 30d WebSearch/Exa output — never copy a prior scan section verbatim; always write a fresh scan dated today (NVDA 2026-05-24 stale-date recurrence) |
| Missing source-grade tag on factual claim line | (recurring) | `pretool-source-grade-line-linter.py` (shadow, 51 fires/14d) | inline `[A1]`-`[F6]` or `[DATA]` on factual claims |
| Live blocker (Form 4 / CFPB / dilution / covenant) gone stale | (recurring) | `pretool-live-blocker-freshness-gate.py` | refresh evidence or remove the "live blocker" framing |
| Falsifier trigger HIT without disposition | (recurring) | `pretool-falsifier-disposition-gate.py` | same-file `## Disposition` section explaining hold/flip/exit |
| Material adverse risk surfaced without conviction review | (recurring) | `pretool-material-risk-conviction-review.py` | `## Conviction Disposition` block addressing the new risk |
| Near-term tape-risk silent on high-convexity no-buy | (recurring) | `pretool-near-term-tape-risk-gate.py` | `## Near-Term Tape Risk` section |
| Insurer/bank FCF cited like product company | (recurring) | (instruction-level) | use owner earnings, not FCF, for financial-sector names |
| PEG / forward-P/E on cyclical | (recurring) | (instruction-level) | through-cycle EPS / P/B / EV-Sales for cyclicals |
| Stale analyst target from corporate action | POWL 2026-04-26 (3:1 split) | `data-freshness-corporate-actions.md` | refreshed target with cache-date inline citation |

### Known regex collisions and full-file scan behavior

`pretool-disqualification-required-gate.py` `DEPLOYMENT_INTENT_RE` historically
matched the bare word `starter`, colliding with the Near-Term Tape Risk
route-label "Starter / option / waitlist / 0% route:" (2026-05-24 finding).
**FIXED:** the regex now uses `starter(?!\s*[/,(])`, which excludes the
route-label form, AND the gate bypasses pure-coverage frontmatter
(`sizing_pct: 0` + `trade_stance ∈ {TRACKING, NO_POSITION}`). The "Starter /
…" label form no longer trips it, so the "Exposure route" rename workaround is
no longer required (the rename remains harmless). Still avoid the literal
phrase "starter position" / "starter add" in a NO_POSITION file — those forms
(no `/,(` after `starter`) still match by design.

The gate scans the **full post-edit content**, not just the diff. A pre-
existing "starter" or "deploy" token elsewhere in the file blocks unrelated
section appends (SMTC 2026-05-24). When dispatching a subagent to append to
an existing file, instruct it: if `disqualification_sweep:` frontmatter is
absent and any of `{starter, deploy, size into, monday open}` appears
anywhere in the file body, run `/disqualify TICKER` first or rename the
pre-existing tokens before attempting any Edit.

## Tooling and APIs

Repo-local tools that touch entity files. Prefer these over ad-hoc scripts;
they handle path discovery, frontmatter, and provenance correctly.

| Tool | Purpose |
|---|---|
| `tools/onboard_ticker.py TICKER` | Initial dossier setup: fundamentals, dilution, litigation, auditor under `.scratch/onboarding/<TICKER>/` |
| `tools/build_entity_dossier.py TICKER` | Parse 10-K/10-Q/8-Ks into `analysis/dossiers/TICKER/filings/` via edgartools |
| `tools/build_entity_file.py` | Scaffold a new entity file with current frontmatter contract |
| `tools/onboard_from_primary_source.py --source themes --execute` | Auto-extract foreign tickers from substacks/themes; pipes through `onboard_ticker.py` (closes ABF/CCL +471% foreign-listing coverage gap) |
| `tools/source_registry.py` | CRUD library for `analysis/sources/source_registry.csv` (atomic registry + grading-log appends) |
| `tools/append_admission_failure.py` | Durable miss/near-miss row for admission-failure log |
| `tools/coverage_gap_scanner.py` | Daily cron (6 scans): boom-miss, rocket-exit, theme-mention gap, divergence, foreign-listing, cycle-inflection |
| `tools/high_convexity_replay_lanes.py` | Validate `analysis/high_convexity_replay_lanes.csv` (rejected-name anti-portfolio, survival options, weird-enabler lanes) |

### Skills that gate or assist entity work

- **`/disqualify TICKER`** — adversarial Phase 1 (mandatory before BUY/RESEARCH/WATCHLIST with sizing > 0). Confirm the sweep includes named short-seller archives (Muddy Waters, Grizzly, Hindenburg, SCAS, Bonitas, Citron, Spruce Point, Wolfpack, J Capital, Culper); IQE.L/EOS.AX 2026-05-23 — Grizzly short report + ASIC penalty + going-concern note surfaced only on Round 4 because the first-pass sweep skipped the short-seller stream
- **`/confirm TICKER`** — symmetric upside Phase 1 (before sizing up at ≤ 1.0%)
- **`/asset-decision TICKER`** — full 7-phase orchestrator wrapping the above
- **`/social-thread`** — pasted social/substack/reddit pipeline (8 steps incl. generator extraction)
- **`/ingest-article`** — pasted trade-press pipeline (6 steps)
- **`/thesis-check TICKER`** — adversarial stress-test of existing thesis vs local datasets
- **`/forecast TICKER`** — 3-layer forecast packet (breakeven prob, reference class, options-implied, prediction markets)
- **`/standalone-asset TICKER`** — suppress portfolio anchoring for fresh-look evaluation
- **`/x-api`** — pay-per-use X/Twitter v2 client (probe / pull, $100/mo cap). Use for monitoring curated finance accounts; outputs digest with ticker-coverage delta against `analysis/entities/`. Required env: `X_API_BEARER_TOKEN`. Pattern: `python3 ~/Projects/skills/x-api/scripts/pull.py --config .claude/config/x_curated_accounts.json --tracked-tickers-file /tmp/intel_tracked.txt --themes-dir analysis/themes`.

### MCP servers (`.mcp.json`)

- **`duckdb`** — read-only SQL against `intel.duckdb` (~590 views). Always
  `DESCRIBE table_name` before first query — column landmines exist even in
  documented tables.
- **`fmp`** — real-time quotes, profiles, financials. Rate limit: 4 quotes
  then 402. Use `company_profiles` view (Yahoo Finance snapshot) for fundamentals;
  reserve `get_quote` for one-at-a-time intraday checks.
- **`intel-theses`** — query the thesis graph at `intel/indexed/theses.duckdb`.
  Tools include `entry_readiness(file_path)` (12-axis Closure FSM),
  `monitoring_state(file_path)` (6-axis), `evidence_for_thesis`,
  `contradictions`, `stale_theses`, `belief_history`. Read-only.
- **`intelligence`** — `resolve_entity`, `search_entities`, `find_connections`,
  `get_dossier`, `flag_anomalies`.
- **`corpus`** — local scientific corpus store (`corpus_lookup`,
  `corpus_graph_query`, `corpus_annotations_query`, `corpus_ingest`,
  `corpus_dashboard`). Read-only for annotations. Attestation is automatic:
  each repo's mutation gateway emits to corpus via a transactional outbox when
  a verdict/cert/contradiction is written — no agent ritual. (The old v1
  `record_verdict` + `corpus_attest` two-call flow is retired.)
- **`research`** — Semantic Scholar paper discovery, claim verification,
  preprint surveillance, deep research.
- **`exa` / WebSearch** — web search tiers. Default to Exa for cheap
  recency; `deep_research` (research MCP) for multi-source synthesis.

### Live data discipline

- **Live price queries:** ALWAYS query FMP `get_quote` first → Stooq fallback
  on 402. Never quote `datasets/prices/*.csv` as if current — it's overnight
  end-of-day. State the timestamp on every quote.
- **Mcap from `profiles.csv`:** stale by fetch date, not spot-current. Re-
  derive `mcap = spot × shares_outstanding` for high-stakes paths.
- **FINRA short interest:** `high_short_interest` view is Finviz top-2400
  scrape only. For our universe use `read_csv('datasets/finra_short_interest/shrt*.csv', delim='|', union_by_name=true)`.
- **Substack body fetch:** `substack.sid` is HttpOnly — run
  `tools/substack_auth_diagnostic.py <pub> --probe-slug <real-paywall-post>`
  before scraping. If wrong account, use Chrome MCP `fetch('/api/v1/posts/<slug>')`
  with `credentials: 'include'` from page context; strip image/iframe URLs
  before returning across MCP boundary (auth tokens trigger the filter).
- **Revenue claims for biotech with collab accounting / insurers / banks /
  newly-listed:** `profiles.csv` is structurally unreliable. Cite the 10-Q
  income-statement line directly with SEC accession.

## Subagent dispatch contract for entity workups

When dispatching researcher / general-purpose subagents to build or refresh an
entity file, include the **skeleton-first contract** in the dispatch prompt
(per `.claude/rules/subagent-skeleton-first.md` — LITE 2026-05-15 failure
mode: agent found primary fact but exited without writing file):

```
SKELETON-FIRST CONTRACT:
1. Within first 3-5 tool calls: Write the file skeleton (frontmatter only +
   empty sections). Use Write tool. Don't research first.
2. Append findings via Edit as research returns.
3. At 70% of turn budget, STOP researching and write final synthesis.
4. Return the file path. Not contents. Not a summary. Path.
```

For divergence-ack rework specifically, the four-section contract is also
required (`Conviction Divergence Acknowledged` + `Workup Completeness` +
`Bidirectional Falsifier` + `P0 Fetches Queued`).

For BUY-workup specifically, the **terminal-state contract** binds (per
`.claude/rules/buy-workup-terminal-state.md`): if any load-bearing primary
doc is "located but not fetched" within turn budget, terminal state is
RESEARCH with `## P0 Fetches Queued`, NOT WATCHLIST.
