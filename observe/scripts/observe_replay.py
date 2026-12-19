"""Pair offline harness trials. Only the explicit runner calls code, never preflight."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from observe_artifacts import CANDIDATES_JSONL, append_jsonl, stable_id

# Prefer the narrowest effective change. A combination must have its own trials.
PREFERENCE = ("remove", "scoped", "general", "composed")
SPLITS = {"incident", "heldout", "clean"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _check_arms(changes):
    names = set(changes)
    _require({"current", "general", "scoped"} <= names <= {"current", *PREFERENCE},
             "need current, general and scoped edits; optional remove and composed")
    _require(all(isinstance(x, str) and x.strip() for x in changes.values())
             and len(set(changes.values())) == len(names), "give each arm a distinct revision or edit")


def _evidence_key(candidate):
    return stable_id("replay", candidate["project"], candidate["candidate_id"], candidate["summary"],
                     *sorted(candidate["sessions"]))


def _cases(root, candidate):
    """Cross-check the original roster so losing an entire item cannot improve a run."""
    cases = {}
    groups = {}
    prompts = set()
    sessions = {str(UUID(s.rpartition(":")[2])) for s in candidate["sessions"]}
    for line in (root / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        item, split, source = case["item_id"], case["stratum"], case["dependency_group"]
        prompt = case["input"]
        _require(all(isinstance(x, str) and x.strip() for x in (item, source, prompt))
                 and case["gold"] and case["provenance"], f"missing case data: {item}")
        _require(item not in cases and prompt.strip() not in prompts, f"duplicate item or input: {item}")
        source = source.rpartition(":")[2].lower()
        if split != "clean":
            _require(source in sessions, f"cite the incident's full UUID: {source}")
        _require(groups.setdefault(source, split) == split, f"source reused across splits: {source}")
        cases[item] = case
        prompts.add(prompt.strip())
    _require(set(groups.values()) == SPLITS, "need independent incident, heldout and clean cases")
    return cases


def run_replay(root: Path, candidate: dict, changes: dict, *, call_candidate, score,
               model: str, effort: str) -> Path:
    """Run a trusted local adapter using evalcore. Store inputs and outputs in the run directory."""
    from evalcore.run import run_eval

    _check_arms(changes)
    _cases(root, candidate)
    _require(model and effort, "pin the executor and effort")
    config = {
        "eval": {"name": "observe", "harness": _evidence_key(candidate)},
        "paths": {"cases": "cases.jsonl"},
        "candidates": [{"name": name, "model": model, "effort": effort, "change": change}
                       for name, change in changes.items()],
    }
    run = run_eval(config, root, repo_root=root, preflight=False, build_prompt=lambda c: c["input"],
                   call_candidate=call_candidate, score=score)
    record = {
        "source_signal_ids": [], **candidate, "schema": "observe.candidate.v1", "kind": "harness",
        "state": "candidate", "promoted": False, "checkable": candidate.get("checkable") is True,
        "replay": str(run.trials_path.relative_to(root)),
    }
    append_jsonl(root / CANDIDATES_JSONL, record)
    return run.trials_path


def review_replay(root: Path, candidate: dict) -> dict:
    """Recompute from canonical trials. No saved verdict, model, or transcript is executable."""
    ref = candidate.get("replay")
    _require(isinstance(ref, str) and ref.endswith(".trials.jsonl"), "missing replay trials")
    path = (root / ref).resolve()
    _require(path.is_relative_to(root.resolve()), "replay must be local to this observe run")
    run_id = path.name.removesuffix(".trials.jsonl")
    prov = json.loads(path.with_name(run_id + ".provenance.json").read_text(encoding="utf-8"))
    _require(prov["harness"] == _evidence_key(candidate), "replay belongs to another candidate")
    settings = prov["generation"]
    changes = {name: cfg["change"] for name, cfg in settings.items()}
    _check_arms(changes)
    _require(set(prov["models"]) == set(changes), "model roster differs from edits")
    executors = {(prov["models"][arm], cfg["effort"]) for arm, cfg in settings.items()}
    _require(len(executors) == 1, "model or effort mismatch")
    model, effort = executors.pop()
    _require(model and effort, "missing model or effort")
    cases = _cases(root, candidate)
    passed = {arm: {} for arm in changes}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        arm, item = row["variant"], row["item_id"]
        case = cases[item]
        _require(row["run_id"] == run_id and row["eval"] == "observe" and row["gold"] == case
                 and row["stratum"] == case["stratum"] and row["prompt"] == case["input"],
                 f"mismatched run or case: {arm}/{item}")
        _require(item not in passed[arm], f"duplicate trial: {arm}/{item}")
        _require(row["errored"] is False and row["response"].strip()
                 and isinstance(row["scores"]["passed"], bool), f"invalid trial: {arm}/{item}")
        passed[arm][item] = row["scores"]["passed"]
    _require(all(scores.keys() == cases.keys() for scores in passed.values()), "unpaired trials")

    baseline = passed["current"]
    misses = {item for item in cases if not baseline[item]}
    failed_splits = {cases[item]["stratum"] for item in misses}
    _require(failed_splits == {"incident", "heldout"},
             "current must reproduce an incident and a held-out miss and pass all clean cases")

    # Choose on development cases only. Never switch to a runner-up after opening the holdout.
    dev = [item for item in cases if cases[item]["stratum"] != "heldout"]
    selected = next((arm for arm in PREFERENCE if arm in passed
                     and all(passed[arm][i] for i in dev)), None)
    retained = selected if selected and all(passed[selected].values()) else None
    return {
        "model": model, "effort": effort, "candidate": candidate["summary"],
        "run_id": run_id, "trials": ref, "selected": selected, "retained": retained,
        "splits": {s: [i for i, c in cases.items() if c["stratum"] == s] for s in sorted(SPLITS)},
        "arms": {a: {"change": changes[a], "passed": sum(scores.values()),
                     "fixed": [i for i in cases if i in misses and scores[i]],
                     "regressed": [i for i in cases if baseline[i] and not scores[i]]}
                 for a, scores in passed.items()},
    }
