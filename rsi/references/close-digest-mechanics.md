# `/rsi close` — Tier-1 Close Digest & Evidence Mechanics

Reference commands for Mode 2 (`/rsi close`) when a Tier-1 close digest exists or was nudged at `SessionStart`. Works across Claude Code, Codex, and Antigravity (`agy`).

## 1. Load or drain the digest

```bash
# Claude Code sets CLAUDE_SESSION_ID; on Codex/agy pass your session UUID or "" for newest pending in this project
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py \
  --latest-digest "${CLAUDE_SESSION_ID:-}"
```

- **Peer-safety:** `.claude/current-session-id` is shared by every session in the checkout and holds whichever wrote last, so with a peer session it can name the peer — **never ack blindly from `.claude/current-session-id`**.
- Selects the last `reflect.close-digest.v1` row (never a `close-ack.v1`; blind `tail -1` returns an ack). Accepts a full ID or unique ≥8-char prefix. An empty session arg picks the newest **pending** digest in the current project (`--any-project` crosses projects). Digests past the 14-day transcript horizon emit `[STALE-DIGEST: …]` on stderr.
- If exit 1 (no digest), drain the queue once and retry:

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --drain
```

`--drain` prints `N intents read, M digests written, K skipped (…)` and exits nonzero on a silent zero. Still no digest after a clean drain → no Tier-1 digest to ack; complete the closeout rubric and docs/checkpoint sync only.

## 2. Verify one load-bearing claim

Read `real_issue_kinds` + `verify_hint` in the digest:
- `unsupported_completion` → **fabrication risk**: re-run the claimed-successful command and confirm exit/output.
- `user_rescued_failure` → verify the fix actually landed (test exit / gate / hash), not the recovery narration.
- `goal_achieved` / `operator_flag` → verify the achievement or operator flag directly (never trust a proxy evaluator).

Pick ONE concrete claim (pipeline state/hash, test exit code, artifact hash/`gate_truth`). Record command + output snippet. If verification fails, report failure and do not attach evidence.

## 3. Capture structural lesson, hindsight & ack

Write at most **one** durable capture where the next session finds it: a topic memory file (`project_*.md`, `research/`, `decisions/`) + one `MEMORY.md` pointer line (never paste session blocks into `MEMORY.md`; compact if index nears ~17 KB / 24 KB limit), OR at most one `[obs]` line in the project's improvement log / `MAINTAIN.md`.

### RSI-hindsight close

If the human asked "why didn't you find…" / RSI-meta this session, do **not** chat-apologize — cite the file artifact:

```bash
just -f ~/Projects/agent-infra/justfile rsi-hindsight-enqueue
# Read artifacts/rsi-hindsight/LATEST.md — quote the matching queue row id
```

Convert the top matching row into a maintain draft or detector proposal (`maintain-candidates.json`), then leave the row queued for `/observe maintain`. Do **not** expand REDISCOVERY regexes while the `over_caution` ablation window is open.

### `operator_dx_reflex` schema

When `operator_dx_reflex` is non-empty or `operator_dx` is in `real_issue_kinds`, fill four fields for the top intervention (max one action):

```json
{
  "operator_added_value": "what the operator contributed",
  "miss_class": "discovery|tool_reuse|stopping|dx|queue|eval|other",
  "would_have_prevented": "existing tool|new hook proposal|skill update|backlog row|noop",
  "action_taken": "path written OR explicit noop reason"
}
```

- Obvious no-downside local fix → do it, cite path in `action_taken`.
- Global/hook-level → write one steward proposal, cite path in `action_taken`.
- No strictly-better change → `would_have_prevented: noop` + reason in `action_taken`.

### Optional evidence attach & ack

`fm.py attach-evidence` is optional (`fm-evidence.jsonl` is auto-fed); run only when verification surfaced novel evidence:

```bash
cd ~/Projects/agent-infra && uv run python3 scripts/fm.py attach-evidence <FM_ID> \
  --session <SESSION_ID> --quote "<verified fact + command output>"
```

Ack the digest (append `--hindsight` only when you have a real `DERIVABLE` / `NON-DERIVABLE` judgment — never write empty stubs):

```bash
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --ack <SESSION_ID> \
  --hindsight '{"item":"operator:<slug>","grade":"DERIVABLE","evidence":"<what operator added>","gap":"<would_have_prevented>"}'

# Or plain ack:
uv run --project ~/Projects/agent-infra python3 \
  ~/Projects/agent-infra/scripts/reflect_session_close.py --ack <SESSION_ID>
```

`--ack` takes a full ID or unique ≥8-char prefix (`--any-project` for another project).

## 4. Optional steward proposal (max one)

Only when a concrete, reversible guard prevents recurrence and passes the **backpressure gate**: skip entirely if `just steward-reconcile` reports >40 open (queue frozen until drained via `just questions-drain --dispatch`). Write to `~/.claude/steward-proposals/YYYY-MM-DD-<slug>.md` (`/observe maintain` reads on next tick). Prefer deleting cruft or attaching evidence over adding new infrastructure.

## Related

- ADR: `agent-infra/decisions/2026-06-15-rsi-session-close-gate.md`
- Capture: `agent-infra/scripts/reflect_capture.py`
- Digest: `agent-infra/scripts/reflect_session_close.py`
- Deep multi-session retro: `/observe retro`
