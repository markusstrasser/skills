---
name: observe
description: "Cross-session fleet mining and codebase audits: analyze agent sessions, broken tools, decaying hooks, codebase correctness, 10x leverage opportunities, and paired harness replays through 4 /observe modes (health, audit, lever, replay). Excludes ordinary edits, single bugs, diff reviews (/diff-review), and single-session retro/wrap-up (/rsi close)."
user-invocable: true
argument-hint: "[health|audit|lever|replay] [target] [options...]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, Agent]
---

# Observe

Evidence-backed cross-session diagnostics, codebase audits, and harness replay loops.
Scope boundaries: diff/PR review → `/diff-review`, plans/findings → `/critique`, single bug → `/analyze`, ideation → `/brainstorm`, literature → `/research`, single-session retro & wrap-up → `/rsi close`.

## Modes

Default to `health`. Single-session retro moved to `/rsi close` (if invoked as `/observe retro`, route to `/rsi close`); `/observe` owns cross-session fleet mining and codebase audits. Load only the workflow file for the selected mode.

| Mode | Question / output | Workflow |
|---|---|---|
| `health` *(default; aliases: `sessions`, `all`, `failures`, `blindspot`)* | What is breaking, rotting, or costing human corrections across recent sessions? One ranked action list from $0 deterministic miners + raw turns. | [health.md](references/health.md) |
| `audit` *(absorbs `harness`, `conventions`)* | Where is this codebase silently wrong, inconsistent, or missing enforcement? Verified fixes or evidence-cited dispositions. | [audit.md](references/audit.md) |
| `lever` *(absorbs `missing`, `generators`, `architecture`)* | Where is a 10× win or unframed blind spot that reactive failure logs cannot see? | [lever.md](references/lever.md) |
| `replay` | Does a proposed shared rule, prompt, skill, or hook change improve outcomes across replayed sessions without regression? | [replay.md](references/replay.md) |

## Shared Invariants

- **Raw evidence first:** Keep transcripts read-only and institutional logs append-only. Read raw transcript turns and actual code before grading—summaries, counters, and model claims only locate evidence.
- **Report denominators:** For every miner, report `scanned / parsed / matched`. `parsed 0` is a broken source, not a clean run.
- **Verify before retaining:** Check session IDs, verbatim quotes, tool sequences, and `file:line` paths before keeping any model finding or proposing a fix.
- **Structure has a cost side:** A rule, hook, review step, fixed procedure, forced delegation, or budget written for an older model can now cost turns and catch nothing. Each mode reports that cost next to the failures it finds, and a removal candidate is a finding of equal standing to a new guard. Guards that enforce a boundary (protected data, irreversible actions, spend, required approvals) stay whatever their trigger count.
- **Promotion discipline:** Verify recurrence in two distinct sessions. Check `runs.model_resolved` and the launch command for effort before attributing a miss to the harness. For a shared rule, prompt, skill or hook, run [paired replay](references/replay.md) before promotion. Require a checkable outcome and the candidate's own ID in [preflight](references/health.md) before adding work to `improvement-log.md`. State when a retained rule applies and why.
- **Autonomy boundaries:** Running `/observe` does not grant new deployment authority. Keep self-directed changes local and reversible; propose shared hooks/skills, cross-repo changes, or architectural deletions first.

Skill defect? Read [known-issues.md](references/known-issues.md) and log via `~/Projects/skills/hooks/append-skill-memento.sh observe '<one-line issue>'`.

$ARGUMENTS
