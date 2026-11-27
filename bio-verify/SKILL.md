---
name: bio-verify
description: "Use when: hardcoded gene coords/ratios/constants need external check (Ensembl, ClinVar, gnomAD). NOT full variant interpretation (/life-science-research)."
argument-hint: "[file or glob] [--domain nutrigenomics|blood|hla|traits|carrier|pgx|all] [--fix] [--sweep]"
effort: high
---

# Bio-Verify — Hardcoded Biological Claim Verification

Systematic sweep of Python scripts and config files for hardcoded biological claims, cross-checked against authoritative APIs. Empirical error rate: ~10-15% of manually-entered constants have detectable errors. Coordinates and ref/alt alleles are the highest-error category. Config JSON files have higher error rates than scripts.

**This skill produces an audit report and, after the audit is complete, immutable
`VerificationEvent` records bound to the exact verified file bytes.** Fixes are
applied only if `--fix` is specified or the user confirms. Never write the
retired `bio_verify_state.json` store or treat a stale-evidence refresh as
verification of hardcoded constants.

**Reference files** (loaded on demand, not needed for dispatch):
- `references/known-issues.md` — 17 documented gotchas from prior audits
- `references/audit-history.md` — prior audit results table (~529 claims, ~13% error rate)

## Claim Taxonomy

Scripts and configs embed these claim types, ordered by verification priority:

| Type | Example | Verification source | Failure mode |
|------|---------|-------------------|-------------|
| **Genomic position** | `chr12:47879112` | `composite_variant_context` (gnomAD r4/dbSNP), `batch_verify_variants.py --inline`, `databases/hg38.fa` | Silent lookup miss — wrong position returns no data |
| **Ref/alt alleles** | `ref="C", alt="T"` | `databases/hg38.fa` (exact GRCh38 REF), `composite_variant_context` (gnomAD r4) | Silent lookup miss — wrong alleles never match VCF |
| **rsID ↔ position** | `rs2228570 → chr12:47879112` | `composite_variant_context`, `batch_verify_variants.py --inline` | Wrong variant entirely |
| **Gene coordinates** | `("chr9", 4985028, 5128183)` | `composite_gene_dossier` (Ensembl/HGNC) | Gene body not fully covered → exons missed |
| **Gene name** | `gene="BCMO1"` | `composite_gene_dossier` (HGNC/Ensembl) | Stale name (BCMO1→BCO1), wrong gene at locus |
| **Gene list membership** | `ACMG_SF_GENES = [...]` | `composite_gene_dossier`, `composite_disease_profile` (ClinGen/PanelApp) | Missing genes, extra genes, wrong version. Count can be coincidentally correct with wrong composition |
| **Disease association** | `"disease": "CPEO"` | MITOMAP, ClinVar, OMIM, `composite_disease_profile` / `composite_gene_dossier` | Wrong disease for variant/gene |
| **UPD / imprinting** | `"maternal_upd": "MODY"` | GeneReviews, literature | Wrong parent-of-origin → disease mapping |
| **Risk ratio / effect size** | `"3x risk"`, `"OR ~4.5"` | `composite_variant_context` (GWAS), `verify_claim` (Exa) | Inflated/outdated/wrong-population estimate |
| **Inheritance mode** | `inheritance="AR"` | `composite_gene_dossier`, `composite_disease_profile` (ClinGen/Orphanet) | XL misclassified as AR, etc |
| **Drug-gene interaction** | `"poor metabolizer"` | `composite_drug_profile`, `composite_gene_dossier` (CPIC/PharmGKB), BioMCP `get pgx`, FDA DDI tables | Wrong phenotype, outdated CPIC guideline |
| **Oncology variant** | `"oncogenic"`, `"V600E tier 1"` | BioMCP `get variant BRAF V600E` (OncoKB/CIViC/cBioPortal), `composite_variant_context` (CGI/COSMIC from MyVariant) | Wrong evidence level, missing therapy implications |
| **CGI drug association** | `"level A association"` | `composite_variant_context` (CGI field from MyVariant) | Wrong evidence level or tumor type |
| **COSMIC context** | `"high frequency in melanoma"` | `composite_variant_context` (COSMIC field from MyVariant) | Wrong tumor site or frequency |
| **Literature citation** | `PMID 28940476` | `verify_claim`, web search | Wrong PMID for claimed finding, sensitivity/specificity swapped |
| **Blood group antigen** | `Kell: K/k` | `composite_bio_search` / `composite_gene_dossier` (ISBT) | Wrong antigen assignment, missing alleles |

## Workflow

### Step 0: Parse arguments

```
/bio-verify scripts/modal_nutrigenomics.py           # Single file
/bio-verify scripts/blood_*.py                        # Glob
/bio-verify --sweep                                   # All scripts + configs with bio constants
/bio-verify scripts/trait_variant_panel.py --fix       # Verify and auto-fix
/bio-verify --domain blood                            # Only blood group claims
```

No arguments = `--sweep` (scan all `scripts/*.py` AND `config/*.json` for files containing bio constants).

### Step 1: Identify target files

**selve CWD:** If CWD is selve (has `docs/entities/genes/` and `src/selve/pgx.py`), see `references/selve-claim-patterns.md` for claim extraction patterns. Run `uv run python3 scripts/verify_pgx_consistency.py` first (12 local checks, no API calls).

If `--sweep`, find files containing hardcoded biological claims. **Scan both scripts and config JSON:**

```bash
# Scripts AND config files with variant dicts, gene lists, coordinate tuples, rsIDs
rg -l \
  -g '*.py' -g '*.json' \
  -g '!scripts/modal_utils.py' -g '!scripts/pipeline_stages.py' \
  -g '!scripts/pipeline_cli.py' -g '!**/__pycache__/**' \
  '(rs[0-9]{4,}|chr[0-9XY]+:[0-9]|"ref"|"alt"|ACMG|gnomAD|ClinVar|HDFN|severity|inheritance|"chrom"|"pos"|"gene")' \
  scripts config
```

Exclude: `modal_utils.py` (config only), `pipeline_stages.py` / `pipeline_cli.py` (DAG metadata), `*_benchmark.py` (test data), external catalogs (e.g., `expansion_hunter_catalog_grch38.json` — unmodified Broad catalog).

**Config files often have higher error rates than scripts** (blood_type_panel.json was 80% wrong in the 2026-03-21 sweep). Prioritize configs with coordinates.

### Step 2: Extract claims from each file

Read each target file. Extract hardcoded biological claims by scanning for:

- **Variant dicts**: Dicts with keys like `rsid`, `chrom`/`chr`, `pos`, `ref`, `alt`, `gene`
- **Gene coordinate tuples**: `("chr9", 4985028, 5128183)` — gene region definitions
- **Gene lists**: Lists/sets of gene symbols (usually UPPER_CASE, 3-10 chars)
- **Coordinate tuples/strings**: `chrN:NNNNN` patterns, `(chrom, start, end)` tuples
- **Disease associations**: `"disease": "..."` in variant/gene dicts
- **Risk/effect claims**: Strings containing `"Nx risk"`, `"~N% reduced"`, `"odds ratio"`, `"OR="`, `"RR="`
- **Classification constants**: `severity=`, `inheritance=`, `classification=`, `stars=`
- **Drug interaction claims**: `"poor metabolizer"`, `"intermediate"`, `"ultrarapid"`, CPIC levels
- **Literature citations**: PMIDs, DOIs, author-year references
- **Sensitivity/specificity claims**: Percentages attributed to papers

For each claim, record: `{file, line, type, claimed_value, context_snippet}`.

**Important:** Include actual data samples from the file (first 2-3 entries of any dict/list) in agent prompts. Schema descriptions alone produce wrong field-name assumptions.

### Step 3: Route claims to verification domains

Group extracted claims by verification method:

| Domain | Claims routed here | Primary MCP tools |
|--------|-------------------|-------------------|
| **coordinates** | positions, ref/alt, rsID mappings, gene regions | `composite_variant_context`, `composite_gene_dossier`, `batch_verify_variants.py --inline`, `databases/hg38.fa` |
| **genes** | gene names, gene lists, gene-disease associations | `composite_gene_dossier`, `composite_disease_profile` |
| **panels** | curated gene panel membership, ACMG-SF genes | `composite_disease_profile`, `composite_bio_search`, web search |
| **disease** | disease associations, UPD conditions, MITOMAP | `verify_claim`, `composite_disease_profile`, web search |
| **risk** | effect sizes, odds ratios, prevalence, sensitivity/PPV | `composite_variant_context`, `verify_claim` |
| **clinical** | ClinVar classifications, severity tiers | `composite_variant_context` |
| **inheritance** | AR/AD/XL mode claims | `composite_gene_dossier`, `composite_disease_profile` |
| **pgx** | drug-gene interactions, metabolizer status, CYP pathways | `composite_drug_profile`, `composite_gene_dossier`, BioMCP `get pgx <gene> recommendations` (CPIC/PharmGKB), FDA DDI tables |
| **oncology** | oncogenic classifications, therapy levels, somatic evidence | BioMCP `get variant <variant>` (OncoKB/CIViC/cBioPortal), `composite_variant_context` (CGI/COSMIC from MyVariant) |
| **citations** | PMIDs, DOIs, author-year claims | `verify_claim`, web search |
| **blood** | blood group antigens, HDFN risk | `composite_bio_search`, `composite_gene_dossier` |

### Step 4: Dispatch verification agents

Dispatch parallel subagents, one per domain (or batched if domains are small). Each agent gets:

1. The claim list for its domain (with file paths, line numbers, and actual data samples)
2. Instructions to use specific MCP tools (listed above)
3. Output format: verification table (see below)
4. Instruction to write results to `docs/audit/biomedical-fact-check-YYYY-MM-DD/<domain>-verification.md`

**Agent dispatch template:**

```
CRITICAL: Stop all searching by your 18th tool call and write your synthesis.

Verify the following {domain} claims from the genomics pipeline.
For each claim, check against the authoritative source using the MCP tools listed.

Claims to verify:
{claim_list_with_file_line_context}

For EACH claim, fill in this row:
| rsID/Gene/Item | Claimed value | Verified value | Match? | Source tool | Impact if wrong | Fix |

Use these MCP tools:
{tool_list_for_domain}

IMPORTANT:
- For coordinates: gnomAD r4 / `databases/hg38.fa` is the ground truth for GRCh38. Never compare hg19 dbSNP fields against GRCh38.
- For ref/alt: Always verify the GRCh38 reference allele. Strand inversions are common errors.
- For gene names: Check if the gene was renamed (e.g., BCMO1→BCO1). Old names aren't errors if the script's logic works, but flag for update.
- For gene lists: Check COMPOSITION not just count. A list can have the right count but wrong genes.
- For gene regions: Compare Ensembl gene body to claimed start/end. The claimed region should fully contain the gene.
- For citations: Verify the PMID/DOI exists AND matches the claimed content. Watch for sensitivity/specificity/PPV swaps.

Write your full report to: docs/audit/biomedical-fact-check-{date}/{domain}-verification.md
Include tool provenance (which MCP tool returned each answer).
```

**Parallelism:** Dispatch as many agents as needed — batch small domains together to keep total agent count reasonable. No fixed cap; use judgment based on MCP server load.

### Step 5: Collate results

After all agents complete:

1. Read each `docs/audit/biomedical-fact-check-YYYY-MM-DD/<domain>-verification.md`
2. Count: total claims checked, errors found, error rate by type
3. Categorize errors by severity:
   - **CRITICAL**: Wrong position or ref/alt → silent VCF lookup failure (data loss)
   - **HIGH**: Wrong gene list membership → false negatives in screening. Wrong disease association → incorrect clinical annotation
   - **MEDIUM**: Outdated gene name, imprecise risk estimate, wrong PMID, gene region partially truncated
   - **LOW**: Minor gene annotation (MCM6 vs LCT), acceptable shorthand, legacy nomenclature
4. Write `SYNTHESIS.md` with error summary, root cause analysis, and fix list

### Step 6: Fix (if requested)

If `--fix` or user confirms:

1. Apply fixes grouped by file (one Edit batch per file)
2. After fixing, run `ruff check --select F821,F601` on modified files
3. For coordinate/ref/alt fixes: verify the fix by running a re-verification agent to confirm new values are correct GRCh38
4. Commit with: `[curation] Fix N hardcoded bio constants — bio-verify audit YYYY-MM-DD` (citing the audit path in the commit body).

### Step 7: Re-verify fixes

After applying fixes, dispatch a lightweight re-verification agent to confirm each corrected value is actually correct. This catches transcription errors in the fix itself. Round 4 of the 2026-03-21 sweep found 0 errors in re-verification — fixes from MCP APIs are reliable, but the check is cheap.

### Step 8: Decision journal (if errors found)

If errors were found and fixed, write a decision journal entry:

```markdown
# Bio-Verify Audit YYYY-MM-DD

**Trigger:** /bio-verify sweep
**Scope:** N files, M claims checked
**Errors:** X found (Y% error rate)
**Error types:** [position: N, ref/alt: N, gene name: N, ...]
**Root cause:** [manual entry without cross-check, liftover errors, stale gene names, ...]
**Fix:** Corrected in commit [hash]
```

### Step 9: Emit exact-subject verification events

The retired state-file updater is fail-closed. After the audit exists and each
verified asset is at its final bytes, use the canonical producer. First inspect
the dry-run plan; then repeat the same command with `--apply`:

```bash
uv run python3 scripts/emit_hardcoded_constants_event.py \
  --asset scripts/generate_pgx_card.py \
  --audit-path docs/audit/biomedical-fact-check-2026-03-24/pgx-card-verification.md \
  --release-id 2026-03-24 \
  --claims-checked 12 \
  --operator-id codex-bio-verify-2026-03-24 \
  --model-id <actual-model-id>

# After checking the planned genesis/supersede relation:
uv run python3 scripts/emit_hardcoded_constants_event.py \
  --asset scripts/generate_pgx_card.py \
  --audit-path docs/audit/biomedical-fact-check-2026-03-24/pgx-card-verification.md \
  --release-id 2026-03-24 \
  --claims-checked 12 \
  --operator-id codex-bio-verify-2026-03-24 \
  --model-id <actual-model-id> \
  --apply
```

One invocation may repeat `--asset` for files covered by the same audit and
source-version evidence. The producer hashes each current asset, emits one
content-addressed event per file plus a terminating batch event, and advances
the manifest pointer through the typed callback. Do not hand-edit manifest
event IDs.

Finally run `just bio-verify-validate`, `just bio-verify-status --strict`, and
`just bio-verify-tier-audit`. For a sweep, also run `just bio-verify-queue` to
show the remaining exact-subject backlog.

## Known Issues Summary

17 documented gotchas in `references/known-issues.md`. The critical ones for dispatch:

- **hg19/GRCh38 confusion** (#1, #8): dbSNP fields in MyVariant can return hg19; use gnomAD r4 (`composite_variant_context`) and `databases/hg38.fa` for GRCh38 ground truth. Assembly confusion is the #1 error type.
- **Gene list composition** (#6): Count can match with wrong genes. Always verify composition.
- **Config > script error rate** (#7): Config JSON files (especially with coordinates) have higher error rates.
- **Effect allele AF convention** (#17): Some scripts track effect/archaic allele AF, not gnomAD alt AF. Check convention before flagging.
- **CPIC API over web search** (#11): Use `api.cpicpgx.org` directly for PGx pairs. Web search is unreliable here.
- **GenCC via API only** (#12): Web search fabricates GenCC classifications. Use `curation_gene_validity` or `thegencc.org`.

Full list with examples and workarounds: `references/known-issues.md`

## Stale-Absence Detection

When verifying claims against APIs, distinguish three outcomes:

| API response | Action | Rationale |
|---|---|---|
| **Value matches config** | Verify, maintain current tier | Normal concordance |
| **Value contradicts config** | Set `conflict: true` on claim, warn immediately | Active disagreement needs resolution |
| **404 / entity not found** | Set `status: refuted`, payload: "entity removed from source" | Source removed the entry — likely sequencing artifact or reclassification |
| **Timeout / server error** | Log warning, preserve current status and tier | Transport failure ≠ data invalidity |

This prevents the blind spot where a database removes a sequencing artifact and bio-verify silently preserves a stale Tier 2 state.

When `--sweep` encounters a 404 for a previously-verified entity:
1. Check a second source (myvariant → ClinVar, or vice versa) to confirm removal
2. If both return 404: mark `status: refuted` with `refutation_source` and date
3. If only one returns 404: mark `conflict: true` and flag for human review

## Complementary Checks

Bio-verify checks **data correctness** (are biological constants accurate?). Two complementary systems check **logic correctness**:

- **Canary gate** (`just canary` in genomics) — runs sentinel variants through `auto_classify()`. Run it explicitly after editing `variant_review_rules.py`, `lr_combiner.py`, `vcep_*.py`, `population_benign.py`, or `config/vcep_*_specifications.json` (pre-commit only triggers on a narrow path regex).
