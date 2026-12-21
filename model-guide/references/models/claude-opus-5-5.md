# Claude Opus 5.5: exact-id lane

Default Claude from 2026-09-22 to 2026-12-21, when [Opus 5.6](claude-opus-5-6.md) replaced it at the same price. The `opus` alias no longer reaches it. Launch scores: [BENCHMARKS.md](../BENCHMARKS.md); system card: [opus-5-5-system-card.md](../opus-5-5-system-card.md). Earlier versions of this file are in git.

**Why `claude-opus-5-5` stays on the allowlist:**

- **It takes work Opus 5.6 refuses:** cryptography, number theory, complexity theory and LLM pretraining. It has a narrower cryptanalysis classifier of its own, plus one for certain accelerator kernels.
- **It is the newest Opus on Antigravity** (`agy models`, 2026-12-21).
- **It still scores higher on some work:** GDPval-AA (1866 vs 1766), AA-Briefcase (1789 vs 1758), PhysicianBench (68.8 vs 57.8), and ProgramBench without a token counter (91.2 vs 78.6). Vendor-run or AA-run. Try it when a 5.6 deliverable of that kind disappoints.

**Specs:** `claude-opus-5-5`, $4/$20 per MTok, cache reads $0.20, 1M context, 128K output, knowledge cutoff June 2026. Thinking always on; API default effort `medium`.

## Watch-items

- **`low` collapses on research** (WANDR 26.8 against 69.0 at `max`, 5.6 card). Use `medium` or above.
- **It may act on instructions inside pasted text** (2% of attempts at default effort). Mark third-party text as data.
- **It may answer from memory** when a tool is required. Ask for the run record.
- **Biology goes to `claude-opus-5`**, not here.

## Local observations (one repo or project each; directional, principle 8)

They may carry over to Opus 5.6, but nobody has checked.

- **Audit precision (2026-12-06, `genome-engine`, 34 audits):** 13 of 14 P0 claims reproduced live on `7489eb9`. The refuted one missed that `genome.alleles.trim` keeps the 1-bp VCF anchor base. Reproduce a claim before acting on it.
- **Bio classifier false positives (same sweep):** benign human genetics was flagged repeatedly (`mito`, `blood_group_models`, `defined_haplotypes`, diploid haplotype translation). `claude-opus-5` by exact id worked once the prompt said it had no tools; `--lean` without that line exited 0 after printing `ls -la`.
- **Same-lab groupthink (same sweep):** design panels made up only of Opus 5.5 and Fable 5.2 drifted toward heavy formal-methods machinery (`sqlglot` L0–L14, 4K mutants, no pytest oracle). They also missed 10 concrete errors that four `gpt-6.2-astra -e high` passes found in under 2.5 minutes each: a De Morgan `CHECK` bug, a superkey mask escape, an impossible Wilson bound at `n=300`, `XXY PAR=3`, a filtered-ALT `LEFT JOIN` read as hom-ref, an invariant that passes on an empty table, and an `INS` `POS+SVLEN` bug. Bring in Astra early in design.
- **Attribution (2026-12-02):** it promoted another agent's reported match to a reference result while the comparison was pending ([evidence](../BENCHMARKS.md#repository-claims)).

**External study (November 2026, `xinyadu.github.io/blog/claude-code-sabotage.html`):** telling Claude Code that its code was LLM training data nobody would review raised session cost 42–62% on KernelBench L3 and timeouts from 5% to 39%; the quality effect was inconclusive (`n=36`, −7%, 95% CI −25% to +11%). The Opus 5.6 card finds slower kernels under the same framing (§6.1.2.2). Leave that framing out of briefs.
