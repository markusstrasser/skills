<!-- Reference file for brainstorm skill. Loaded on demand. -->
# Shared Dispatch Prompt Payloads

> **Automation path:** use `uv run python3 ~/Projects/skills/scripts/llm-dispatch.py` or the shared Python module in `shared/llm_dispatch.py`.
> This file defines prompt payloads and artifact contracts. It does not teach raw CLI transport use.

All templates assume `$BRAINSTORM_DIR`, `$N_IDEAS`, `$CONSTITUTION`, and `$TOPIC` are set.
If the shared packet builder is available, use its output as `context.md` instead of assembling an ad hoc context blob.
Date injection: `$(date +%Y-%m-%d)` in every system prompt.

## Initial Generation (Step 2)

**Diversity comes from one self-aware generator, not from a crowd of parallel ones.** Recent controlled studies are consistent: under matched prompts a **single agent emitting many outputs in one pass beats parallel multi-agent fan-out on semantic diversity** — parallel agents can't see each other and converge on overlapping ideas, while a serial generator conditions on its own history to avoid redundancy (Single-Agent > MAS, openreview ZQVnJXLMkR, 2026). Closed-loop multi-LLM setups go further and **semantically collapse**, and 12 intervention strategies failed to stop it (arxiv 2605.17193). So:

- **Default to Multi-Output single-agent** for the generation pass: one model, `$N_IDEAS` responses in a single inference, each conditioned on the ones before. External dispatch is for **volume and availability only** — it is mildly diversity-*negative*, not a diversity mechanism. Don't add dispatch rounds expecting more diversity.
- **Multi-Output buys diversity, not quality-gated yield.** A single-pass list of 10 on a frontier ideator was second-most diverse but yielded zero ideas passing a strict quality gate; weak early ideas propagate (IDEAgent, arxiv 2607.22375). When the next step needs gated survivors, generate in short sequential batches against one-line signatures of the ideas already kept.
- **No idea text crosses between parallel workers before Step 4, and no example ideas go into payloads.** Exchanging ideas narrows the domains explored (Kohn & Smith 2010); examples cause pigeonholing even when correct (arxiv 2606.24267). Forbidden-paradigm lists carry labels plus a one-line gloss, never idea bodies.
- **Keep any dispatch group small, and do NOT use expert/authority personas in generation.** "Senior scientist"/expert framing *suppresses* semantic diversity; independent/junior framing explores broader, and larger/denser groups accelerate premature convergence (paradox of expertise, openreview YL4alzSQIl, 2026). Preserve independence and disagreement.
- **Dispatch at LOW reasoning effort (`-e low`).** Brainstorm is distribution-SAMPLING — the divergence comes from verbalized-sampling + the perturbation prompting, NOT reasoning depth. Measured 2026-06-22 (historical: on gpt-5.6-sol, retired 2026-09-25; current lane gpt-6.2-sol): `-e low` spent **6 reasoning tokens** vs **6,657** at `-e high` for the *same* divergent output quality (28s vs 197s); GLM (no low tier) is a poor fit for a brainstorm pass for the same reason. High effort is wasted here — reserve it for the convergent `/critique` stage.

**With external dispatch (and not `--no-llmx`):** Dispatch for additional volume while you also generate your own set. Use the verbalized-sampling + stratification framing below.

```bash
cat > "$BRAINSTORM_DIR/external-generation.prompt.md" <<'EOF'
<system>
Optimize for originality, not the most effective or expected answer. First, name 4–6 broad, mutually distant semantic DIRECTIONS the solution could take (directions, not ideas). Then generate [number of ideas] genuinely different approaches that fill those directions — and give a probability/confidence for each approach. Report the distribution; do not pre-rank or filter. No feasibility filtering yet. Do NOT adopt an expert/authority persona. It is [today's date].
</system>

[Design space + constraints + user-provided seeds if any]

Where the brief permits, include approaches that make incompatible assumptions. For each approach, give its direction, mechanism, the condition under which it behaves differently from the others, and its probability.
EOF

uv run python3 ~/Projects/skills/scripts/llm-dispatch.py \
  --profile sol_extract \
  --context "$BRAINSTORM_DIR/context.md" \
  --prompt-file "$BRAINSTORM_DIR/external-generation.prompt.md" \
  --output "$BRAINSTORM_DIR/external-generation.md" \
  --meta "$BRAINSTORM_DIR/dispatch.meta.json"
```

Simultaneously, generate your own `$N_IDEAS` approaches. Write to `$BRAINSTORM_DIR/claude-generation.md`.

**Without external dispatch (or `--no-llmx`):** Generate `$N_IDEAS` approaches yourself. Write to `$BRAINSTORM_DIR/initial-generation.md`.

## Artifact Contract

Every brainstorm run should emit these files before synthesis:

- `matrix.json` — canonical row store for ideas, source rounds, axes, domains, paradigms escaped, transfer mechanisms, and dispositions.
- `matrix.md` — rendered coverage matrix for operator review.
- `coverage.json` — aggregate counts, uncovered cells, duplicate/merge counts, and stop reason.
- `extraction.md` — mechanically extracted idea list with source tags.
- `synthesis.md` — ranked disposition after the coverage gate.

If a file cannot be populated, the run is incomplete.

## Denial Cascade (Step 3a)

Default: 2 rounds. `--quick`: 1 round. `--deep`: 3 rounds.

Send the prompt below through the shared dispatch helper. The payload is the contract; the transport is an implementation detail.

```md
<system>
DENIAL ROUND. The approaches below are FORBIDDEN - you cannot use them or their variants. Also forbidden in every round: bridging/connecting existing approaches and unifying/integrating them. Propose 5 fundamentally different approaches that share no paradigm with the forbidden list. Optimize for originality, not the most effective or expected answer. It is $(date +%Y-%m-%d).
</system>

## Forbidden Paradigms
[List 3-5 dominant paradigms from initial generation with brief descriptions]

## Design Space
[Original design space description]

For each: the mechanism, why it differs from ALL forbidden paradigms, one reason it might work.
```

For a second pass, feed the prior denial output back through the same helper with every prior paradigm marked forbidden and request 3+ new approaches. Do not reuse the same transport-specific prompt in the docs; keep the payload stable and let the dispatcher route it.

## Domain Forcing (Step 3b)

If `--domains` specified, use those. Otherwise pick 3 domains **unrelated** to the problem (`--quick`: 2, `--deep`: 4).

```md
<system>
Map a design challenge to three domains: one mid-distance (shares the challenge's function or relational structure, not its vocabulary) and two far. For each domain: what's the analogous problem, how does that domain solve it, what transfers back. It is $(date +%Y-%m-%d).
</system>

## Design Challenge
[Original design space description]

## Domain 1: [chosen domain]
Analogous problem? How does this domain solve it? What transfers back?

## Domain 2: [chosen domain]
Same.

## Domain 3: [chosen domain]
Same.
```

## Constraint Inversion (Step 3c)

**Skipped in `--quick` mode.** Default: 3 inversions. `--deep`: 4 inversions.

```md
<system>
For each inverted assumption, design the best solution under that altered constraint. Then identify what transfers back to reality. It is $(date +%Y-%m-%d).
</system>

## Design Space
[Original description]

## Inversion 1: [e.g., 'What if compute were free but storage cost $1/byte?']
Best design under this constraint. What transfers back?

## Inversion 2: [e.g., 'What if we had 1000x the data but couldn't iterate?']
Best design. What transfers?

## Inversion 3: [e.g., 'What if this had to work for 50 years without updates?']
Best design. What transfers?
```

## Contradiction — TRIZ (Step 3d)

Opt-in (`--axes contradiction`; on under `--deep`). Default: 2 contradiction pairs. `--deep`: 3.
Look up candidate principles in `references/triz-principles.md` BEFORE dispatch and inline
them in the payload — the dispatched model gets the chosen principles with glosses, never
the whole table.

```md
<system>
TRIZ CONTRADICTION ROUND. Each contradiction names a parameter to improve and a parameter that must not worsen. Apply each listed inventive principle to the actual system — one idea per principle. The principle is a structural constraint: the idea must instantiate its mechanism, not cite its name. A valid idea RESOLVES the contradiction (both parameters improve, or the tradeoff frame disappears); rejecting ideas that merely pick a point on the tradeoff curve. It is $(date +%Y-%m-%d).
</system>

## Design Space
[Original description]

## Contradiction 1: improve [X] without worsening [Y]
Principles: [#N name — one-line gloss · #M name — gloss · ...]
One idea per principle: mechanism, and how the contradiction dissolves.

## Contradiction 2: improve [X] without worsening [Y]
Same.
```

Write output to `$BRAINSTORM_DIR/contradiction.md`.

## Conceptual Blending (Step 3e)

Opt-in (`--axes blend`; on under `--deep`). Default: 1 blend. `--deep`: 2. Frames can come
from the domain pools; distinct move from domain forcing — two frames fuse, not one-way map.

```md
<system>
BLENDING ROUND. Merge the two input frames into ONE blended space. First map counterpart elements across the frames, then describe the blend as a single coherent system, then list ONLY emergent structure — properties present in neither input frame alone. Discard one-way analogies (those are domain forcing, a different round). It is $(date +%Y-%m-%d).
</system>

## Frame A: [the problem, stated as a frame: roles, relations, dynamics]
## Frame B: [distant frame: roles, relations, dynamics]

1. Cross-space mapping (counterpart elements).
2. The blended space (one coherent system).
3. Emergent structure only.
4. What each emergent property transfers back as a concrete design idea.
```

Write output to `$BRAINSTORM_DIR/blending.md`. If a blend yields no emergent structure,
record the dry cell in `coverage.json` and do not force it.

## Extraction (Step 4)

```bash
cat "$BRAINSTORM_DIR"/*generation*.md \
    "$BRAINSTORM_DIR"/denial-r*.md \
    "$BRAINSTORM_DIR"/domain-forcing.md \
    "$BRAINSTORM_DIR"/constraint-inversion.md \
    "$BRAINSTORM_DIR"/contradiction.md \
    "$BRAINSTORM_DIR"/blending.md \
    > "$BRAINSTORM_DIR/all-raw.md" 2>/dev/null
```

If shared dispatch is available, send extraction to a fast profile:

```bash
uv run python3 ~/Projects/skills/scripts/llm-dispatch.py \
  --profile fast_extract \
  --context "$BRAINSTORM_DIR/all-raw.md" \
  --prompt "
<system>
Extract every discrete idea, approach, or insight as a numbered list. One per line. Tag the source (initial/denial-r1/denial-r2/domain/constraint/contradiction/blend), axis, domain row if present, and the matrix cell if available. Do not evaluate - extract mechanically.
</system>

Extract all discrete ideas from the brainstorm artifacts." \
  --output "$BRAINSTORM_DIR/extraction.md"
```

If no shared dispatch is available, extract yourself.

## Matrix Row Contract

`matrix.json` rows should include at least:

- `idea_id`
- `short_name`
- `source_artifact`
- `axis`
- `domain_row`
- `domain`
- `dominant_paradigm_escaped`
- `transfer_mechanism`
- `disposition`
- `merged_into`
- `caller_evidence`
- `speculative`
- `notes`
