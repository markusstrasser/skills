---
name: llmx-guide
description: "Use when: /llmx-guide, writing llmx calls, debugging llmx failures, choosing model/provider, or reading/messaging a running Codex Desktop thread. Python/Bash gotchas — flags, transports, subscription vs API."
user-invocable: true
argument-hint: '[model name or issue description]'
effort: medium
---

# llmx Quick Reference

**Transport facts → mirror. Model judgment → `/model-guide`.** This skill is mechanics + footgun history only.

```bash
llmx info --write-mirror   # → ~/.claude/cache/llmx-routing.json — Read before dispatch
```

Profile-based dispatch with a context manifest: `~/Projects/skills/scripts/llm-dispatch.py` (the layer behind research-ops/observe/sweep; ad-hoc calls use the CLI). Library callers wanting structured status: `from llmx import dispatch, DispatchResult`.

> Detail files: [transport-routing.md](references/transport-routing.md) | [bare-lean-dispatch.md](references/bare-lean-dispatch.md) | [models.md](references/models.md) | [error-codes.md](references/error-codes.md) | [codex-dispatch.md](references/codex-dispatch.md) | [subcommands.md](references/subcommands.md) | [batch-apis.md](references/batch-apis.md)

**Cheap/lean one-off or low-token Fable review?** Read [bare-lean-dispatch.md](references/bare-lean-dispatch.md): `llmx chat --lean` / `--session KEY` strips CLI harness + tools (~40–60K input tokens saved on `claude-cli`), making it the canonical way to run high-volume subscription calls **and** token-conserving `claude-fable-5-2` packet/assumption reviews (`-e high` routine brief checks, `-e xhigh` meta-systemic/seam/verifier audits — no tools means `xhigh` cannot spawn subagents or re-search the repo). Reasoning tokens bill as output (`-e low` is cheaper AND better for structured extraction). Contract-tested: `tests/test_cli_contracts.py` (run `LIVE_CLI=1 pytest` after any codex/claude/cursor update).

**Opus with a Fable check?** `llmx chat -m claude-opus-5-5 --advisor fable` (claude-cli only; exit 2 on other transports; Python `LLM(...).chat(advisor="fable")`). Opus does the work and calls Fable as its advisor; the operator's tip (2026-11-30) is that this lifts Opus's quality while spending far fewer Fable tokens than running Fable. The saving comes from turns: Fable reads the whole conversation, uncached, only when Opus calls it, and writes only the advice. In `--mode agent` with a tool step, Fable read 30K tokens against Opus's 81K over the run. A one-shot chat saves little: Fable read 62K on the default profile, about what it would read as the main model (61K), so the only saving is its shorter output, and Opus bills on top. `--lean` keeps the advisor's read small (3.9K). The usage row keeps `served_model` as Opus and puts the advisor's tokens and cost in `note`. The measured calls asked for the advisor in the prompt; whether Opus calls it unprompted is untested. `claude -p --advisor fable` works the same way outside llmx.

**Messaging a Codex agent running in ChatGPT.app?** The only programmatic route is to queue: `~/Projects/skills/bin/codex-thread queue <uuid> --message <text>` (it lands when the thread's current turn ends; `codex-thread status <uuid>` shows the queue and turn state). There is no programmatic send-now since the 2026-11-22 app build removed the IPC router — to reach a running turn now, click "Steer" in the app. See [codex-dispatch.md](references/codex-dispatch.md#live-codex-desktop-threads).

**Messaging a live Claude Code session non-interactively?** Use `llmx send`: `llmx send --list` discovers active local Claude sessions (`claude agents --json`) and their permission-mode class; `llmx send <name-or-uuid-prefix> "text"` (or `-f FILE`, `--dry-run`, `--json`) sends verbatim plain text via a lean, hook-isolated, tool-locked subscription relay (`claude-haiku-5-5 -e low`, `--tools ListAgents,SendMessage`, `--mode auto` matching the target's `bypass`/`prompt` class so delivery does not trigger a permission-class hold dialog, verifying the raw `SendMessage` `tool_result` JSON). Note: `llmx send` is one-way — the default summary tells the recipient not to `SendMessage` back to the ephemeral relay.

**Measuring spend / "cost per X"?** Don't build a usage dispatcher: llmx logs every call (claude-cli, grok-cli and codex-cli included) to `~/.claude/llmx-usage.jsonl`; roll up with `python ~/Projects/llmx/scripts/usage_summary.py --by caller` (reasoning counted as output). `prompt_tokens` is TOTAL input, partitioned by `cached_tokens`/`cache_write_tokens`. A stale PRICING table gets fixed in place, not forked. History: [footgun-history.md](references/footgun-history.md).

## Canonical patterns

**Current picks:** `gpt-6.2-sol`, `gpt-6.2-astra`, `claude-opus-5-5`. Gemini is off the default menu since 2026-11-25 (operator: reduce Gemini calls "unless really necessary ... not as habit"): reach for it only for something the subscription lanes cannot do (Deep Research, multimodal embedding, video or audio input, or a Google-only result to check), plus the one Neon call on the critique `arch` axis. DeepSeek V4.1 Flash runs on LithosAI only (`-p lithosai`, tiers `deepseek-flash`/`-fast`/`-ultra`); DeepInfra is retired. Ids, prices, effort: [models.md](references/models.md).

### Probe (before subscription dispatch or critique batches)

```bash
llmx chat --dry-run --subscription -m MODEL -e max
```

Critique harness (hard gate before parallel axes):

```bash
uv run python3 ~/Projects/skills/critique/scripts/model-review.py --preflight
# writes .model-review/preflight-latest.json; nonzero = transport/readiness failure — abort
```

### Subscription dispatch (`--subscription` replaces `--lite bare`)

**Claude: NEVER `anthropic-direct`/API by default.** Subscription only unless the user explicitly requests metered API billing.

```bash
llmx chat --subscription -m claude-opus-5-5 -f ctx.md -o out.md "query"
llmx chat --subscription -m claude-fable-5-2 -f ctx.md -o out.md "query"
llmx chat --subscription --lean -m claude-fable-5-2 -e high -f packet.md -o review.md "Review assumptions."   # low-token Fable packet review (zero harness/tools; -e xhigh for meta-systemic/verifier audits; + --session KEY for follow-ups)
llmx chat --subscription -m claude-sonnet-5-5 -f ctx.md -o out.md "query"   # also claude-haiku-5-5
llmx chat -p codex-cli --subscription -m gpt-6.2-astra -f ctx.md -o out.md "query"
llmx chat -p codex-cli --subscription -m gpt-6.2-sol -f ctx.md -o out.md "query"   # current Codex CLI
llmx chat --subscription -m grok-4.7-high -f ctx.md -o out.md "query"       # no cursor- prefix; re-list with cursor-agent models
llmx chat -p grok -m grok-4.7 -e high -f ctx.md -o out.md "query"           # Grok Build CLI lane (subscription-only; grok CLI 1.0.41 lists 4.7 as default)
# Neither Grok line is for reviews (Markus 2026-10-30): reviews run on Astra or Opus.
```

Repository-coupled agent review (caller cwd, project rules, native CLI tools):

```bash
llmx chat --subscription --mode agent -m claude-opus-5-5 -e max \
  --timeout 3600 -o out.md "Inspect this repository read-only; cite file:line evidence."
```

`--mode agent` is a workspace agent. Legacy `--lite research` is an isolated
research-MCP-only profile; they are intentionally not aliases.

Metered lanes (no subscription CLI):

```bash
llmx chat -m gemini-4-neon -e high --flex -f ctx.md -o out.md "query"      # effort low|medium|high only
llmx chat -p lithosai -m deepseek-flash -e high -f ctx.md -o out.md "query"  # -e none turns thinking off
llmx chat -p subq -e low -f big_ctx.md -o out.md "query"                     # 4M context ($0.10/$0.01 cached/$0.50); effort minimal..max (default high)
```

Strips API-key env on Claude/Codex subscription paths. If you see "Credit balance is too low", you hit API-key billing, not local subscription auth.

### Smoke (live, tiny)

```bash
llmx chat --subscription -m claude-opus-5-5 -e low \
  -o /tmp/llmx-claude-smoke.md "Reply exactly OK."
```

## Before You Call — checklist

1. **Read mirror** — `~/.claude/cache/llmx-routing.json` (regenerate with `llmx info --write-mirror`)
2. **Probe** — `--dry-run --subscription` or `model-review.py --preflight` before critique batches
3. **Prompt is POSITIONAL; `-p` is PROVIDER** in `llmx chat` (`llmx vision` inverts this)
4. **`-o FILE`** — never `> file`; background mode requires `-o`
5. **`--timeout` explicit** when the caller owns a tighter budget; `llmx` now defaults agent mode to
   at least 1800s and max effort to 3600s, but an explicit 1800–3600s bound remains clearer in scripts
6. **Context files** — repeatable `-f a.md -f b.md` concatenates with `=== File: path ===` boundaries (fixed; do not pre-merge unless you want a custom layout). Library: `llmx.api.dispatch(..., context_paths=[...])`.
7. Gemini packet reviews can use headless Antigravity on consumer account quota. List exact model/effort pairs with `agy models`, then run e.g. `llmx chat -p agy -m gemini-4-neon -e high -o out.md "Review this"`. The metered Developer API remains `-p google` and supports `--flex`.
8. **Exit 6 = billing or plan usage limit exhausted** (not retryable; a plan limit's message carries its reset time); exit 3 = rate limit (retry/backoff)

## When llmx Fails

Never swap to a weaker model as a fix. Check exit code → stderr JSON → `--debug` probe on a tiny prompt. See [error-codes.md](references/error-codes.md).

## Audit-plan critique (mechanics only)

Routing table: `critique/lenses/repo-audit-plan-review.md`. Preflight via `model-review.py --preflight`. Critics: `--subscription` (Claude) + `-p codex-cli` (GPT), background, `-o`, no skill-prescribed `--timeout`.

## Footgun rules (one line each; when a call misbehaves in a way listed here, read [footgun-history.md](references/footgun-history.md) for the incident and fix commit)

1. `-p agy` requires an account-entitled model and effort. CLI quota or selection failures stop the call.
2. GPT xhigh: `--timeout 1800–3600`; `--max-tokens` is the visible-output budget (reasoning headroom added).
3. Never `> file` or a bare pipeline: `-o` + `set -o pipefail`; don't `2>/dev/null` diagnostics.
4. Python: list args + `input=`, never `shell=True` with a prompt (parens break it).
5. Model 404: hyphens not dots; check [models.md](references/models.md).
6. Fable: `--subscription -m claude-fable-5-2` (5.1 retired 2026-11-10, exit 2 names the successor); never fall back to paid API or usage credits without authorization; verify Agent-tool Fable pins via `/model-guide`.
7. Grok: rederive slugs from `cursor-agent models`, never memory. Current `grok-4.7-{low,medium,high,xhigh}[-fast]`, no `cursor-` prefix; `-e` is ignored on cursor-cli; bare `grok-4.7` is xAI / Grok Build (`llmx chat -p grok`). xAI API 403 `API key is currently blocked` = key status, not geo: rotate/unblock, use the Cursor pool meanwhile. Critique `grok` axis (repo workspace) and `llmx -p cursor` (empty cwd, packet-only) are not substitutes. Since 2026-10-30 no review runs on Grok or Cursor (Markus: Astra or Opus; his Cursor subscription is unverified, so cursor-agent may bill); on Astra's plan limit reviews run on Opus.
8. Shelling llmx from Python: `Popen(start_new_session=True)` + `communicate(timeout)` + `os.killpg` on expiry; `subprocess.run(capture_output=True, timeout=)` can hang forever at 0% CPU.
9. Zero-byte `-o` after a timeout is transport failure, never reviewer evidence. After changing `--mode agent`, live-smoke with `pwd` + `git log` (workspace agent keeps caller cwd; `--lite research` stays isolated).
10. Claude subscription: omit `--max-tokens` (the CLI rejects it); set an explicit `--timeout`.
11. Validate outputs by content, never by rc alone (a Stop-hook reply once came back as rc=0).
12. Usage rows before 2026-10-12 under-report claude-cli/grok-cli input; a `[DEGRADED]` usage note means unknown or missing token fields.
13. `--mode agent` implies `--auth subscription` for GPT/Claude. The Antigravity packet transport requires chat mode.
14. DeepSeek: short tier aliases (`deepseek-flash-fast`) need `-p lithosai` (bare `deepseek-flash` goes to the DeepSeek platform); `-ultra` 429s "at capacity" under concurrent calls, so fan out on base or `-fast`; never send `promptCacheKey` (400). `-p deepinfra` and `deepinfra/…` ids exit 2 (retired 2026-10-26).
15. Gemini `--max-tokens` caps thinking and visible output together; llmx adds no headroom there. Neon at `xhigh` thinks about 57K tokens even on a 2K-token prompt: at 32000 it returns nothing (exit 5, still billed) and at 65536 the answer is cut at the ceiling. Pass `--max-tokens 65536` and use `-e high` for long answers; keep `xhigh` for short ones.
16. SubQ (`-p subq`): `subq-savant-1.4` pins `temperature=1.0` and rejects `-e none` (400; llmx clamps temp and rejects `none`). `subq-snap-1.2` returns 400 on `/v1/chat/completions` — call `POST https://api.subq.ai/v1/systemone` directly (`questions` is a dict keyed by id, each with `type` + `instructions`). Standard endpoints retain 60d: no donor/PHI data without ZDR.

`--lite bare` still works; `--subscription --mode chat` is canonical.

$ARGUMENTS

## Known Issues
<!-- Append-only. Session-analyst may suggest additions. -->
- **[2026-07-16, historical: then-gpt-5.6, applies to the gpt-6 codex-cli lane] codex-cli --subscription lane runs with NO tools/web/file access (transport banner confirmed 2026-07-16) — "verify via search" instructions in dispatch prompts are silently no-ops on this lane; route search-dependent verification to researcher-type curators or claude lanes with MCP**
