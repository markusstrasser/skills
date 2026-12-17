# Research Tool Routing

Use this reference when the source route is unclear or retrieval fails. Discover tools available in the current session and read their schemas; the names below identify capabilities, not a guarantee that every tool is installed. A known primary source can be read directly without a search pipeline.

## Route by evidence need

| Need | Preferred route |
|---|---|
| Prior work or personal context | Relevant local files, configured knowledge search, or saved corpus; avoid redoing a completed pass |
| Factual source discovery | Exa, then the built-in WebSearch if the first source is missing or contested |
| A claim to verify | Primary source or official database; `verify_claim` can locate supporting evidence |
| Academic literature | `search_papers`, verify metadata, then primary full text; [paper evidence checks](paper-evidence.md) |
| Recent publications | `search_papers` with `published_after`/`published_before` (S2, OpenAlex and alphaXiv honour them; EuropePMC does not), then check dates in the primary record; Exa `category:"publication"` only when accepted by the current schema |
| Recent biomedical preprints | `search_preprints` if available, or the server's own dated records; read its `complete` and `scanned`/`total_in_window` fields before treating no hits as none |
| UniProt / gnomAD / ClinVar / PDB facts | Query the relevant database; paper search returns papers about the database |
| Citation stance | scite `search_literature` if available; inspect the supporting/contrasting source papers |
| Patents / grants / trial or device records | The authoritative register; configured scite tools can assist discovery |
| New developments in a tracked field, including ML, biology and sequencing providers | [Frontier for agents](#frontier-for-agents). For starred repos use `frontier feed --lens NAME`. |
| Existing papers and prior work | `frontier find --no-refresh "one question" "a separate question"` searches the local index. Coverage varies by source. Extend with targeted primary searches. |
| Paper appendices, caveats, failure modes, hyperparameters, or official code repos (arXiv / alphaXiv) | `frontier read <id> [--caveats] [--code] [--section 3,appendices --max-chars 4000] [-q "..."]`: fetches once (HTML or PDF, no model call), extracts GitHub/GitLab/HF repo links from raw HTML hrefs outside References, emits `doi 10.48550/arXiv.<id>` for scite/`traverse_citations`, and surfaces limitation/failure/hyperparameter sections and passages |
| What an ML/CS field did in the months the model's training covers thinly | `frontier survey --lens <name>` (the index since 2025-12-01 plus papers citing the lens's exemplars, screened and ranked; minutes, run it under `bgrun`) |
| What ML is talking about right now, in any field | `frontier hot [--days 14] [--source arxiv,hn,af,reddit]`: the most discussed works of the window with no lens, query or model call, each ranked by its standing at the place that discussed it most. Run it before assuming a field is quiet: it surfaces work no lens covers |
| Who builds on or disputes a paper, in the citing authors' words; what a set of papers share | scite, after `read`, `find`, `scan`, or `survey` (an agent-side MCP server; `read`, `scan`, and `survey` emit DOIs `10.48550/arXiv.<id>`): `citation_graph` with `direction="in"` and `include_snippets=true` returns the citing papers and their citing sentences; `citation_dynamics` on a list of DOIs returns the references they share, co-citation and co-authorship. Papers of the last months have few indexed citations, and it says so (`low coverage`) |
| What the operator bookmarked on X lately | `frontier bookmarks [--lens <name>]` screens the newest sync; read the store itself when recall matters |
| News or events | Date-anchored news search and the original source; distinguish publication date from event date |
| Structured entity enrichment | Exa deep search and `outputSchema` if supported; retain per-field source pointers |
| Broad, multi-hop question | A configured Parallel/deep-research tool can help; exact-source questions usually start with targeted search |
| API or framework details | Current official documentation or a configured documentation tool |

The web preference is Exa, then the built-in WebSearch. Using two engines does not establish independent evidence: trace whether their sources share an upstream source. Historical routing experiments and spending observations are in [tool-history.md](tool-history.md); they are not current performance guarantees.

## Frontier for agents

Pick a lens with `frontier lenses`. Use `bio` for a broad survey, `synthoria` for genomes and blood testing, `bio-multiomics` for assays or `bio-providers` for services. Comma-separated lenses share retrieval. Match the window to the question.

Share the scan JSON across agents. Check `lenses[].arxiv_coverage` and warnings before claiming recent coverage. `OAI + Atom` covers new papers and cross-lists through the listing day. Revisions depend on the OAI snapshot. Report partial windows. Avoid parallel retries or repeated `--fresh` scans during a cooldown. Frontier, Research MCP and the citation verifier share the same arXiv request budget on this account.

On a timeout or rate limit, run `frontier limits` for local cooldowns and the last transient failure by provider. `ready` means a request may proceed. Verify coverage from the scan itself. During a cooldown use cached results or an independent source and state any remaining gaps. The scheduled refresh resumes incomplete journal and Reddit windows.

To audit a shortlist from a large scan, run [`frontier spotcheck --scan FILE --lens NAME --sample 5`](/Users/alien/Projects/frontier/README.md#check-what-the-shortlist-left-out) before reading ranks. It mixes the displayed items with a repeatable sample of candidates hidden across the report. Judge them on the same question, then reveal rank or screening status with `frontier miss URL --scan FILE --lens NAME --dry-run`. This tests selection within the saved pool. Check missing sources separately.

The `bio` group includes three watches. For a focused scan combine any with `synthoria`. Check **all** watch candidates, including rows below the visible limit.

- `bio-tools` covers model announcements, GitHub projects and software versions. Read the passage to identify the model evaluated. Inspect `pin_checks` against genome-engine by default or pass `--project NAME` for a different repo. Cached alerts can predate the scan window. Check versions and compatibility before suggesting a change.
- `bio-development` covers selected merged PRs, development branches and benchmark changes. Compare revisions to avoid counting one change twice. Verify inclusion in a release.
- `bio-data` covers datasets, reference data and registry updates. Check `date_kind`, access and version at the source. See [coverage and limits](/Users/alien/Projects/frontier/README.md#software-and-model-announcements).

For service terms and reference changes, inspect `page_checks` in `bio-providers` and `bio-data` separately from candidates. Check `previous_check`, `changed` and `changes` for the latest before/after passages. Compare the timestamps with the requested window. A first check establishes a baseline. Inspect the PDF visually if only its bytes changed. Verify terms on the linked page. For recent genomics papers check archive warnings and full candidate lists. An identifier date is approximate. [30-day replay](/Users/alien/Projects/frontier/docs/bio-agentlogs-replay.md)

For a release alert, use `pin_checks[].declaration` to locate the consuming manifest entry. A catalog and its enclosing tool can have different versions. In a miss audit, `matched_url` can identify another view of the same revision. Treat `related_urls` as leads only. Match service pages by exact URL before inferring which decision is affected.

For files pinned to a release, inspect `bio-tools` → `asset_checks` even when the version is unchanged. Compare the expected digest, observed metadata and last change date. Only `matched` verifies the pinned SHA-256 against the publisher's metadata. Size alone leaves the content unverified. Check warnings for incomplete coverage.

Read `revisits` in `bio-genomics` and `synthoria` for earlier work surfaced by recent changes to configured decision topics. Distinguish commit time, index date and verified publication date. For uncovered topics, translate the new question into research terms and run `frontier find --no-refresh --source medrxiv,biorxiv -k 5 "question"`. [Worked examples and limitations](/Users/alien/Projects/frontier/docs/discovery-experiments.md)

When a direct search uncovers a material public URL missing from the report, run `frontier miss URL --scan FILE --lens NAME --note "why it mattered"` against the saved JSON. Include `--date YYYY-MM-DD` when known and `--source FEED_URL` for a specific scoped feed. GitHub releases and PyPI versions infer their feeds. Preserve unknowns and check `pin_alerts`. Review recurring gaps with `frontier miss --list --lens NAME`. [Stage definitions](/Users/alien/Projects/frontier/README.md#audit-a-manual-discovery)

```sh
scan_dir=$(mktemp -d)
frontier scan --lens synthoria --hours 168 --no-screen --json > "$scan_dir/scan.json"
jq '.lenses[] | {lens, works, ranked, primary_shown, additional_shown, shown, warnings, missing_scores}' "$scan_dir/scan.json"
jq -c '.lenses[] | .lens as $lens | .candidates[] | select(.shown) |
  {lens:$lens, title, url, doi, pmid, date_kind, date, article_date, rank, stream, stream_rank, topic, screen_status}' "$scan_dir/scan.json"
```

- Reuse the file for the same window and lenses. Give other agents its absolute path and distinct questions. Look beyond `shown` when needed. Keep `rank` separate from `stream_rank`. A displayed `stream` marks an extra project, cross-field, evidence or release lead. Check `screen_status` for disabled, missing or bypassed screening. Only scored entries have a numeric score.
- Check `project_input`, `project_topics` and `cross_field_search` before assuming the current experiment was covered. Repeat `--question "…"` for active questions absent from the committed project files. Set `--stream-limit 1` for a shorter list or 0 for primary-only. [Selection rules](/Users/alien/Projects/frontier/README.md#additional-discovery-results). Flag degraded coverage and search the affected sources directly when material.
- Match the original URL for a revision. The DOI can span versions. `date_kind` distinguishes discovery events from publication. Check `article_date` and the primary record. Confirm vendor terms against a current order page or written quote.
- Treat `source_text` as a lead. Search local paper bodies with `frontier find --corpus-only "distinctive terms"`. Read a cached paper with `frontier read DOI -q "question"` or `frontier read pmid:NUMBER`. On a miss, check the [canonical corpus](../../corpus/SKILL.md) and primary sources. Verify methods, denominators and limitations before relying on a result.

See [Frontier's agent workflow](/Users/alien/Projects/frontier/README.md#agent-workflow) for output details.

## Cost and breadth

Prefer a targeted source search for a focused question. Large autonomous research calls can fan out far beyond the visible request; inspect current pricing and effort options before selecting one. For a justified deep-research call that accepts a reasoning-effort setting, use `medium` or `low` unless the question specifically needs more. Do not invoke a paid service merely to fill a workflow slot; follow the user's existing spend authorization.

For a precise number, read the primary database or the paper's table; `verify_claim` checks a number you already have. Old tool tables, costs and benchmarks are in the historical reference.

## Retrieval recovery

A failed or hanging backend says nothing about whether the paper exists or what its results mean. Switch early after repeated transport failure; do not perform multiple rounds of the same unsuccessful route. Keep the evidence-access limit visible.

- A page that refuses the fetch (403, an anti-bot wall, a login) is a missing copy of a secondary source, not an unread work. Before reporting anything as unread, search for the work the page is about by its name, method or authors (`search_papers`, with `backend:"alphaxiv"` for ML; `frontier find`). On 2026-11-23 two Zhihu posts on an RL method returned 403 and it was reported unread; one alphaXiv search for the method's name then found the ICML paper.
- If S2 is failing, try an available alternate academic backend such as OpenAlex, or a primary PubMed/publisher/arXiv record. Verify the accepted argument with the current schema.
- Read `fetch_paper`'s `text_source`, `metadata_warning` and `quality_status` fields. Full text came from a parse when `text_source` starts with `parsed.`; `pymupdf_raw:` is the degraded last resort. A `quality_status` of `failed` or `degraded`, or a `retraction_check` other than `complete`, means the retraction status is unknown, not clean.
- A download error lists every source tried and why it failed. If every source fails the same way, or the error names a missing module or parser, the tool is broken: report it as a tool defect and do not record the paper as paywalled. From 2026-09-23 to 2026-10-14 a missing dependency made every fetch fail as "Could not download PDF", and no agent noticed (see [known issues](known-issues.md)).
- Check that fetched text is the paper you asked for (title, authors) before using it. Since 2026-10-14 the downloader rejects PDFs that show neither the DOI nor the registered title; scans and DOIs without a Crossref title still pass unchecked.
- For a PMCID, EuropePMC's public full-text endpoint is `https://www.ebi.ac.uk/europepmc/webservices/rest/<PMCID>/fullTextXML`. PubMed's full-text links and EuropePMC's `fullTextUrlList` can reveal institutional or green-OA copies absent from the downloader's first result.
- To discover those links from a PMID, inspect `https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID:<PMID>%20AND%20SRC:MED&resultType=core&format=json`.
- Prefer an accessible official repository or publisher copy. A configured crawler may retrieve public text when the ordinary downloader fails. Save the accessed text and its source URL when it becomes evidence.
- For genuinely restricted full text, use institutional access only within the user's authorization or report the limit. Do not purchase a paper or treat an access-control challenge as permission to bypass it.

For AI/ML and other arXiv topics, where S2 keyword search often returns nothing, use `search_papers` with `backend="alphaxiv"`: full-text keyword search whose hits carry page-numbered match snippets, with inclusive `published_after`/`published_before` bounds. Use `alphaxiv_embedding` for plain-language semantic queries. The pools are fixed server-side, at about 25 and 15 hits.

For dated arXiv searches, verify the returned dates and query semantics. Historical Exa date-filter leakage and arXiv OR-group failures are recorded in [known issues](known-issues.md). A noisy result set can be a malformed or ignored query, not a negative scientific result.

The [historical retrieval ladder](tool-history.md#fetch_paper-failure-recovery--green-oa--cloudflare-retrieval-ladder) preserves the 2026-07-04 green-OA incident and exact provider-specific observations. Read it only when that recovery path applies.
