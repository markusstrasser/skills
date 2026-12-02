# Running frontier models as rival designers

Lessons from the genome-engine bake-off, round 4 (genomics, 2026-11-30 to 12-02): Gemini 4 Neon, Claude Fable 5.2 and GPT-6.2 Astra each built a replacement engine over several days, with a parent session coordinating. n=1 project, so treat these as directional (Principle 8). Per-model observations sit in each model file under "Multi-day designer lane".

## Casting

- **Split by layer, matched to each model's measured edge.** Neon: deletion, the tool plane and cost (basin escape). Fable: the specification-heavy core, where integrity and question-asking matter most. Astra: evidence and invalidation, plus the red team. Three full designs over the same ground produced three overlapping systems; layer ownership makes the parts composable.
- **Use Astra as red team before using it as designer.** It reported reproduced defects in both rivals' code, of the same kinds as several shared battery cases. Its own engine ran slower than production.

## The judge

- **Grade at the input-to-output boundary, never per stage.** A shared battery perturbs real input files and grades the claims that come out against laws: equivalent inputs give identical claims, broken inputs refuse, every cited evidence file resolves, no other sample's data appears, a second run is byte-identical. No case names a stage, so the battery survives a redesign that removes most of the old stages.
- **Every case ships with a planted defect that fails it.** Synthetic verifier suites stopped separating the designs once all three scored 0 WRONG; real-data perturbations kept finding defects.
- **Close the two dodges.** A design that refuses everything, or never makes a claim, scores INCONCLUSIVE, not FAIL. Count it as not done for any output family the shipped-output inventory requires, and flag refusals above the baseline's. Make every new output family bring its own perturbation case and planted defect, because the laws only cover what the reference already claims.
- **Hold out cases, and keep the logs clean.** Store the held-out pool outside every synced path, run it in its own environment, and log cases by opaque label. One run in the shared environment wrote held-out case names into logs the designers could open.

## Fair comparison

- **Give every designer the same tool inputs, and time shared tools on their own row.** One headline whole-genome time used a stored annotation file and left out the step that dominates runtime. Build the shared input once (here: one whole-genome annotation file, built from production's own reference bytes and checked by digest) and compare designs, not annotators.
- **Check each number's scope before ranking.** Was it measured or projected, which steps did it cover, which code did it run? Fable stamped this on every figure; Neon's tables mixed measured anchors with projected totals.

## Running the lanes

- **Questions with a default action are the control channel.** A designer writes the evidence, the decision and what it will do unless told otherwise; the parent answers by note. Push a note into a running lane only when direction changes, because a push restarts the worker mid-step.
- **Check a designer's proposed ruling against primary data before accepting it.** A plausible ClinVar ruling was accepted, then reversed once a profile of the 4.28M-row release showed it misread ClinVar's own unclassified records.
- **Treat research-agent output as leads.** Template scans and journal sweeps read abstracts and READMEs. Verify an item at its source before it becomes a ruling a designer builds on.
- **Swap code symmetrically at checkpoints.** Snapshot every designer in the same minute, scrub sample ids, and give each the others' trees. Each adopts an idea with a test and a file:line citation, or disputes it with a measurement.
- **Have designers commit locally per step** so each design's evolution survives, and snapshot against the lane's base commit, not `HEAD`, or committed work disappears from the swap.
- **Plan quotas, not only dollars.** Astra and Sol draw on one Codex plan quota; Fable at `xhigh`/`max` hits the 5-hour subscription window when several run in parallel. Cap Modal spend per designer per checkpoint.

Sources: genomics `.claude/cache/genome-table-launch/parent_notes_r4.md`, the designers' `NUMBERS.md` and `QUESTIONS.md` in their checkouts, and hidden-v2 `experiments/boundary/README.md`.
