# GPT prompting and Astra migration

Verified 2026-12-11 against [official model guidance](https://developers.openai.com/api/docs/guides/latest-model). Preserve the requested model and workload: a migration does not collapse a cost-tier router, replace an evaluation baseline or authorize API spending.

## GPT-6.3 Astra and GPT-6.2 Sol behavior

The shared global instructions own the general defaults. Apply them when writing a GPT brief:

- State the task, relevant inputs, success criteria and action boundaries. Tell the worker to finish authorized work and make routine assumptions; keep genuine missing decisions visible. A side question or new requirement steers the active task.
- Carry existing authorization forward. Prepare the reviewable result before an outstanding approval. User instructions outrank skill guidelines; a skill-driven pause must identify the exact file, instruction and reason.
- Request concise, plain prose and only the output structure needed by the consumer. Astra already tends toward detailed formatting; do not prepend `Formatting re-enabled` by habit.
- Delegate bounded independent work when it improves time or quality. Preserve parent judgment, file ownership and artifact contracts. Do not require a panel for a single-source lookup or forbid useful delegation across all research.
- Specify the checks needed for the change. Complete them, then stop repeating or broadening checks unless new evidence warrants it. Persistence and verification are useful behavioral instructions; avoid elaborate prescriptions for private reasoning.

These are vendor-recommended starting points, not local performance measurements. Validate a changed brief on representative tasks, including an authorized continuation, a genuinely gated action and a small edit that should stay small.

## Orchestrating Astra on measurable objectives & moonshot threads

The following workflow came from GPT-6.2 Astra runs. Recheck it against the current model before assuming the same strengths.

- **Verify the eval before spawning Astra:** Have the orchestrator + operator define the exact objective, metrics, constraints, and sound verifier first. Hand Astra a locked measurement target rather than an open-ended conversation.
- **Buffer readability and steer drift:** Keep operator communication and periodic check-ins on the orchestrator (Neon), which translates Astra's dense specialized output into readable summaries and redirects Astra threads when they drift off objective. Neon's summary is not the result: read completion and numbers from the Astra thread's own log, because Neon has [written a fake task result](BENCHMARKS.md#working-style-neon-and-opus).
- **Explicitly prompt out-of-the-box exploration via a moonshot thread:** Astra stays conservative by default unless explicitly told to think outside the box. Alongside the main hillclimbing Astra thread, spin up a parallel moonshot thread with an explicit prompt (*"be unreasonably ambitious and try unorthodox hypotheses; feed validated learnings back to improve the main Astra thread"*).

## When migrating an Astra or Sol caller

1. Preserve the effective reasoning effort. Map `none`/`minimal` to `low`; both models support `low`, `medium`, `high`, `xhigh` and `max` in the documented API. Check the specific CLI/runtime's supported settings separately.
2. Use Responses for tool calling. Plain-text Chat Completions remains supported; a text-only caller does not need a new tool loop.
3. Omit unsupported sampling/logprob parameters: `temperature`, `top_p`, `top_logprobs`; also Chat Completions `logprobs` and Responses `message.output_text.logprobs` in `include`.
4. Keep the Responses conversation prefix unchanged and append new instructions. Prefix edits can drop reasoning items and reduce cache reuse.
5. If migrating an existing older-GPT cache-retention caller, use the documented `prompt_cache_options.ttl` replacement. No existing cache parameter means no migration is needed there.
6. GPT-6.3 Astra supports Standard, Fast and Batch. Drop Pro mode and Ultrafast when moving an Astra caller. Keep Standard on headless Codex.

Verify request construction and command parsing offline first. Keep pricing/admission and authorization controls; a mocked request is not a successful live API call. Optional async tools and WebSocket steering need an actual caller and their specific documentation.

## Other GPT models and historical evidence

Use the official guide for the exact model and current transport. Keep strict output schemas when a real consumer needs them, preserve source identity, and supply decisive code/data instead of vague task labels. For technical/numerical work, specify which calculations require independent checking.
