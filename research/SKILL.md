---
name: research
description: "Use /research for 'find papers', 'what’s new', Frontier scans, literature reviews, source-grounded science or benchmark questions, and fact-checking disputed claims in politics, sociology, history or public policy. For coordinated research cycles use /research-ops."
user-invocable: true
argument-hint: '[question] [--quick | --deep] [--adversarial]'
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, Agent, WebSearch, WebFetch]
---

# Research

Answer the user's question with traceable evidence and explicit uncertainty. Match the requested scope and deliverable; a factual lookup needs an inline answer, not a compulsory memo. Research alone does not authorize implementation, new spending, or external contacts. When research is part of already authorized work, preserve that authorization for the next step.

For recurring cycles, compilation, training-data diffs, or coordinated research dispatch, use [research-ops](../research-ops/SKILL.md). If the result calls for a new benchmark, [eval](../eval/SKILL.md) owns its design. Do not silently turn a research question into an experiment.

Before choosing depth, apply the [contested claims audit](../references/contested-claims.md) to disputed factual claims or suspected selective sourcing, even for a quick “is this true?” This includes politics and institutional power, sociology, social psychology, anthropology, sex and family, race and ethnicity, immigration and crime, Israel and Palestine, Zionism, contested history, propaganda, censorship, and economic or demographic statistics. Skip routine lookups. If another skill already applied the audit, use its findings.

## Choose depth

Honor `--quick`, `--deep`, and the user's requested depth. Briefly state the chosen tier when a substantial search is needed.

| Mode | Use for | Read when selected | Result |
|---|---|---|---|
| **Quick** | A fact, source, or single claim | Apply the contested-claim check when relevant | Direct answer with supporting source and any material limit |
| **Standard** | Topic review, comparison, "what do we know?" | [Topic review](references/topic-review.md) | Focused synthesis; memo when useful or requested |
| **Deep** | Literature review, novel question, broad investigation | [Topic review](references/topic-review.md), including its Deep section | Report with disconfirmation and a reproducible search/verification record |
| **Adversarial** | `--adversarial`, challenge, debunk, stress-test, "call BS on" | [Adversarial review](references/adversarial.md) | Labeled case brief testing the strongest critique; usually Deep, but honor a bounded single-claim request |

If no question is given, use the active conversation or a relevant project `schemas/open_questions.md` / `.claude/rules/research-depth.md`; ask only if the target is still missing. Read a project depth rule when it applies to this task.

## Prior-art & frontier kickoff (skip for trivial Quick lookups)

Before searching from scratch on Standard, Deep, Adversarial, or literature-facing questions:

1. **Local history & graveyard:** Check `<repo>/.claude/mission-state.md` (especially `## Graveyard` / ruled-out items) and prior sessions (`agentlogs search --project <repo> "<topic>" --limit 10`) so you build on existing memos instead of repeating dead ends.
2. For **what's new** in a tracked field, use `frontier lenses` then `frontier scan --lens NAME --hours 168 --no-screen --json`. Save the output once. Check warnings, then select candidates for the actual question. For computational biology use `bio-tools` for versions and models, `bio-development` for upstream code and `bio-data` for datasets. Check all watch candidates and `pin_checks`. Record manual discoveries missing from the report with `frontier miss URL --scan FILE --lens NAME`. See [Frontier routing](references/tool-routing.md#frontier-for-agents) for coverage, evidence and sharing.
   For focused prior work use `frontier find --no-refresh "one question"`. For a project overview use `frontier brief --auto . --days 7 --no-screen --limit 10`.
3. **Public X posts & Articles:** Use `xread <url>` (handles `/status/<id>`, `/article/<id>`, and threads without login) rather than asking for raw browser copy-pastes.

## Evidence constraints

- Discovery results locate evidence. Read the primary document, official database record, or full paper supporting the claim. Verify that identifiers and titles match; never invent citations, authors, sample sizes, or numbers.
- When a new lead could change a decision, [test the claim](references/topic-review.md#test-the-emerging-answer) separately from judging its importance if true. For a large Frontier scan, `frontier spotcheck --scan FILE --lens NAME` can mix in overlooked results before you see the ranks.
- Before citing a paper as support, read its relevant full text and apply [paper evidence checks](references/paper-evidence.md). If only an abstract is available, identify that limit and do not imply a full-text assessment.
- Keep retrieved evidence, reproducible analysis, inference, estimates, and training knowledge distinct. Cite empirical claims at the claim; label an unresolved claim instead of promoting it to fact.
- For date-sensitive questions, state the date anchor and verify source dates. A backend failure or empty search is not evidence that the claim is false or no source exists.
- Put exact source wording in quotation marks with its citation; paraphrase the rest. If retrieved evidence does not answer the question, report what is known and what remains unsupported.

## Routes to detail

Read only the references needed for the current question:

- **Find a source:** use a known primary source directly; for discovery, prefer Exa, then the built-in WebSearch. Academic metadata uses `search_papers`; database facts use the database. [Tool routing](references/tool-routing.md) covers tool choices and retrieval recovery. Inspect the current tool schema before relying on a remembered name or argument.
- **Clinical or biological evidence synthesis:** [shared epistemics](../references/epistemics/SKILL.md). **Investigation / OSINT:** [shared source grading](../references/source-grading/SKILL.md); Admiralty grades replace duplicate provenance tags.
- **Domain-specific pitfalls:** read the applicable section of [DOMAINS.md](DOMAINS.md).
- **Writing a reusable memo:** [output formats and provenance](references/memo-output.md). For numbers doing argumentative work, use the [quantitative bias checklist](references/quant-bias-checklist.md): construction items 1–33, plus section I when an institution produced the number.
- **"What is missing?" / novelty / missed discovery:** [gap audits](references/gap-audits.md).
- **Choosing the next move in a research project, or stalled:** [follow-up moves](references/follow-up-moves.md), the operator's recurring steering moves (reframes, reference-group checks, "what else must be true") with their triggers. It is a menu: pick by trigger, and don't run the list.
- **Anticipating how the operator will frame a problem (his lenses, question forms, taste, ambition):** [operator frames](../references/operator-frames.md). Also a menu: apply the one to three whose trigger holds.
- **A dead route, broken pointer, or other skill defect:** [known issues](references/known-issues.md), the append-only history. Log a new issue with `~/Projects/skills/hooks/append-skill-memento.sh research '<one-line issue>'`; the helper writes to that reference.

$ARGUMENTS
