# Observe: `health` (default)

Answers: **What tools are breaking, what did the human have to catch, and which hooks/workflows are decaying?**
Replaces the old `all`, `sessions`, `failures`, `blindspot`, `supervision`, `drift`, `harvest`, and `forensics` split with one deterministic-first pass.

## 1. Run $0 deterministic miners first

Run from `~/Projects/agent-infra` (pass `[project]` and `[days]`, default 7–14d):

```bash
# Fleet/project Tier-0 prep: sessions, supervision, drift, failures, blindspot, architecture + triangulation digest
just -f ~/Projects/agent-infra/justfile observe-run all [project] [days]

# Live hook ROI & decay (flag noisy/decayed/0-trigger hooks)
just -f ~/Projects/agent-infra/justfile hook-roi
just -f ~/Projects/agent-infra/justfile hook-decay

# Optional targeted miners in ~/Projects/skills/observe/scripts/:
#   scan_tool_failures.py --days 21 --json   (crashed CLIs, imports, zsh-env errors; excludes PreToolUse blocks)
#   compaction_boundaries.py --days 7        (post-compaction carry-over & re-read churn)
#   session-shape.py --days 14               (runaway / stalled session shapes)
#   mine_steers.py                           (human steers & agent misses; `just steer-mine`)
```

Always check and report `scanned / parsed / matched` denominators. A `parsed 0` or nonzero miner exit is a broken instrument, never a clean bill of health.

**Scope-aware triangulation:** `supervision` is project-scoped/strict; `blindspot`, `failures`, `drift`, and `architecture` are fleet-wide/loose. A zero reading from a strict project lane does not corroborate a fleet alarm; fleet-only signals without project corroboration are low confidence.

## 2. Verify top hits against raw transcripts

Never promote from summary counters alone. Inspect the top 3–5 clusters directly:
- Read `digest.md` and `manifest.json` in the run dir (`artifacts/observe/<run-id>/`) to locate the highest-signal sessions and check denominators.
- Extract raw turns with `extract_transcript.py` / `extract_codex_transcript.py` / `extract_user_tags.py` (in `~/Projects/skills/observe/scripts/`) or `just session-trace <uuid-prefix>`.
- Cross-check against `improvement-log.md` and live hooks/code so you do not re-propose already-fixed or intentionally vetoed items (`agent-infra/.claude/rules/vetoed-decisions.md`).

## 3. Output one ranked action list

Group confirmed findings into four buckets, ranked by frequency × blast radius:

1. **Broken tools / CLIs (`failures`)** — real crashes, missing modules, broken paths/launchd jobs. Fix directly if local and clear.
2. **Loop misses / human corrections (`blindspot` / steers)** — recurring corrections the agent should have caught itself; ask *what detector or architecture change prevents this class?*
3. **Decayed / noisy hooks & context bloat (`hook-roi` / `hook-decay`)** — hooks with `[SILENT]` (0 triggers) or `[DECAYED]` high-volume friction; prefer deleting or collapsing over layering new guards.
4. **Behavioral / session-shape anomalies (`sessions`)** — fix spirals, compaction amnesia, wasted turns.

Before promoting any candidate into `improvement-log.md`, enforce 2+ recurrence and run:
```bash
uv run python3 ~/Projects/skills/observe/scripts/observe_gates.py --artifact-root <run-dir> preflight
```
