---
name: debug
description: "Use when: parallel adversarial bug-hunt fan-out or pre-commit audit; scouts return findings, orchestrator model triages. NOT a diff-review scout (/diff-review) or plan critique (/critique)."
user-invocable: true
argument-hint: <repo> [scope] [extra prompt]
allowed-tools: [Read, Glob, Grep, Bash, Write]
effort: medium
---

# Debug scout pipeline

Formalizes the genomics bug-hunt pattern: **scouts report, orchestrator model judges, operator steers at ship boundaries.** (The file-bus pipeline that once wrapped this — `/orchestrate`, consolidation, commit-slice — was retired 2026-09-02; the parent session triages `docs/audit/` inline.)

## Roles

| Role | Who |
|------|-----|
| **Operator** | Human — goals, approval, irreversible apply |
| **Orchestrator model** | Frontier parent (Opus, etc.) — dispatch, triage, propose fixes |
| **Scout** | GPT-6.3 Astra low in a read-only codex sandbox |

## Flow

Assign each scout a bounded scope and ask for file and line evidence, a reproduction, and any remaining uncertainty. Use read-only sessions. The parent validates findings and writes the handoff under `docs/audit/`. Repeat only when the first pass exposes a new area to check.

**arc-agi multi-round audits:** before round 2+ scouts, run `just -C ~/Projects/arc-agi audit-ledger skip-fixed-md` and prepend the markdown block to each scout prompt. Ledger: `loop/audit/ledger.jsonl`. After fixes: `just -C ~/Projects/arc-agi audit-ledger seed-from-git`.

## Rules

1. Scouts return findings to the parent and make no edits or commits.
2. Output → `{repo}/docs/audit/YYYY-MM-DD-debug-{run}-{slug}.md`
3. **Orchestrator model** reads the handoffs and triages inline — scouts do not implement fixes.
4. **Operator** approves tier-1/2 apply and taste calls.
5. Check **scientific/conceptual** claims, not just code bugs.
6. Scouts **verify when cheap**: git log, targeted pytest; skip costly/live/mutating → SUSPECT + hand off.

## vs other skills

| Skill | Role |
|-------|------|
| `/debug` (this) | Adversarial scout fan-out only |
| `/diff-review` | Structural line-format scout on source batches |
| `/critique` | Cross-model design/plan review |

Critique before large changes: `/critique model` on the handoff or plan packet.
