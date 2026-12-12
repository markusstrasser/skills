# Transport — verified lanes and llmx facts

> Moved from model-guide/SKILL.md on 2026-09-25 (principle-first rewrite; skills HEAD before the rewrite). Retired-model content pruned 2026-09-25 (git history keeps it). Source lines: L31-46, L104-117, L146-161.

## Verified Transport — configuration and execution evidence

| Lane | Verified state | Practical limit |
|---|---|---|
| Codex / `llmx chat --subscription` | 2026-12-11, Standard, CLI 0.177.1. The rollout `token_usage_record.model` confirmed `gpt-6.3-astra` and `gpt-6.2-sol` on 10 calls each. | The local catalog defaults to 272K for Astra and 500K for Sol. The direct API was tested with mocked requests only. |
| `claude -p --model <id or alias>` for the 2026-11 Claude tiers | **Live 2026-11-10**, CLI 2.1.321, key stripped: `claude-fable-5-2`, `claude-sonnet-5-5`, `claude-haiku-5-5` and the aliases `fable`, `sonnet`, `haiku`, `opus` each answered; JSON `modelUsage` named `claude-fable-5-2`, `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-opus-5-5` respectively | The aliases moved on each release day, so every alias-pinned agent already served the new model before this guide knew it existed. Subscription never permits silent API fallback. |
| Interactive Claude Code | 2026-11-10: operator set Opus 5.5 as the saved default via `/model`. Earlier: `claude-fable-5-1[1m]` (2026-09-01 to 2026-09-22) | Existing September 2 local billing evidence is recorded in agent-infra’s Fable memo §10. Plan allowance and current remaining usage are separate. |
| Claude Agent-tool model pins | Opus pins recovered in the July 29 observations; Fable pins have no later verification here | Treat old failures as dated evidence. For model-sensitive evaluations inspect the provider run record; self-report alone is not independent proof. |
| `opus` alias (`claude -p --model opus`) | 2026-09-22 probe, CLI 2.1.280, key stripped: JSON `modelUsage` reports `claude-opus-5-5` | The alias moved from Opus 5 to 5.5 on release day for every alias-based lane (`opus-low`, `--model opus` scripts). The Agent-tool `model: opus` pin was not probed. Pin `claude-opus-5` where Opus 5 behavior is required. |
| `llmx chat --subscription -m claude-opus-5-5` | 2026-09-22 dry-run: `claude-cli`, subscription auth, exact ID, no warnings | Configuration only; no live llmx canary. The `lite_allowed_models` mirror does not list 5.5 yet. |
| Cursor Grok 4.7 | **Verified live 2026-09-23** with `cursor-agent` signed in: `cursor-agent models` lists 4.7 as `grok-4.7-{low,medium,high,xhigh}[-fast]` — no `cursor-` prefix; the 2026-09-22 guess `cursor-grok-4.7-*` does not exist. Critique pin corrected to `grok-4.7-high`. `-e` is ignored on cursor-cli. | The IDE subagent slug `grok-4.7-high-fast` seen 2026-09-22 was already the real CLI form, not a separate IDE-only id. |
| Grok Build CLI (`~/.grok/bin/grok`) | Updated 1.0.13 → **1.0.41** 2026-09-23; `grok models` now lists `grok-4.7` (default) and `grok-4.7-build-fast`. Live: `grok -p -m grok-4.7` replied; `grok-4.7-max` refused. | Every call carries ~26K tokens of CLI context. llmx default for `-p grok` is `grok-4.7`; |
| SubQ (`llmx chat -p subq` & `/v1/systemone`) | **Live 2026-12-02** via `SUBQ_API_KEY_METERED`: `GET /v1/models` listed `subq-savant-1.4`, `subq-savant-latest`, `subq-snap-1.1/1.2/latest/preview`; `llmx chat -p subq -e low` returned `OK` from `subq-savant-1.4`; `POST /v1/systemone` returned `200` `noul` probability from `subq-snap-1.2`. | `temperature != 1.0` and `reasoning_effort=none` return 400 (`llmx` clamps/rejects both); `subq-snap-1.2` returns 400 on `/v1/chat/completions`. Standard endpoints retain 60d (no donor/PHI without ZDR). |

Validate the actual lane a
caller uses; an alias or successful dry-run establishes configuration only.

## Transport facts (llmx — not judgment)

**Read before dispatch:** `~/.claude/cache/llmx-routing.json` (regenerate: `llmx info --write-mirror`). Transport table, effort maps, exit classes live there — not in this skill.

**Claude policy:** NEVER `anthropic-direct`/API by default. Subscription only (`llmx chat --subscription`, `claude -p` with key stripped, Agent tool) unless the user explicitly requests metered API billing.

**Probe subscription path before critique batches:**

```bash
llmx chat --dry-run --subscription -m claude-opus-5 -e max
# or: uv run python3 ~/Projects/skills/critique/scripts/model-review.py --preflight
```

Mechanics and footguns: `/llmx-guide`.

- **`llmx vision` is multi-provider as of 2026-07-22 (llmx `2b12289`) — it used to be Gemini-only
  and off-ledger.** It now routes through the normal dispatch path, so `-m` takes any
  vision-capable model id (`gemini-3.8-flash`, `gpt-6.3-astra`, `gpt-6.2-sol`, `claude-opus-5`),
  provider is inferred, and `-e` effort works. Three consequences worth knowing:
  (1) it is **spend-guarded** like everything else (the Gemini `LLMX_GEMINI_OK=1` gate it
  also enforced was removed on 2026-10-14);
  (2) it **writes real token counts to the usage ledger**, so vision cost no longer has to be
  estimated (evals/figure_vision_bakeoff had been substituting a `len(response)/4` proxy);
  (3) media **fails loud** rather than being dropped — video to an OpenAI-compat endpoint, an
  oversized inline upload, or any media sent through a CLI transport (claude-cli/codex/cursor)
  raises, because a model asked about a figure it never received invents an answer.
  Footgun retained for back-compat with the documented convention: in `llmx vision`, `-p` is the
  PROMPT, not `--provider` (use `--provider` to override the inferred one).
  **This unblocks a cross-family vision judge**, which the figure-vision eval previously could not
  have — its qualitative judge was Gemini-flash grading a Gemini-flash candidate, a same-family
  COI it documented as forced by the tool. Pass `--judge gpt-6.3-astra` there now.
