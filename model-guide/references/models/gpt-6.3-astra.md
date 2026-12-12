# GPT-6.3 Astra

Use `gpt-6.3-astra` on the Codex subscription by default. Pin the effort when the result depends on it.

| Job | Effort | When to change |
|---|---|---|
| Extraction, triage, bounded chat, premise and diff scouts | `low` | Use Sol low for cost-sensitive batches with a reliable check. |
| Implementation, tool use and full reviews | `medium` | Start here when a missed issue is hard to detect. Sol medium is a cheaper option for testable work. |
| Formal reasoning and consequential audits | `high` | Use `xhigh` or `max` for a specific hard problem or an explicit request. |

[Measured task costs](../BENCHMARKS.md) explain why Sol remains useful. The [November audits](gpt-6.2-astra.md) measured the previous model.

```bash
llmx chat --subscription --lean -m gpt-6.3-astra -e low -f packet.md -o result.md "Extract the requested fields."
llmx chat --subscription --mode agent -m gpt-6.3-astra -e medium -o review.md "Review the change read-only. Cite file and line."
```

[OpenAI's model card](https://developers.openai.com/api/docs/models/gpt-6.3-astra) lists a 1.05M API context, up to 922K input and 128K output. The installed Codex catalog defaults to 272K. Standard API rates in USD per million tokens are $8 fresh input, $0.40 cached and $40 output. Above 272K input the full request costs $16, $0.80 and $60 respectively. Reasoning is part of output.

The [migration guide](https://developers.openai.com/api/docs/guides/latest-model) excludes Pro and Ultrafast. Use Standard. Fixed API efforts run from `low` to `max`. Persistent reasoning is separate from these settings. Keep existing task limits and explicit overrides.
