# Periodic Audit Lens (Opt-In Cadence)

Opt-in mid-run cross-lab audit for multi-hour or overnight autonomous runs. **Never wire as a Stop hook** and never run automatically on ordinary sessions.

## Preset

```text
/critique --cadence <min> --effort high --post-if-blocking [target]
```

- **`--cadence <min>`**: Recurrence interval in minutes (typical: `30`, `40`, or `60`), armed with a local scheduler: `/loop <min>m` in Claude Code, or the `schedule` tool (`ExactTiming: false`) in a harness that has one. Not Claude Code's `/schedule`, which creates a cloud task that cannot see this checkout and runs at most hourly.
- **`--effort high`** *(default for routine mid-run critiques — never `max`)*: Keeps turnaround fast (~2–5 min) so critiques catch course drift without starving the main run. Reserve `max` for high-irreversibility design gates, not periodic sweeps.
- **`--post-if-blocking`**: Silent no-op when the run is healthy; notify the active worker/session **only** when a concrete blocker, wasted spend, stuck local basin, or clear parallelization/sequencing win is found.

## What each tick checks

1. **Snapshot delta since last tick:** recent commits (`git log --since="<cadence> minutes ago" --oneline`), active jobs/receipts, latest errors, and `<repo>/.claude/mission-state.md` (budget cap + graveyard).
2. **Run a compact `cross2` cross-lab audit at `effort=high`:**
   ```bash
   uv run --no-project python3 ${CLAUDE_SKILL_DIR}/scripts/model-review.py \
     --axes arch,correctness,claude \
     --effort arch=high --effort correctness=high --effort claude=high \
     --context .model-review/periodic-delta.md \
     --topic "periodic-audit" --project "$(pwd)" \
     --question "Is the active run stuck, burning spend on a flawed premise, missing an obvious bug, or under-parallelized? Report only concrete, decision-flipping issues; say NOOP if on track."
   ```
   *(For non-code / research runs, substitute `--model claude=claude-fable-5-2 --effort claude=high`.)*
3. **Gate notification (`--post-if-blocking`):**
   - Verify any candidate finding against primary files/logs before interrupting the main worker.
   - If **no** confirmed blocking finding: record `NOOP` in `.model-review/periodic-audit.log` and do **not** wake or interrupt the main session.
   - If a confirmed blocker exists: post a concise ≤6-line alert (file/line/receipt + concrete fix) via the project peer inbox:
     ```bash
     python3 ~/Projects/skills/hooks/session-state-refresh.py \
       --post "[periodic-critique] <confirmed blocker + fix>" --to broadcast
     ```

## Vetoes

- **Opt-in only:** Never trigger from a `Stop` hook or on short interactive tasks.
- **No `max` creep:** Routine mid-run ticks stay at `effort=high`.
- **No noisy pings:** Never post stylistic nitpicks or unverified guesses under `--post-if-blocking`.
