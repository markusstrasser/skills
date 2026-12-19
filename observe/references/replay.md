# Replay a proposed harness change

Use this in `/observe health` for a recurring, verifiable agent failure or a measurable cost imposed by an instruction. Keep ordinary code fixes in the owning test suite. Do not replay on session close.

## Before editing

Read the raw turns. Identify the first bad decision, the evidence available **before** it and an observable outcome that would have prevented the miss. Inspect prior `promotion-verdicts.jsonl` files for this problem, including failed changes. Reopen a failed approach only with different evidence, mechanism or execution conditions.

Use a fresh directory per proposal under `~/.local/state/observe/artifacts/observe/<run-id>/`. Set `run` to its path. Save the [extractor tables](health.md) there. Freeze `cases.jsonl` before testing, one JSON object per case.

| Field | Content |
|---|---|
| `item_id` | Unique case name |
| `stratum` | `incident` for the original miss, `heldout` for an independent recurrence, `clean` for previously successful work at risk |
| `dependency_group` | Full source session UUID, optionally vendor-prefixed. A clean fixture can use its fixture ID. Keep related cases together. |
| `input` | Frozen task or event as a string, with no subsequent correction or outcome |
| `gold`, `provenance` | Private grader facts and their source, including turn or test references |

Reserve the second session before drafting edits. Use the same model, effort, budget, initial files and grader for every alternative. Define a boolean `passed` against the task goal. A cost claim needs a measured cost in the predicate along with correctness. Record input, reasoning and output tokens and elapsed time for model runs. An unchanged filesystem after deleting a hook cannot establish how an agent would behave without it.

## Run the comparison

From the incident alone, draft a general correction and a separate task-specific correction. Test removal when excess structure may cause the miss. Test a combination only if the individual traces show complementary fixes. Freeze all arms before opening the holdout. Never disable a live guard, run a command copied from a transcript or replay an external side effect.

Use the owning task's trusted adapter. It receives an arm configuration and the frozen input, returns a nonempty response string, and resets state for each case. The scorer receives the whole case and the response. Report execution errors as `evalcore.run.CandidateError`. The [executable example](../tests/test_observe_replay.py) uses local functions and a deterministic grader.

```python
from observe_replay import run_replay

# finding holds project, candidate_id, summary, sessions (full IDs) and checkable=True.
# Each value identifies the actual tested revision or exact edit.
changes = {"current": baseline, "general": general_edit, "scoped": local_edit}
trials = run_replay(root, finding, changes, call_candidate=execute, score=grade,
                    model="local-python", effort="deterministic")
```

Add optional `remove` or `composed` entries to the same mapping. Supply the actual pinned model and effort for a model adapter. Use `/eval` for stochastic or judged comparisons before changing a default. A single replay only screens the proposal. If a faithful replay is unavailable, keep the observation and name the missing evidence.

```bash
scripts="$HOME/Projects/skills/observe/scripts"
PYTHONPATH="$scripts:$HOME/Projects/evals" uv run --no-project python3 "$run/replay.py"
uv run --no-project python3 "$scripts/observe_gates.py" --artifact-root "$run" preflight
```

Keep the trusted adapter as `$run/replay.py` with `root = Path(__file__).resolve().parent`. The runner appends the finding to `candidates.jsonl` with its trial path. Preflight rereads that run without invoking the adapter. To exercise the installed workflow without any model calls, run `uv run --locked python3 -m pytest -n 0 observe/tests/test_observe_replay.py` in `~/Projects/skills`.

## Read the result

The current harness must miss on both failure sets and pass every clean case. Among edits that fix the incident and preserve clean work, prefer removal, then the scoped change, the general change and finally a tested combination. The selected edit must pass every held-out case. If it fails, keep the current harness. Switching to a runner-up would use the holdout for selection.

Inspect the changed traces in the referenced trials. Preserve the run directory. Its `promotion-verdicts.jsonl` records the revisions, per-case fixes, regressions and decision. In the [health report](health.md), explain what behavior changed, when the edit applies and why alternatives failed. A proposal still needs the ordinary authority to change shared behavior.

Method adapted from [Harness², sections 2 and 4](https://arxiv.org/pdf/2610.14224). The independent holdout and clean controls are local checks.
