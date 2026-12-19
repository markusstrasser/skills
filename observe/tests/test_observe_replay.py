"""Exercise frozen inputs through evalcore and the actual observe promotion path."""

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import observe_gates_lib as gates  # noqa: E402
from observe_artifacts import append_jsonl, write_jsonl  # noqa: E402
from observe_replay import run_replay  # noqa: E402

FIRST = "01a28202-1111-2222-3333-111111111111"
SECOND = "01a28202-4444-5555-6666-222222222222"
FINDING = {
    "candidate_id": "uuid-count",
    "project": "skills",
    "kind": "harness",
    "checkable": True,
    "summary": "session identity undercount",
    "sessions": ["codex:" + FIRST, "codex:" + SECOND],
}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("OBSERVE_PROJECT_ROOT", str(tmp_path))
    monkeypatch.syspath_prepend(str(Path.home() / "Projects" / "evals"))
    monkeypatch.setattr(gates, "check_health", lambda: gates.HealthReport(
        True, True, "success", None, None, None))
    root = tmp_path / "artifacts" / "observe" / "run"
    root.mkdir(parents=True)
    (root / "codex.md").write_text(
        f"## VALID SESSION IDS (Codex)\n| {FIRST[:8]} | {FIRST} | codex |\n"
        f"| {SECOND[:8]} | {SECOND} | codex |\n"
    )
    return root


def play(root, **overrides):
    # Old session slicing, a generic prefix fix, a narrower full-ID fix and no dedup.
    rows = [
        ("vendor", "incident", FIRST, ["codex:01a215be", "codex:01b99999"], 2),
        ("collision", "heldout", SECOND, [FIRST, SECOND], 2),
        ("repeat", "clean", "fixture", [FIRST, FIRST], 1),
    ]
    write_jsonl(root / "cases.jsonl", [
        {"item_id": item, "stratum": split, "dependency_group": source,
         "input": json.dumps(ids), "provenance": "authored-fresh", "gold": {"count": n}}
        for item, split, source, ids, n in rows
    ])
    arms = {
        "current": lambda ids: len({s[:8] for s in ids}),
        "general": lambda ids: len({s.split(":")[-1][:8] for s in ids}),
        "scoped": lambda ids: len(set(ids)),
        "remove": len,
        **overrides,
    }
    return run_replay(
        root, FINDING, {arm: fn.__name__ + "/" + arm for arm, fn in arms.items()},
        call_candidate=lambda arm, prompt: str(arms[arm["name"]](json.loads(prompt))),
        score=lambda case, answer: {"passed": int(answer) == case["gold"]["count"]},
        model="local-python", effort="deterministic",
    )


def verdict(root):
    report = gates.run_preflight(root)
    row = json.loads((root / "promotion-verdicts.jsonl").read_text())
    assert report["promotions_allowed"] == (row["verdict"] == "promote")
    return row


def test_replay_preserves_clean_work_and_records_losers(root):
    trials = play(root)
    candidate, = gates.load_jsonl(root / "candidates.jsonl")
    assert candidate["schema"] == "observe.candidate.v1"
    assert candidate["state"] == "candidate" and candidate["promoted"] is False
    assert candidate["source_signal_ids"] == []
    v = verdict(root)
    assert v["verdict"] == "promote"
    r = v["replay"]
    assert root / r["trials"] == trials
    assert r["retained"] == "scoped"
    assert r["arms"]["general"]["fixed"] == ["vendor"]
    assert r["arms"]["remove"]["regressed"] == ["repeat"]
    assert r["arms"]["scoped"]["fixed"] == ["vendor", "collision"]
    assert r["arms"]["current"]["passed"] == 1
    assert len(trials.read_text().splitlines()) == 12


def test_do_not_select_on_holdout(root):
    play(root, scoped=lambda ids: len({s.split(":")[-1][:8] for s in ids}),
         general=lambda ids: len(set(ids)))
    v = verdict(root)
    assert v["replay"]["selected"] == "scoped"
    assert v["replay"]["retained"] is None
    assert v["replay"]["arms"]["general"]["passed"] == 3
    assert v["verdict"] == "suppress"


def test_prefer_effective_removal_and_require_tested_composition(root):
    play(root, remove=lambda ids: len(set(ids)))
    assert verdict(root)["replay"]["retained"] == "remove"
    play(root, scoped=len, general=lambda ids: 1, composed=lambda ids: len(set(ids)))
    assert verdict(root)["replay"]["retained"] == "composed"


def test_missing_evidence_and_non_discriminating_cases_do_not_promote(root):
    assert not gates.run_preflight(root)["promotions_allowed"]
    append_jsonl(root / "candidates.jsonl", FINDING)
    assert verdict(root)["verdict"] == "needs_evidence"
    append_jsonl(root / "candidates.jsonl", {**FINDING, "replay": {"retained": "scoped"}})
    assert verdict(root)["verdict"] == "needs_evidence"
    play(root, current=lambda ids: len(set(ids)))
    assert verdict(root)["verdict"] == "needs_evidence"


def test_partial_candidate_write_cannot_resurrect_old_evidence(root):
    play(root)
    with (root / "candidates.jsonl").open("a") as stream:
        stream.write("{")
    with pytest.raises(ValueError, match="invalid candidate JSON"):
        gates.run_preflight(root)


def test_other_gates_still_apply_and_preflight_names_eligible_candidates(root):
    play(root)
    append_jsonl(root / "candidates.jsonl", {**FINDING, "candidate_id": "no-trials"})
    report = gates.run_preflight(root)
    assert report["promotable_ids"] == ["uuid-count"]
    assert report["promotion_counts"] == {"promote": 1, "needs_evidence": 1}
    assert gates.promote_check(root, promotions_allowed=False)[0].verdict == "suppress"
    append_jsonl(root.parent / "prior" / "candidates.jsonl", FINDING)
    assert not gates.run_preflight(root)["promotions_allowed"]


@pytest.mark.parametrize("defect", [
    "duplicate", "missing", "dropped_case", "errored", "non_bool", "prompt", "foreign",
    "gold", "mixed_effort", "mixed_model", "source", "empty", "malformed", "candidate",
])
def test_reject_bad_evidence(root, defect):
    path = play(root)
    rows = gates.load_jsonl(path)
    row = rows[0]
    if defect == "duplicate":
        rows.append(row)
    elif defect == "missing":
        rows.pop()
    elif defect == "dropped_case":
        rows = [r for r in rows if r["item_id"] != row["item_id"]]
    elif defect == "errored":
        row["errored"] = True
    elif defect == "non_bool":
        row["scores"]["passed"] = "false"
    elif defect == "prompt":
        row["prompt"] += " hint"
    elif defect == "foreign":
        row["run_id"] = "different"
    elif defect == "gold":
        row["gold"]["gold"]["count"] = 99
    elif defect in ("mixed_effort", "mixed_model"):
        prov = path.with_name(path.name.replace(".trials.jsonl", ".provenance.json"))
        data = json.loads(prov.read_text())
        if defect == "mixed_effort":
            data["generation"]["general"]["effort"] = "high"
        else:
            data["models"]["general"] = "something-else"
        prov.write_text(json.dumps(data))
    elif defect == "source":
        cases = gates.load_jsonl(root / "cases.jsonl")
        cases[1]["dependency_group"] = "codex:" + FIRST
        write_jsonl(root / "cases.jsonl", cases)
    elif defect == "empty":
        rows = []
    elif defect == "candidate":
        old = gates.load_jsonl(root / "candidates.jsonl")[0]
        append_jsonl(root / "candidates.jsonl", {**old, "summary": "different problem"})
    write_jsonl(path, rows)
    if defect == "malformed":
        path.write_text(path.read_text() + "{")
    v = verdict(root)
    assert v["verdict"] == "needs_evidence"
    assert v["lifecycle"] == "suppress"
    assert v["gates"]["replay"] == "missing"
