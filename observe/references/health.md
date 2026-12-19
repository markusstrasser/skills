# Observe: `health` (default)

Answers: **What tools are breaking, what did the human have to catch, and which hooks/workflows are decaying?**
Replaces the old `all`, `sessions`, `failures`, `blindspot`, `supervision`, `drift`, `harvest`, and `forensics` split with one deterministic-first pass.

## 1. Run $0 deterministic miners first

Use the live hook checks and choose miners for the requested scope. By default, observe keeps its improvement log and run artifacts under `~/.local/state/observe/`.

```bash
just -f ~/Projects/justfile hooks-health
uv run --no-project python3 ~/Projects/skills/observe/scripts/scan_tool_failures.py --days 14 --json

# Problem reports agents filed about their own task or environment (unattended lanes, peer sessions)
cat ~/.claude/inbox/<project>/*.jsonl

# Optional targeted miners in ~/Projects/skills/observe/scripts/:
#   scan_tool_failures.py --days 21 --json   (crashed CLIs, imports, zsh-env errors; excludes PreToolUse blocks)
#   compaction_boundaries.py --days 7        (post-compaction carry-over & re-read churn)
#   session-shape.py --days 14               (runaway / stalled session shapes)
#   mine_steers.py                           (human steers & agent misses)
```

Always check and report `scanned / parsed / matched` denominators. A `parsed 0` or nonzero miner exit is a broken instrument, never a clean bill of health.

**Scope-aware triangulation:** `supervision` is project-scoped/strict; `blindspot`, `failures`, `drift`, and `architecture` are fleet-wide/loose. A zero reading from a strict project lane does not corroborate a fleet alarm; fleet-only signals without project corroboration are low confidence.

## 2. Verify top hits against raw transcripts

Never promote from summary counters alone. Inspect the top 3–5 clusters directly:
- When available, read `digest.md` and `manifest.json` in the run dir (`artifacts/observe/<run-id>/`) to locate the highest-signal sessions and check denominators.
- Extract raw turns with `extract_transcript.py` / `extract_codex_transcript.py` / `extract_user_tags.py` (in `~/Projects/skills/observe/scripts/`) or `just -f ~/Projects/agentlogs/justfile session-trace <uuid-prefix>`.
- While in the raw turns, record cost the harness imposed as well as failures the agent caused: a re-check that a rule demanded of something just verified; a delegated lookup the parent then repeated; a reviewer pass or gate that changed nothing; steps followed in a prescribed order where a shorter route was open; an early stop or hand-off note written because a budget or countdown ran low (check whether anything picked the note up); work killed by a timeout the agent was never shown. Cite the turn and the rule, hook, or skill line that demanded it.
- Cross-check against `improvement-log.md` and live hooks/code so you do not re-propose already-fixed or intentionally vetoed items (`~/Projects/skills/.claude/rules/vetoed-decisions.md`).

## 3. Output one ranked action list

Group confirmed findings into four buckets, ranked by frequency × blast radius:

1. **Broken tools / CLIs (`failures`)** — real crashes, missing modules, broken paths/launchd jobs. Fix directly if local and clear.
2. **Loop misses / human corrections (`blindspot` / steers)** — recurring corrections the agent should have caught itself; ask *what detector or architecture change prevents this class?*
3. **Cost of checks and instructions** — Inspect the raw turns and hook logs for repeated work or unnecessary waits. Check what a quiet guard prevents before proposing removal. The operator decides whether to disable a shared guard for measurement.
4. **Behavioral / session-shape anomalies (`sessions`)** — fix spirals, compaction amnesia, wasted turns.

## 4. Check proposed changes

Use the full session IDs from the miners and save the extractor outputs as `input.md` (Claude) or `codex.md` (Codex) under the run directory. Only a unique short citation can resolve to a full identity. A claimed count cannot establish recurrence.

For shared instructions, skills and hooks, [run the paired replay](replay.md) before recommending a change. It records a `kind: harness` candidate. Ordinary tool repairs keep their own regression tests. Leave one-off findings as observations.

Before adding any actionable entry to `improvement-log.md`, run the check below.

```bash
uv run --no-project python3 ~/Projects/skills/observe/scripts/observe_gates.py --artifact-root "$run" preflight
```

Use only IDs in `preflight.json` → `promotable_ids`. A successful exit can cover a different candidate in the same batch. Read `promotion-verdicts.jsonl` for the reason, rejected edits and evidence. Cite the run ID and the retained edit in the existing log. This check never applies a change.
