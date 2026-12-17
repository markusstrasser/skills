---
name: modal
description: "Use when: Modal launch/deploy/run/debug, `from modal import`, pre-launch checklist, failure triage, Volumes, GPU/resource sizing, spend, CLI/SDK parity. NOT generic cloud (/bash only)."
---

# Modal jobs

Single-machine CPU or T4/L4 GPU jobs on public data that need no pinned container image should run on prepaid Colab units first: read [colab-compute.md](references/colab-compute.md) before launching on Modal.

## Version baseline · 2026-12-08

PyPI's only stable release after 1.6.4 is **1.7.0** (Dec 1). It requires Python 3.11+ for the SDK and Function images, and retires Network File Systems in favor of Volumes. Its notes announce no change to Function retries, preemption, execution timeouts, client deadlines, or detach. [Modal 1.7.0 changelog](https://modal.com/docs/sdk/py/releases#170-2026-12-01) · [PyPI releases](https://pypi.org/pypi/modal/json)

The shell CLI is **1.6.4**. Read the consuming repo’s lockfile for its pin, and match `modal --version` to `uv run python3 -m modal --version`. [Version history, CLI alignment and Volume versions](references/changelog.md)

## Pre-launch checklist

1. Refuse dirty upload paths (staged, unstaged or untracked). Log HEAD. If peers are editing, upload from an isolated checkout of that revision.
2. Name the question, expected artifact and progress log. Tag `question_id`, `run_id` and `stage`.
3. Size shards from the last comparable run. Set execution timeouts to measured maximum shard wall time +50%. Bound client waits separately.
4. Cap `max_containers`. Print expected cost from measured container-hours × rate, and worst case summed over every shard at timeout × attempts × rate. Check remaining budget and Live Usage (>85% rules out long jobs).
5. Run the memory-heaviest step on the release’s real inputs (locally, or in one probe container when the inputs are too large) at both container and engine memory limits. Require success and record peak RSS.
6. Plant a partial publish and replay. Replace that input’s incomplete tree, validate and commit outputs, then write and commit `.SUCCESS`.
7. Key expensive steps by input, code and config digests. Test same-content reuse and changed-content invalidation.
8. Over 30 min, put coordination in a remote Function. Use `driver.spawn(...)` under `modal run --detach` or against a deployment. Save the call ID for polling.
9. Verify downloads against a producer SHA-256 or fully decode and validate before accepting them.
10. Before relaunch, deduplicate by run and stage against `modal app list --json`. Reattach to matching live work.
11. Parse the script, build the image, smoke a subset (<5 min) through every stage, checkers included, inside the built image (its tool versions can differ from the laptop gate's), then canary one real-density unit (e.g. one full chromosome) end-to-end through **every** stage — never stop before tail stages like score retrieval or publish. Verify `projected_total < 0.7 × timeout`, default `--no-replay` on the first run of changed code (never auto-replay `FunctionTimeoutError`), and log phase rate/elapsed so slow stages self-abort early instead of burning to timeout. Re-smoke fixes. [Probes](references/debugging.md#launch-probes)

## Failure categories

| Category | Symptom | Guard | Reference |
|---|---|---|---|
| Preemption / restart | `Worker disappeared`, then publish raises `FileExistsError` | Replace partial output on replay. Verify fresh progress. | [Checkpoints](references/checkpointing.md#restartable-publishes-and-content-keyed-checkpoints) · [Retries](references/preemption.md) |
| Memory | DuckDB cannot allocate 256 KiB with RAM to spare | Reproduce under engine and container limits. | [OOM incident](references/known-issues.md) |
| Timeouts / stalls | Shard times out or client deadline expires while queued | Never auto-replay `FunctionTimeoutError` (only preemption). Abort on phase rate < needed throughput; check worker start, shard walls, empty fan-out, stalled Volume RPCs. | [Timeouts](references/debugging.md#timeout-sizing) · [Gotchas](references/gotchas.md) |
| Client / coordinator death | Laptop sleeps between remote calls | Move the dispatch loop off-host. Reconnect by call ID. | [Disconnects](references/gotchas.md) |
| Code identity at dispatch | Uncommitted edits ship or tracebacks show old lines | Check upload HEAD and answering container ID. | [Dispatch](references/known-issues.md) · [Redeploys](references/gotchas.md) |
| Volume consistency / commit | Missing output or stale reader | Copy to mount, commit, publish marker. Isolate writers. Reload once. | [Volumes](references/volumes.md) · [Checkpoints](references/checkpointing.md) |
| Download integrity | Right size, corrupt page or missing rows | Verify digest or full decode before promoting file. | [Download incidents](references/known-issues.md) |
| Spend / budget kill | Gate refuses affordable run, bill spikes, “workspace disabled” | Reprice measured work. Check fan-out, retries, Live Usage and tagged billing. | [Budget](references/budget-and-spend.md) |
| Scheduling / capacity | Zero containers, “relaxing requirements” | Check workspace and spend first, then memory, GPU availability and parallelism. | [Scheduling](references/preemption.md) |
| Image build / imports | Build stalls or detached imports crash-loop | Inspect build logs, test shipped imports and invoke a canary. | [Probes](references/debugging.md) · [Images](references/images.md) |
| CLI / SDK split | Poller misses JSON fields | Match both versions to lockfile. Use repo normalizer. | [C4](references/gotchas.md) |
| GPU / CUDA | Job silently runs on CPU for hours, or lands on an unexpected GPU type | Two-layer device check (nvidia-smi + framework device count) at function start. Record the device name per run. | [GPU](references/gpu.md) |
| Serving / vLLM | Readiness window blown by JIT, 500 `EngineCore` then empty 204s, redeploy still serves old code | Bake serve flags and env into the image, keep compile-cache config stable, stop warm containers before redeploy. | [Serving gotchas](references/gotchas.md) |
| Observability | App “running” for hours, receipt stale | Join child calls, fresh worker progress and terminal receipt by attempt. | [Status](references/status-reconciliation.md) |
| Repeated work | Retry pays for unchanged prep again | Reuse only verified, content-keyed results. | [Checkpoint reuse](references/checkpointing.md#restartable-publishes-and-content-keyed-checkpoints) |

## Status and further references

Start with the question. Use live app and task state for execution, the local process for a local driver's liveness, worker logs for progress, and a validated terminal artifact for completion. Join on `stage`, `run_id`, `attempt_id` and `sample_id`. Report the primary source, supporting evidence, mismatch class and next action. Use billing rows joined by tags for actual spend. [Status contract](references/status-reconciliation.md) · [Attribution](references/attribution.md)

[GPU sizing and CUDA checks](references/gpu.md) · [API migration](references/migration.md) · [Fan-out and scaling](references/scaling.md) · [Field-tested gotchas](references/gotchas.md) · [Marker PDF extraction](references/marker-pdf-extraction.md) · [Full API and operations index](references/index.md)

Record a new incident in [known issues](references/known-issues.md) with `~/Projects/skills/hooks/append-skill-memento.sh modal '<one-line issue>'`.
