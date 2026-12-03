# SubQ — ultra-long-context scout & fast decision model (Subquadratic)

Built on Subquadratic Sparse Attention (SSA). Two distinct API products — neither replaces Opus/Astra/Neon on deep architecture or subtle math, so use them as **wide-aperture scouts and cheap classifiers** feeding deterministic tests, oracles, and primary checks.

## Models & live-verified contract (probed 2026-12-02)

| Model | Endpoint | Context | $/MTok in / cached / out | Notes |
|---|---|---|---|---|
| `subq-savant-1.4` (`subq-savant-latest`) | OpenAI-compat `/v1/chat/completions` (`llmx chat -p subq`) | **4,000,000** | $0.10 / **$0.01** / $0.50 | Always reasons (`completion_tokens` includes `reasoning_tokens`). Temp fixed at `1.0`. |
| `subq-snap-1.2` (`subq-snap-latest`) | Custom `POST /v1/systemone` (direct HTTP; 400 on `/v1/chat/completions`) | **384,000** | $0.04 / — / **free** | Typed decisions (`noul`, choice, score) + calibrated probabilities; text + images; option-order invariant (vendor claim). |

- **Key & scope:** `SUBQ_API_KEY` in Keychain (`secret-env`), exported only as `SUBQ_API_KEY_METERED` (`~/dotfiles/scripts/secret-env-policy.sh`); `llmx` promotes it in-process.
- **Parameter constraints (live-probed 2026-12-02):**
  - `temperature`: must be `1.0` or omitted (anything else returns `400 unsupported_value`). `llmx` clamps this automatically.
  - `reasoning_effort`: accepts `minimal`, `low`, `medium`, `high` (default), `xhigh`, `max` (docs list `low`/`high`/`max`); `none` returns `400 "Thinking cannot be disabled for this model."` (`llmx` rejects `none` before the wire).
  - `subq-snap-1.2` returns `400` on `/v1/chat/completions`; call `POST https://api.subq.ai/v1/systemone` with `{"model": "subq-snap-1.2", "state": ..., "questions": {"<id>": {"type": "noul", "instructions": ...}}}` (key via `~/dotfiles/scripts/secret exec SUBQ_API_KEY -- ...` or `metered`).

## Vendor-claimed benchmarks (unmeasured locally)

- **Savant 1.4:** RULER @ 4M = 92.6%, AA-LCR = 84.5%, LongBench V2 = 68.0%, DeepSWE = 66.4%; TTFT ~10s @ 1M, ~45s @ 4M.
- **Snap 1.2:** AA Decision Index v2.1 = 73, Decision RULER = 96.3, Decision LCR = 74.0; latency ~0.7–1s @ 100K, ~2.5s @ 384K.

## Privacy / data-retention watch-item

Standard SubQ endpoints retain payloads up to **60 days** (no model training, but **not ZDR** unless enterprise ZDR/BAA is explicitly enabled). **Never send real donor genomic or personal health data** (`genomics` / `phenome` donor cohorts) to SubQ; restrict to codebases, public literature (`paper_evidence/`), GIAB/HG002, synthetic fixtures, and Arena traces/screenshots.

## High-fit workloads

- **Cached whole-repo parity audits (`Savant 1.4`):** pack two multi-hundred-K-token codebases together (e.g. `arena-core` + AzerothCore `Spells/`+`Unit/`, or `genome-engine` + production stage slices) at ~$0.01/M cached input per follow-up query.
- **Unchunked corpus/literature sweeps (`Savant 1.4`):** full VCEP specs + primary papers + config registries in one pass without RAG loss.
- **High-volume trace, diff, and screenshot triage (`Snap 1.2`):** score hundreds of Arena fight traces, `ARENA_SHOT_BATCH` HUD renders, or HG002 `prod_diff` rows into prioritized queues.
