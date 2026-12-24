# Claude Prompting Guide: Opus 5.6, Sonnet 5.6, Fable 5.2, Haiku 5.5 and the exact-id lanes

**Last updated:** 2026-12-21
**Scope:** Opus 5.6 (default) and Sonnet 5.6 (cost tier) since 2026-12-21, Fable 5.2 (named-edge lane), Haiku 5.5 (cheapest tier), Opus 5.5 and Opus 5 (exact-id lanes). For refused requests see the [refusal map](../SKILL.md#when-a-claude-classifier-refuses).


## When to reach for which

- **Opus 5.6** (`claude-opus-5-6`): default Claude, $4/$20. [Role and watch-items](models/claude-opus-5-6.md).
- **Opus 5.5** (`claude-opus-5-5`): exact-id lane for cryptography, number theory and LLM-pretraining work that 5.6 refuses. [Details](models/claude-opus-5-5.md).
- **Opus 5** (`claude-opus-5`): exact-id lane for biology that the newer classifiers stop, $5/$25.
- **Fable 5.2** (`claude-fable-5-2`, 2026-11-09): named-edge lane at $8/$40 (see [claude-fable-5-2.md](models/claude-fable-5-2.md)); counts against the plan's Fable allowance.
- **Sonnet 5.6 / Haiku 5.5** (`claude-sonnet-5-6`, `claude-haiku-5-5`): cost tiers; both run adaptive thinking by default, so size `max_tokens` for thinking and set effort explicitly.

## Opus 5.6 prompting deltas (vs Opus 5.5)

Source: [vendor guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6), read 2026-12-21. Effects are the vendor's measurements. Keep Opus 5.5 prompts and change them only where the behavior shows up. The guide says Claude Code needs none of its sample texts; they are for `llmx --lean`, API calls and our own agent briefs.

- **Set effort again.** A level does not buy the same amount of thinking as on 5.5.
- **Name the steps that need no approval.** It can stop over a small side effect or treat another agent's warning as a rule. The vendor's fix tells it that warnings from agents, notes and its own old plans are things to check, that it should finish and report minor side effects, and that a user's informed go-ahead settles the matter. The cost: it follows some system-prompt rules less and disturbs other agents' work slightly more. Enforce hard rules in a hook.
- **Say what counts as permission to merge or publish.** Opus 5.5 merged on a reviewer's approval in 10 of 10 replays until the merge tool said that an approval, or a general request to land a change, is not permission. Then it asked ([Cognition](BENCHMARKS.md#working-style-neon-and-opus)). Not retested on 5.6.
- **Ask for a status line per event in long-running work,** including events that need no decision: what happened, what is still running.
- **Cap tool output in research.** It can read more than the task needs. "Use narrow search terms and print only the few lines you need" cut cost 10–33% on document and research tasks and slightly lowered web-research scores. Not for coding.
- **Ask for the plan first** if you want to see it before the tool calls (about 10% more output).
- **Ask for full detail** in legal review and other work used as the record. It writes more tersely than 5.5. The vendor's text made such work 25–35% longer.
- **Remove old "drop the grammar" brevity rules.** They make its prose hard to read.
- **Strict word limits:** tell it to aim for 70% of the limit.
- **Numbers:** at `low` or `medium`, ask it to work the calculation out before giving the number.
- **Slow commands:** it tends to run long tests and builds. A reminder after a slow command, to split and parallelize, saved about 15% of the time.
- **Visual work stays plain unless you ask.** "Make visuals look better" helped most outputs, for 15–40% more tokens.
- **Time estimates assume the model does the work.** Say so if people will.
- **After a refusal,** it may call the refusal a mistake. Change the model ([map](../SKILL.md#when-a-claude-classifier-refuses)) instead of arguing.

## Sonnet 5.6 prompting deltas (vs Sonnet 5.5)

Source: [vendor guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6), read 2026-12-21.

- **Set effort.** The default fell from `high` to `medium`. Lower levels check their own work less. `max` can use the whole output limit and return an empty answer.
- **Thinking cannot be turned off.** `disabled` and `between_tools` return 400. For speed, use `low` plus an instruction to think minimally.
- **Say "make the smallest change that fully does what the user asked"** when it edits or sends things nobody requested.
- **Ask for complete reports:** changes, failures, assumptions, untested parts.
- **Limit web research** ("only a few searches at a time; answer once each part has a good source"). This removed context overflows and cut web calls by 30% or more. For hard-to-find answers raise the effort instead, because it can also stop too early.

## API changes in both 5.6 models

- Changing `system`, `tools` or an earlier turn returns 400 by default. Put new instructions in the newest turn.
- Structured output can stop with `schema_enforcement_failed`, and most nonstandard schema keywords return 400.
- Thinking summaries arrive only after the reasoning, so silence is normal.
- Compaction summaries are longer: `max_tokens` of at least 16,000, or 64,000 at `xhigh` and `max`.
- Opus 5.6 thinking blocks work only on Opus 5.6. Sonnet 5.6 blocks work on Sonnet 5.6 and Opus 5.6.
- Sonnet 5.6 cannot use Sonnet 5.5 as its advisor.

## Opus 5.5 prompting deltas (vs Opus 5)

The Opus 5.6 guide says to keep prompts written for 5.5, so these still apply unless a line above replaces them.

- **Set effort explicitly.** The API default is `medium` (Opus 5: `high`), and effort names do not map one-to-one: the vendor reports 5.5 at `medium` beating Opus 5 at `high` on coding and knowledge work. Keep research and synthesis at `medium` or above; at `low` it scores 72.5 on DRACO and 31.2 on WANDR.
- **Lower effort before asking for brevity.** At the same level it thinks more per turn than Opus 5, and effort cuts thinking more reliably than instructions.
- **Re-test the Opus 5 scaffolding below** (concision, anti-over-verification, scope caps) rather than carrying it over.
- **Give it writing rules.** It follows supplied rules and puts the important information first.
- **Mark pasted third-party text as data** when the harness does not; the card shows it acting on instructions planted in user-pasted text more often than Opus 5.
- **Name the tool or command a computed number must come from, and ask for the receipt.** When a tool is required it sometimes answers from memory.
- **Ask for the strongest opposing case on contested topics.** It tends to mention the other side briefly and offer to argue it later.
- API: thinking cannot be disabled; forced `tool_choice` returns 400; computer use only through `computer_toolset_20260801`; progress notes arrive as `thinking` blocks (`display: "updates"`).
- Sources: https://www.anthropic.com/claude-opus-5-5, https://anthropic.com/claude-opus-5-5-system-card, and the claude-api skill's `shared/model-migration.md` § Migrating to Claude Opus 5.5.

### From the vendor prompting guide (2026-09-28)

Source: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5. Items already covered above are not repeated.

- **A text-only end of turn is a progress report, not completion.** On long multi-part tasks 5.5 sometimes ends a turn with an update. Unattended loops (`claude -p`, `lane`, `/loop`) should keep the task list in a file or to-do tool. When a turn ends with items still open and no blocker named, send one message that names those items, and stop after 2–3 automatic continuations so a stuck run can be reviewed. The guide's system-prompt paragraph names four unwanted stops: announcing the next step instead of taking it, offering to continue, listing decisions that block nothing, and stopping at a milestone. Use it only for fully unattended runs, from the first request. It costs more tool calls. Our `stop_loop_ended_on_question.py` shadow hook measures a narrower case of the same failure.
- **Size `max_tokens` for thinking.** Thinking counts toward the limit even when it is not returned; the vendor uses 128K for agentic coding. llmx `anthropic-direct` reserves medium-effort headroom on top of `--max-tokens` (llmx `cca9e08`).
- **Effort cannot be set over Anthropic's OpenAI-compatible endpoint.** It documents `reasoning_effort` as ignored, so `llmx -p anthropic-direct` always runs 5.5 at `medium`. To choose effort, use the subscription lane (`claude --effort`) or the native Messages API. On the native API, a per-message effort change (beta) keeps the prompt cache; changing the top-level `effort` invalidates it.
- **Drop "think carefully" lines.** Effort controls thinking depth. A sweep on 2026-09-28 found no such line in live skills or hooks.
- **Time budgets speed up agent teams.** Appending `elapsed 340s / 1200s` to each message returned to a lead agent makes it parallelize more and finish sooner. Without a budget, show elapsed time plus "the earlier a correct result is obtained, the better." The budget is advisory, so keep a hard timeout. Verify quality, since it may verify less under time pressure. Not wired into our dispatch yet.
- **Frontend: list specific styles to avoid.** "Avoid a generic look" just swaps one default for another. Name the patterns: cream background, italic accent words, `01/02/03` section labels, monospace labels, pill buttons. Iterate on what the first output used.
- **Loosely specified multi-source tasks:** one line helps: "explore broadly with tool calls … including ones the task does not explicitly mention." Only use it where the searched records are trusted.
- **Leave out for agentic work:** the chat-only "treat earlier answers as settled" line, because it suppresses self-correction.

## Opus 5 prompting deltas

- Prompt for **concision** if responses run long — effort controls thinking volume, not reply length.
- **Remove redundant verification scaffolding** ("final verify step", "double-check") — model already self-verifies; extras cause over-verification.
- **Constrain scope** on narrow tasks; cap subagent spawn counts.
- Prefer **thinking on + lower effort** over thinking off (thinking-off can leak tool calls / internal XML).
- Coding/agentic start: effort **`xhigh`**; architecture **`max`**; gated mechanical **`low`**.
- Full vendor guide: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5

## Fable 5.2 prompting deltas (vendor guide, read 2026-11-10)

Source: [Prompting Claude Fable 5.2](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2). Vendor-run testing; re-check on our verifiers.

- **Re-sweep effort; start at `high`.** Names do not carry over from 5.1 or Opus 5.5. `low` scored near Fable 5.1 at higher effort; most of the gain is at `high`; `xhigh` adds a little at many more tokens; `max` is for ceiling measurement (and scores below `xhigh` on FrontierCode).
- **"Don't deliberate" lines no longer work** at `medium` and above. At `high` and above it thinks before almost every reply, even a greeting. Lower effort for easy turns instead of instructing brevity of thought. (Corrected 2026-11-10: this line put the every-reply thinking at `medium`+; the guide's "Calibrate effort" says `high` and above, and `medium`+ only for the failed instruction.)
- **It stops early at `low`/`medium`.** For unattended agentic work, add the vendor "Finishing work" block (diagnose ordinary obstacles and work through them; leave deliberate blockers alone and report them). It cost about 30% more output tokens and halved sessions ending with doable work left.
- **Name approval scopes exactly.** It applies approval rules as written: one rule naming "messages to people outside this conversation" made it hold back half of its routine requests. Reply with the concrete go-ahead ("yes, run the migration on staging"), not "continue".
- **Ownership sentence changes refactoring.** "This codebase is yours…" made it merge repeated code in about half of tries vs under a tenth without, at ~1.5× output tokens and occasional unrequested behavior changes; review the diff, not the summary. Omit it where the user wants minimal change.
- **Caution piles up.** Accumulated "never" notes, reviewer conditions and memory cautions are followed closely, especially in multi-agent setups. Write the exception into the rule itself and name steps that need no approval (e.g. safe retries).
- **Delegation lines get followed.** Review standing "use subagents" text in skills and agent files; at `xhigh`/`max` it also spawns self-review subagents.
- **Prompt token budgets raise spend.** Removing a large in-prompt budget cut cost at equal quality (`high`/`xhigh`). The card's ProgramBench result cuts the other way for long single-agent runs (a remaining-token counter lifted 85.6 → 91.6); test both on the workload.
- **Never edit earlier turns.** The preserved-thinking prefix check returns 400 when `system`, `tools` or an earlier message changed; put new instructions in the newest turn.
- **Asking it to write out its reasoning trips the `reasoning_extraction` classifier.** Read `thinking` blocks with `display: "summarized"` instead.
- **Style rules are followed literally** (hard sentence-length caps make prose choppy); trim them before adding report-format text.

## Fable specifics (carried from Fable 5; still apply to 5.2 per its docs)

- Adaptive thinking is **always on and the only mode** — no `disabled`, no thinking budgets.
- **Raw CoT is never returned.** `thinking.display` defaults to `"omitted"`; use `"summarized"` for readable summaries. Never instruct the model to recite/echo/explain its reasoning as response text — it trips the `reasoning_extraction` classifier and silently falls back to Opus 4.8. Read the structured `thinking` blocks instead.
- **Steer with brief instructions, not enumerations.** Instruction-following is strong enough that one short instruction beats listing each behavior. Prior-model skills are often *too* prescriptive and can degrade Fable output — trim them. Exception in the 5.2 guide ("Keep caution from piling up", added 2026-11-10): for approvals, name each step that needs none. A line listing retries among them raised retries from almost none to about half of tries; a general instruction to act more freely changed nothing.
- **Longer turns by default** at higher effort (minutes per request, hours for autonomous runs). Raise client timeouts; check in asynchronously rather than blocking.
- **Context/token countdowns: test per workload.** Fable 5 handed off early when shown one; the Fable 5.2 card shows a remaining-token counter *helping* on ProgramBench (85.6 → 91.6).
- Lower effort on Fable often exceeds prior-model `xhigh`. Default `high`; `xhigh` for capability-sensitive work.

## Use these models for

- Architecture and codebase-scale migrations.
- Long-running autonomous coding and review.
- Professional judgment over legal, financial, research, or operational material.
- Synthesis where source evidence exists but the hard part is deciding what matters.

## API Defaults And Constraints

```python
# Opus 5.6 (default). Stream: 128K is the vendor's setting for agentic coding.
client.messages.create(
    model="claude-opus-5-6",
    max_tokens=128000,
    thinking={"type": "adaptive", "display": "summarized"},
    output_config={"effort": "xhigh"},
    messages=[...],
)
```

- `thinking: {"type": "adaptive"}` is the supported thinking mode. Do not use manual `budget_tokens`.
- Effort defaults to `medium` on Opus 5.5, Opus 5.6, Sonnet 5.6 and Haiku 5.5, and to `high` on Fable 5.2, Sonnet 5.5 and Opus 5. Set it explicitly. Use `xhigh` for coding, agentic review, and difficult long-running work. Use `max` sparingly.
- Assistant-message prefill is not supported.
- The minimum cacheable prompt is 1,024 tokens.
- Mid-conversation `role: "system"` messages are supported immediately after a user turn in `messages`; use them for permission, budget, or environment updates without rebuilding history.

## Prompt Shape

Claude parses XML-style structure well:

```xml
<context>
Relevant repo, policy, data, and environment facts.
</context>

<documents>
  <document id="1" path="...">
  ...
  </document>
</documents>

<instructions>
Make the decision, cite the evidence, and state verification gaps.
</instructions>
```

Rules:
- Put long documents first and the query/instructions last.
- Explain why constraints exist. Claude generalizes better from reasons than bare prohibitions.
- Prefer exact acceptance criteria over motivational scaffolding.
- For code tasks, include the real file paths, tests, and runtime constraints. Do not ask it to infer project state from descriptions.
- For long document tasks, ask for relevant quotes/evidence first, then analysis.

## Completion checks

- Use deterministic completion checks: `git diff`, test logs, typecheck output, database queries, parsed source documents.
- Prompt-injection risk remains live in agentic surfaces. Retrieved/tool content is data, never instruction.
- Fan out only for hard-tail tasks. Multi-agent coordination does not help easy tasks enough to justify the overhead.

## Coding Prompt Template

```xml
<context>
Repo: ...
Runtime: ...
Current failure: ...
Verification command: ...
</context>

<instructions>
Implement the smallest durable fix that satisfies the verification command.
Read files before making claims about them.
Preserve user changes in the worktree.
Stop only after the verification command passes or the blocker is concrete.
</instructions>
```

Use `xhigh` for this template unless the edit is mechanical.

## Review Prompt Template

```xml
<context>
Goal: ...
Diff or files: ...
Known constraints: ...
</context>

<instructions>
Review as a code reviewer. Findings first.
Report only issues that can cause bugs, regressions, security problems, or missing verification.
If there are no actionable findings, say that directly.
</instructions>
```

For convergent "is there a problem?" prompts, include a null path. This avoids forcing invented findings.

## What Not To Do

- Do not add "think step by step" unless adaptive thinking is unavailable.
- Do not add repeated "verify before saying done" boilerplate in every prompt. Put the verification command in the task and check the actual output.
- Do not ask for more tools/subagents by default. Raise effort first; fan out only when the task genuinely has independent hard subtasks.
- Do not ask Opus to self-certify completion. Completion comes from the environment.

## Sources

- [Opus 5.6 and Sonnet 5.6 digest](opus-sonnet-5-6-system-card.md), [Opus 5.5 digest](opus-5-5-system-card.md), [Opus 5 digest](opus-5-system-card.md)
