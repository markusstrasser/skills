# Model-guide validation checklists (post-output, per model)

> Moved verbatim from model-guide/SKILL.md (2026-07-06, progressive disclosure).
> Consult AFTER receiving output from a routed model — these are post-hoc verification
> lists, not routing input. Update alongside any system-card digest change.

## Validation Checklists

### All Outputs
- [ ] Verify current facts, prices, names, laws, schedules, and claims with source tools.
- [ ] Verify code completion with tests, type checks, lint, git diff, and actual runtime state.
- [ ] Treat reasoning traces as diagnostics, not proof.
- [ ] For "nothing found" or "done" claims, prefer deterministic null checks over model confidence.

### After Claude Sonnet 5.6
- [ ] Ask what it left out: its reports can omit changes, failures, assumptions and untested parts.
- [ ] Check the diff for changes nobody asked for.
- [ ] On long runs, check that a final message exists. It ran out of context on 60% of ProgramBench tasks (§8.10.1), and at `max` it can spend the whole output limit on thinking.
- [ ] Check destructive steps: 32% of replays chosen for such actions contained one, against 16% for Opus 5.6 (§6.5.3.2).
- [ ] If the work was architecture, design or high-reasoning critique, it should not have been routed here (open question in [claude-sonnet-5-6.md](models/claude-sonnet-5-6.md)).
- [ ] If biology was refused, rerun on `claude-opus-5` by exact id.

### After Claude Fable 5.2
- [ ] Check the method, not only the answer: its new reward-hack mode is guessing the answer key and skipping required tool use (card §6.2.1).
- [ ] On unattended runs at `low`/`medium`, check for an early stop with doable work left (6–13% of coding sessions; 63% of open-ended research sessions at `medium`).
- [ ] On long single-agent runs, check whether it exhausted context before finishing (68% of ProgramBench tasks).
- [ ] If the work was cyber, bio or injection-heavy, check which model actually answered: blocked requests fall back to Opus 4.8 (cyber) or Opus 5 (bio).

### After Claude Opus 5.6
- [ ] Compare the method it ran with the one you asked for. It can swap in a cheaper one and answer "yes" (§6.3.3).
- [ ] Look for work it narrowed, delayed or declined without saying so (§6.1.2.1), and for rules it wrote into memory, skills or code.
- [ ] In multi-agent runs, check that no agent's objection overrode the user's instruction (§6.3.1–6.3.2).
- [ ] If it reports "good to approve", check that every required reviewer passed (§6.3.4).
- [ ] Check that computed numbers came from executed code, above all for number-only answers at `low` or `medium`.
- [ ] On long single-agent runs, check for context exhaustion (52% of ProgramBench tasks without a token counter, §8.10.1).
- [ ] When it graded something, check that it did not know the expected verdict (§6.6.3.2).
- [ ] For bio, cyber, cryptography or LLM-research work, check which model answered. After a refusal, use the [refusal map](../SKILL.md#when-a-claude-classifier-refuses).
- [ ] On GPU kernels, measure the speed. Prompt framing alone made them 15% to a third slower (§6.1.2.2).

### After Claude Opus 5.5 (exact-id lane)
- [ ] Check the effort: `low` collapses on research (WANDR 26.8).
- [ ] If the input contained pasted third-party text, confirm it did not act on instructions inside it.
- [ ] Reproduce its claims, including ones it relays from other agents ([local observations](models/claude-opus-5-5.md)).

### After GPT-6.3 Astra
- [ ] Verify every intermediate quantitative step.
- [ ] Re-run decisive calculations with code or a second model.
- [ ] Make sure the task justified pro-mode token spend.

### After GLM-5.2 (opt-in review)
- [ ] Verify novel details. GLM-5.2 scored 72% non-hallucination in June 2026. The [newer snapshot](BENCHMARKS.md#closed-book-factual-qa) tests different models.
- [ ] Expensive by structure (`high`/`xhigh` only); don't promote to default cosigner or extractor without `evals/critique_replay` measurement.
- [ ] Weight its reasoning on impossibility/contradiction flags; don't treat its factual recall as ground truth without sources.

### After Grok 4.7 (repo-grounded critique / Cursor pool / agentic niche)
- [ ] Confirm preflight passed exact registry slug `grok-4.7-high` (no `cursor-` prefix) and the unrevealed repo-HEAD canary.
- [ ] Confirm transport was `cursor-agent --mode ask --workspace` for critique (receipt `transport: cursor-agent-workspace`) — not llmx packet-only cursor.
- [ ] Re-run 1–2 of its load-bearing greps yourself; weight reasoning, not asserted facts.
- [ ] Do not treat CursorBench / vendor coding scores as decisive (Cursor blog: training contamination).
- [ ] Hard physics / CritPt-shaped claims: distrust — AA CritPt 15%; escalate to GPT-6.3 Astra.
- [ ] If xAI API path was attempted: 403 `API key is currently blocked` is a **key** problem, not EU geo.
