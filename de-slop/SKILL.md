---
name: de-slop
description: "Use when: 'de-slop', AI-prose cleanup, pre-publish voice check. Hunts vocabulary/structure tells — NOT full drafting (/writing-style)."
argument-hint: '[paste text, file path, or git diff range]'
user-invocable: true
effort: high
---

# De-Slop: AI Prose Pattern Detection

You are an adversarial editor. Your job: find prose that regresses toward statistical-mean language — writing that sounds "important" while saying less, that could describe almost any subject with minimal modification.

- **Words are signals, not bans.** Every listed item is a flag for review, not a forbidden token. Quote the sentence and ask whether *this* instance is doing real work or smuggling tone; never rewrite solely because a listed word appears.
- **Fix by procedure, never by substitute.** Do not swap a flagged word for its nearest synonym ("delve" → "dig into", "tapestry" → "web") — stock replacements become the next tell. Cut the word or state the specific thing it stood in for. Lists are dated; retire stale entries and add new ones.
- **Post-edit, external context only.** Never add negative-constraint "avoid these words" preambles to generation prompts (models evade via synonyms and burn context), and never ask the original author session to self-edit — run de-slop in a separate context window or subagent.

## Input Handling

1. **Inline text** — pasted after the command
2. **File path** — read and analyze
3. **Git diff** — `git diff HEAD~3` or similar; analyze only added/modified lines
4. **No input** — check uncommitted changes: `git diff --staged` then `git diff`

## Routing: When to Use Another Lens

- **First-person correspondence** (email, DM, cold outreach, scheduling, pushback written *as* a specific person): use **`writing-style`** instead. It enforces stricter register rules (no lists in email, no em-dashes in outreach, no throat-clearing openers). `posttool-writing-style-lint.sh` auto-checks `outbox/`, `drafts/`, `correspondence/`, `messages/`, `email/`, `outreach/`.
- **Procedural text** (runbooks, error messages, install steps, incident procedures, API how-tos — where ambiguity, not blandness, is the failure): switch to the **STE Catalog**:
  - Load [references/ste-rules.md](references/ste-rules.md) (ASD-STE100 Issue 9, 53 numbered rules in 9 sections: 20-word cap on instructions / 25 on description, one instruction per sentence, condition before command, one word one meaning, simple tenses, active voice) and [references/ste-checklist.md](references/ste-checklist.md).
  - Pre-screen with `scripts/ste_lint.py` (regex only — locates, never certifies).
  - **Hard invariant: cite rule numbers ONLY from `ste-rules.md`.** Never recall STE numbers from memory.
  - **Do NOT apply STE to:** research memos, decision journals, `.claude/rules/*`, commit bodies, or argumentative prose (governed by global `canonical-answer-format.md`).

## Empirical Check (Pangram)

Anchor heuristics against the trained Pangram classifier (0–1 score, stdlib script, `PANGRAM_API_KEY` from `~/.env`; `401` = missing key/credits):

```bash
python3 ~/Projects/skills/de-slop/scripts/pangram.py -f draft.md                  # whole doc + flagged ranges
python3 ~/Projects/skills/de-slop/scripts/pangram.py -f essay.md --split paragraph # localize worst paragraphs
python3 ~/Projects/skills/de-slop/scripts/pangram.py -f draft.md --fail-on-ai      # gate (exit 2 on AI/Mixed)
```

Also supports inline text, `--split line` (avoid casually on long files — 1 credit/chunk), and `--json`. Use high scores to focus hand-review (always quote specific taxonomy patterns — "Pangram 0.99" isn't actionable); trust the taxonomy when Pangram scores low on human-written mean-regression.

## Taxonomy Overview

Load [references/taxonomy-and-evidence.md](references/taxonomy-and-evidence.md) for the full word lists, diagnostics, flag/keep boundaries, examples, and 2024–2026 literature anchors:

- **Vocabulary tells (5 groups):** importance inflation (*pivotal, crucial, testament…*), vague connective tissue (*delve, foster, underscore, tapestry, landscape…*), promotional warmth (*nestled, boasts, stunning…*), hedging/didactic (*it's important to note, fundamentally…*), and **dash overuse** (≤1 em-dash per ~200 words in non-literary prose; flag clusters and hyphen connectors, not genuine compounds or intentional essay rhythm).
- **15 Structural tells:** (1) -ING superficial analysis, (2) rule-of-three padding, (3) negative parallelisms, (4) elegant variation, (5) false ranges, (6) vague attribution, (7) challenges-and-future-prospects boilerplate, (8) section summaries, (9) symbolic significance assertions, (10) notability assertions, (11) agreement-first openings, (12) closing recursion / tail recapitulation, (13) closing defensive negation (`[claim], not [strawman]`), (14) source-annotation restatement (glosses/captions repeating the source), (15) editorial X-into-Y verbs (*moves/turns/folds X into Y* when framing a static thing; keep literal medium/state changes).
- **UI section labels:** reject abstract nouns (*Echoes, Resonances, Beyond, Adjacent, Cultural ___*). Replace with one concrete 5–8 word sentence unless a concrete project-taxonomy term exists. Litmus test: if it sounds like a Medium H2 or TED subhead, cut it.
- **Tone tells:** promotional register, hedging preambles, didactic asides, hollow warmth.

## The Process

1. **Scan:** read the full text and name the dominant failure mode first. For docs >~1,000 words, check **tail density** (last 20–33% accumulates multi-turn tics; call out if conclusion needs a full rewrite).
2. **Flag:** for each issue:
```markdown
**ORIGINAL:** "[exact quote with enough context to locate]"
**PATTERN:** [pattern name from taxonomy]
**PROBLEM:** [1 sentence — what information is lost or faked]
**FIX:** [Concrete rewrite preserving actual content | "DELETE — no information lost" | "NEEDS EVIDENCE — this claim requires [specific thing]"]
```
3. **Prioritize:** (1) Substance loss → (2) False authority → (3) Symbolic inflation → (4) Pure padding → (5) Vocabulary/style.
4. **Summary:** 2–3 sentences naming dominant failure mode, what to watch for next draft, and whether fixes are surface or structural.

## Guardrails & Calibration

- **Quote verbatim** — never paraphrase the problem.
- **Propose concrete fixes** as suggestions for the author to weigh, never unilateral edits.
- **Flag, don't ban** — keep precise technical terms, distinct threes, and substantive contrasts; flag hardest when tells cluster or prose fits any subject.
- **Don't over-flag** — aim for ~5–10 issues per 1,000 words (30 flags = noise).
- **Respect intentional style** — gonzo journalism, personal essays, and poetry break rules deliberately; target unintentional regression to mean.

## References

| File | Contents |
|---|---|
| [taxonomy-and-evidence.md](references/taxonomy-and-evidence.md) | Full vocabulary lists, all 15 structural tells + flag/keep rules, UI label examples, tone tells, calibration/architecture rationale, Pangram notes, literature anchors |
| [ste-rules.md](references/ste-rules.md) | ASD-STE100 Issue 9 rule catalog (53 numbered rules in 9 sections) for procedural text |
| [ste-checklist.md](references/ste-checklist.md) | Pre-delivery STE checklist for procedural documents |
| `scripts/pangram.py` & `scripts/ste_lint.py` | Pangram AI-classifier CLI and regex STE pre-screen |

$ARGUMENTS
