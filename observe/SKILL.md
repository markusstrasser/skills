---
name: observe
description: "Analyze agent sessions, broken tools, decaying hooks, codebase correctness, or 10x leverage opportunities through 4 /observe modes. Excludes ordinary edits, single bugs, diff reviews (/diff-review), and session-end digests (/rsi close)."
user-invocable: true
argument-hint: "[health|retro|audit|lever] [target] [options...]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, Agent]
effort: medium
---

# Observe

Evidence-backed diagnostics and improvement loops over sessions, tools, hooks, and codebases.
Scope boundaries: diff/PR review → `/diff-review`, plans/findings → `/critique`, single bug → `/analyze`, ideation → `/brainstorm`, literature → `/research`, session-end digest → `/rsi close`.

## Modes

Default to `retro` at explicit session wrap-up, otherwise `health`. Load only the workflow file for the selected mode.

| Mode | Question / output | Workflow |
|---|---|---|
| `health` *(default; aliases: `sessions`, `all`, `failures`, `blindspot`)* | What is breaking, rotting, or costing human corrections across recent sessions? One ranked action list from $0 deterministic miners + raw turns. | [health.md](references/health.md) |
| `retro` | What failed, wasted turns, or needed steering in *this* session? Local capture only. | [retro.md](references/retro.md) |
| `audit` *(absorbs `harness`, `conventions`)* | Where is this codebase silently wrong, inconsistent, or missing enforcement? Verified fixes or evidence-cited dispositions. | [audit.md](references/audit.md) |
| `lever` *(absorbs `missing`, `generators`, `architecture`)* | Where is a 10× win or unframed blind spot that reactive failure logs cannot see? | [lever.md](references/lever.md) |

## Shared Invariants

- **Raw evidence first:** Keep transcripts read-only and institutional logs append-only. Read raw transcript turns and actual code before grading—summaries, counters, and model claims only locate evidence.
- **Report denominators:** For every miner, report `scanned / parsed / matched`. `parsed 0` is a broken source, not a clean run.
- **Verify before retaining:** Check session IDs, verbatim quotes, tool sequences, and `file:line` paths before keeping any model finding or proposing a fix.
- **Promotion discipline:** Promote a finding to a rule or hook only at 2+ session recurrence with a checkable predicate or architectural fix. Before any promotion write to `improvement-log.md`, run `uv run python3 ~/Projects/skills/observe/scripts/observe_gates.py --artifact-root <dir> preflight`.
- **Autonomy boundaries:** Running `/observe` does not grant new deployment authority. Keep self-directed changes local and reversible; propose shared hooks/skills, cross-repo changes, or architectural deletions first.

Skill defect? Read [known-issues.md](references/known-issues.md) and log via `~/Projects/skills/hooks/append-skill-memento.sh observe '<one-line issue>'`.

$ARGUMENTS
