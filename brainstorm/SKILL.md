---
name: brainstorm
description: "Use when: /brainstorm, divergent design space, denial/domain/constraint perturbation. Optional multi-model volume. NOT convergent review (/critique) or making the decision."
argument-hint: "[--quick|--deep] [--axes denial,domain,constraint,contradiction,blend] [--domains 'jazz, geology, ...'] [--n-ideas N] design space to explore"
allowed-tools:
  - Bash
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Task
---

# Divergent Ideation via Perturbation

Escape the default attractor basin via **systematic perturbation** (not model diversity):
- **Content-space:** denial cascade, domain forcing, constraint inversion, TRIZ contradiction, conceptual blending.
- **Output-distribution:** verbalized sampling (Step 2), always on.

**DIVERGENT only.** Produces candidate space and coverage artifacts, not selections or implementation plans — use `/critique` for convergent review. Full wording, citations, and incident history: `references/process-full.md`.

## Mode Discipline (READ FIRST — gates everything below)

This skill is **GENERATIVE**, not analytical.

**Forbidden during ideation (Steps 2–3):**
- `rg`, `grep`, `sed`, `awk`, `wc`, `find`, `cat`, `head`, `tail` to inspect caller code or "discover what to brainstorm about"
- Polling background dispatch files (`sleep N && check` or reading in-flight outputs before completion is signalled)
- Treating an absent codebase feature as a signal to add it, or converging to a "single survivor" before the disposition table exists

**Required before any tool call outside Pre-Flight and dispatch-launch:**
- Emit **≥5 candidate ideas as plain text in the conversation** with no tool use between them. If the topic is too under-specified to do this, push back — do not search code to compensate.
- If you catch yourself running `rg`/`grep`/`sed`/`wc` or polling: **STOP**, write 5 raw ideas as conversation text, then continue from Step 3.
- **Late-stage cutoff:** On a mature frontier, produce fewer, sharper survivors; if forced-domain rounds only reframe, stop and hand to `/critique`.

## Default Architectural Stance

Generate ideas as breaking refactors with full migration — delete obsolete paths and collapse complexity instead of spending budget on wrappers, adapters, or phased coexistence unless a live external dependency is named.

## Parameters

| Flag | Values | Default | Effect |
|---|---|---|---|
| `--quick` | — | off | 1 denial, 2 domains, no inversions (~5/round) |
| `--deep` | — | off | 3 denial, 4 domains, 4 inversions + `contradiction`, `blend` (~20/round) |
| `--axes` | `denial,domain,constraint,contradiction,blend` | `denial,domain,constraint` | Active perturbation axes (`contradiction`/`blend` opt-in or `--deep`) |
| `--domains` | quoted CSV | auto | Override domain-forcing domains |
| `--n-ideas` | int | 15 | Target idea count per round |
| `--no-llmx` | — | off | Local-only, no external dispatch |

## Pre-Flight

1. **Prior art.** Search `.brainstorm/` for `synthesis.md` <24h old, check `<repo>/.claude/mission-state.md` for ruled-out ideas, and run `agentlogs search --project <repo> "<topic>" --limit 10`. For ML/CS/research topics, use `frontier brief --auto . --days 7 --no-screen --limit 10` for project context or a [shared Frontier scan](../research/references/tool-routing.md#frontier-for-agents) for new developments in a tracked field. If the space was already explored, target one non-duplicate survivor or an exhaustion proof.
2. **Goals & packet setup:** Inject `docs/GOALS.md` if present; reuse the shared packet spine (`references/synthesis-templates.md`) and create `$BRAINSTORM_DIR` (`YYYY-MM-DD-<slug>-<id>`).

## Process

1. **Define Design Space:** State the question, current approach, hard constraints vs soft preferences, and eval criteria. Write 3 distinct problem constructions and generate against ≥2 (may skip on `--quick`).
2. **Initial Generation (in-conversation first):**
   - Choose 4–6 directions by how they work. Where the brief leaves a decisive assumption open, include mechanisms that require incompatible answers to it, even on `--quick`. Group variants that act the same way under the same constraint as one family. See [Step 2](references/process-full.md#step-2-initial-generation).
   - Generate `$N_IDEAS` (≥5) plain-text ideas using **verbalized sampling**: optimize for originality and emit each idea with a probability/confidence (kept in raw artifacts, never used to rank).
   - *Optional external dispatch* (after your own set, for volume only — fan-out converges): see `references/llmx-dispatch.md`. Wait for completion; never poll.
3. **Perturbation Rounds:** Name the 3–5 dominant paradigms from Step 2, then escape them (prime with 2–3 tangential Exa examples first; run active axes in parallel if dispatching):
   - **3a `denial`:** Ban dominant paradigm *labels* (never example text); Round 1 also bans "bridge/connect X and Y" and "unify/integrate existing approaches."
   - **3b `domain`:** Map to unrelated domains (`references/domain-pools.md`): 1 mid-distance (shared relational structure), rest far.
   - **3c `constraint`:** Flip key assumptions, design for the altered world, transfer back (skip in `--quick`).
   - **3d `contradiction` (TRIZ, opt-in):** Name "improve X without worsening Y" pairs; apply 3–5 principles from `references/triz-principles.md` that *dissolve* the tradeoff.
   - **3e `blend` (opt-in):** Force-merge two frames, keep ONLY emergent structure (discard straight transfers and "unify A+B"; record dry cells in `coverage.json`).
4. **Coverage Artifacts (before synthesis):** Write `$BRAINSTORM_DIR/matrix.json`, `matrix.md`, and `coverage.json`. Stop if `matrix.json` cannot be populated without hand-waving.
5. **Extract & Enumerate (Anti-Loss):** Mechanically extract every discrete idea tagged by source and matrix cell into a single disposition table (`EXPLORE`, `PARK`, `REJECT`, `MERGE WITH [ID]`) derived from `matrix.json`.
6. **Synthesize (`$BRAINSTORM_DIR/synthesis.md`):** Gate on feasibility and soundness, then take the largest spread of distinct core mechanisms ordered by feasibility (never novelty × feasibility; judge novelty only against Step 2 paradigms and prior runs).
7. **Pain-Point Gate (mandatory before planning/implementing):** Check `git log --oneline --all | grep -i "<keywords>"` and `~/.claude/projects/*/memory/` for real incidents. Tie each `EXPLORE` item to a dated incident or mark `SPECULATIVE` and default to `PARK`.
8. **Bridge to Action:** Report survivors and offer a plan for top 1–2 or `/critique` — never auto-implement.

## Anti-Patterns

- Evaluating during Steps 2–3, skipping denial rounds, using all-adjacent domains, or synthesizing without extracting.
- Treating model count / parallel fan-out as the diversity mechanism, or using authority personas ("senior scientist") during generation.
- Skipping `matrix.json` / `coverage.json` or implementing brainstorm output without `/critique` / cheap prototyping.

## Reference Files

| File | Contents |
|---|---|
| `references/process-full.md` | Full mechanism wording, Mode Discipline rationale, citations, incident evidence |
| `references/llmx-dispatch.md` | Shared dispatch payloads, packet contract, Multi-Output defaults |
| `references/domain-pools.md` | Domain forcing pools, axis presets, knowledge injection |
| `references/triz-principles.md` | 40 TRIZ inventive principles + contradiction routing table |
| `references/synthesis-templates.md` | Pre-flight scripts, `matrix.json`, `coverage.json`, disposition & synthesis templates |

$ARGUMENTS
