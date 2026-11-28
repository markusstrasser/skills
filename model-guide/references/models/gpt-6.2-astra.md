# GPT-6.2 Astra

Flagship model for complex coding, repository review and quantitative reasoning.

- Exact ID `gpt-6.2-astra`. Use `llmx chat --subscription -m gpt-6.2-astra -e low` for a small job.
- Standard API pricing per million tokens is $8 input, $0.40 cached input and $40 output. Above 272K input tokens, input and cache rates double and output costs 1.5× for the full request.
- The API has a 1.05M context window, 922K maximum input and 128K maximum output. The local Codex catalog declares a 272K window. Keep existing workload limits unless tested.
- API effort ranges from `low` through `max`. llmx maps `none` and `minimal` to `low`. Use Responses for tool calls, and preserve the stable message prefix across turns.
- Codex subscription smoke-tested 2026-11-18 at `low` and Standard speed with the bundled CLI. Workload quality and paid API execution need their own verification.
- **Repo-scale blind head-to-head audit evidence (2026-11-28, single repo `genomics` at `f71815f42b`, `codex exec -s read-only -m gpt-6.2-astra -c 'model_reasoning_effort="max"'` on Codex subscription = $0, n=1 repo / 2 tracks — directional per Principle 8):**
  - Track H1 (Donor Spine, Clinical Panels, PGx): **7 source-verified novel defects** (0 FP, ~29 min, 416K tokens). Matched Neon's 7 total, with only ~3 overlapping. Uniquely caught two severe donor-safety/export defects Neon missed: unredacted PharmCAT `raw_views` shipping withheld `G6PD Normal` + rasburicase text inside donor-exported `bundle.json`, and `generate_pgx_card.py` ignoring `bundle.decisions` lifecycle suppression so retracted `CYP3A5` still emitted tacrolimus dosing.
  - Track H2 (45 modules: Noncoding/DL, SV/Paralog/HiFi, Interpretive/GWAS/Microbiome): **14 source-verified novel defects** (0 FP, ~26.5 min, 462K tokens) vs Neon's 23 in ~14 min; only **~3.5 of ~34 unique defects (~10%) overlapped**.
  - **Observed strength profile:** Slower and narrower than Neon on broad multi-dozen-file sweeps, but **exceptionally dense, surgical, and original on subtle domain-model semantics and security/export boundaries** (mitochondrial multi-ALT shared-substitution summing `0.600+0.398→0.998`, phased-MNV synonymous AlphaMissense false missense, HiFi replacement matching a pure insertion at score `1.0`, unchanged-base BED padding, Shannon/Simpson `0.0` at 0 species). Also showed strong epistemic calibration (refused to count a verified `vendors/SVEN` crash in its severity tally because deployed image bytes couldn't be verified inside the read-only sandbox).
  - **Cross-lab takeaway:** Because Astra `max` and Neon overlapped on only ~10–25% of verified defects (both at 0% FP), pairing them on consequential code/science audits finds largely disjoint defect classes rather than duplicating work.

[OpenAI model card](https://developers.openai.com/api/docs/models/gpt-6.2-astra) · [Migration guide](https://developers.openai.com/api/docs/guides/latest-model)
