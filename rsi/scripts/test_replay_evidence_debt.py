#!/usr/bin/env python3
"""Unit tests for ~/Projects/skills/rsi/scripts/replay_evidence_debt.py."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

import replay_evidence_debt as red


def _git_commit(repo: Path, msg: str, ts_iso: str) -> str:
    env = dict(os.environ)
    env["GIT_AUTHOR_DATE"] = ts_iso
    env["GIT_COMMITTER_DATE"] = ts_iso
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", msg], check=True, env=env)
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "simrepo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    return repo


def test_family_extraction_separates_same_vs_distinct_families() -> None:
    r_wc1 = {"id": "arena-20261222-wave-c-stage1", "name": "Wave C Stage 1", "status": "shelved"}
    r_wc2 = {"id": "arena-20261222-wave-c-s1-c3delay-kill", "name": "Wave C Stage 1 C3_DELAY", "status": "killed"}
    assert red.extract_family(r_wc1) == red.extract_family(r_wc2) == "wave-c"

    r_b1a = {"id": "arena-20261221-b1v2-counterfactual-loc", "name": "B1 v2 counterfactual", "status": "shelved"}
    r_b1b = {"id": "arena-20261221-reach-gap-v1-wins", "name": "Pedagogical RL reachability on B1 v1 wins", "status": "killed"}
    assert red.extract_family(r_b1a) == red.extract_family(r_b1b) == "b1-counterfactual"

    r_s3 = {"id": "arena-20261215-s3-generalist-prototype", "name": "Step 3 generalist", "status": "shelved"}
    assert red.extract_family(r_s3) != red.extract_family(r_b1a)


def test_e1_vs_e2_distinguishes_same_family_and_ignores_admin_ledger_edits(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "bots").mkdir()
    ledger = repo / "bots" / "EXPERIMENTS.jsonl"

    # 1. Two consecutive kills in DIFFERENT families -> E2 fires after 3 prod commits, E1 stays silent
    rows = [
        {"id": "exp-20261220-alpha-one", "status": "killed", "name": "Alpha trial"},
        {"id": "exp-20261220-beta-two", "status": "shelved", "name": "Beta trial"},
    ]
    ledger.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    _git_commit(repo, "[bots] Log alpha kill and beta shelve", "2026-12-20T10:00:00Z")

    for i in range(3):
        (repo / "bots" / f"mod_{i}.py").write_text("\n".join(f"x{j} = {j}" for j in range(100)) + "\n", encoding="utf-8")
        _git_commit(repo, f"[bots] Add mod {i}", f"2026-12-20T10:{10 + i * 5:02d}:00Z")

    # 2. Same-family consecutive kills (wave-c) + admin 0-row edit (must NOT reset!) + 3 prod commits -> E1 fires!
    rows.extend([
        {"id": "arena-20261221-wave-c-stage1", "status": "shelved", "name": "Wave C S1"},
        {"id": "arena-20261221-wave-c-s1-c3delay-kill", "status": "killed", "name": "Wave C C3 delay"},
    ])
    ledger.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    _git_commit(repo, "[bots] Log wave-c stage 1 kills", "2026-12-21T10:00:00Z")

    # Two prod commits, then an administrative 0-row edit to ledger, then 1 more prod commit (total 3 since kill!)
    for i in range(2):
        (repo / "bots" / f"wc_{i}.py").write_text("\n".join(f"y{j} = {j}" for j in range(200)) + "\n", encoding="utf-8")
        _git_commit(repo, f"[bots] Speculative build {i}", f"2026-12-21T10:{10 + i * 5:02d}:00Z")

    # Admin edit: same row count (4 rows), just re-formatting one key
    rows[-1]["note"] = "tag backfill"
    ledger.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    _git_commit(repo, "[bots] Backfill tags in ledger (admin)", "2026-12-21T10:25:00Z")

    (repo / "bots" / "wc_2.py").write_text("\n".join(f"z{j} = {j}" for j in range(200)) + "\n", encoding="utf-8")
    _git_commit(repo, "[bots] Speculative build 2", "2026-12-21T10:30:00Z")

    res = red.replay_repo(repo, since="2026-12-19", ledger_rel="bots/EXPERIMENTS.jsonl", cooldown_hours=4.0)

    assert res["ledger_commits_qualifying"] == 2
    assert res["ledger_commits_admin_noop"] == 1
    # E1 fires ONLY on the wave-c same-family streak (Dec 21), NOT on alpha/beta (Dec 20)
    assert res["triggers"]["E1_same_family_and"]["episodes"] == 1
    assert res["triggers"]["E1_same_family_and"]["episode_list"][0]["first_iso"].startswith("2026-12-21")
    # E2 fires on BOTH Dec 20 (alpha+beta) and Dec 21 (wave-c)
    assert res["triggers"]["E2_any_kill_or"]["episodes"] == 2


def test_zero_lookahead_and_diag_receipt_sensitivity_and_e3_thresholds(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "bots").mkdir()
    (repo / "tests").mkdir()
    ledger = repo / "bots" / "EXPERIMENTS.jsonl"
    ledger.write_text(json.dumps({"id": "init", "status": "active", "metrics": {"nine": {"greedy": 50.0}}}) + "\n", encoding="utf-8")
    _git_commit(repo, "[bots] Init ledger", "2026-12-20T08:00:00Z")

    # Add a huge test commit — must NOT count toward prod LOC or prod commits!
    (repo / "tests" / "test_big.py").write_text("\n".join(f"assert {i} == {i}" for i in range(4000)) + "\n", encoding="utf-8")
    _git_commit(repo, "[tests] Big test fixture", "2026-12-20T08:10:00Z")

    # Add 8 prod commits totaling 3,200 LOC
    for i in range(8):
        (repo / "bots" / f"p_{i}.py").write_text("\n".join(f"v{j} = {j}" for j in range(400)) + "\n", encoding="utf-8")
        _git_commit(repo, f"[bots] Prod commit {i}", f"2026-12-20T09:{i * 5:02d}:00Z")

    # Place a diag-receipt in the MIDDLE (at 09:20Z) and another in the FUTURE (2026-12-22)
    rcpt_dir = tmp_path / "receipts"
    rcpt_dir.mkdir()
    (rcpt_dir / "diag-receipt-mid.json").write_text(
        json.dumps({"created_utc": "2026-12-20T09:22:00Z", "git_sha": "abc", "config_hash": "mid"}),
        encoding="utf-8",
    )
    (rcpt_dir / "diag-receipt-future.json").write_text(
        json.dumps({"created_utc": "2026-12-22T00:00:00Z", "git_sha": "def", "config_hash": "future"}),
        encoding="utf-8",
    )

    res = red.replay_repo(repo, since="2026-12-19", ledger_rel="bots/EXPERIMENTS.jsonl", receipt_dir=rcpt_dir)

    # Without receipt reset: 8 prod commits + 3200 LOC -> E3a fires, E3b (10/5000) does NOT fire!
    assert res["triggers"]["E3a_8c_3000loc"]["episodes"] == 1
    assert res["triggers"]["E3b_10c_5000loc"]["episodes"] == 0
    # With receipt reset: receipt at 09:22Z cleared counter mid-burst -> E3a_rcpt_reset stays silent!
    assert res["triggers"]["E3a_8c_3000loc_rcpt_reset"]["episodes"] == 0


def test_steer_overlap_enforces_pre_steer_lead_only() -> None:
    episodes = [
        {"first_ts": red.parse_iso_ts("2026-12-22T14:00:00Z"), "last_ts": red.parse_iso_ts("2026-12-22T14:30:00Z"), "first_iso": "2026-12-22T14:00:00Z", "detail": "pre-steer"},
        {"first_ts": red.parse_iso_ts("2026-12-22T17:00:00Z"), "last_ts": red.parse_iso_ts("2026-12-22T17:10:00Z"), "first_iso": "2026-12-22T17:00:00Z", "detail": "post-steer"},
    ]
    steers = [{"id": "s1", "ts_utc": "2026-12-22T16:00:00Z"}]
    ov = red.evaluate_steer_overlap(episodes, steers, lead_window_hours=12.0)
    assert ov["steers_caught"] == 1
    assert ov["matched"][0]["lead_min"] == 120.0
    assert ov["episodes_outside_known_steers"] == 1

    # Alert ONLY after steer must NOT count as caught
    ov_after = red.evaluate_steer_overlap([episodes[1]], steers, lead_window_hours=12.0)
    assert ov_after["steers_caught"] == 0
    assert ov_after["missed"] == ["s1"]


def test_no_ledger_repo_stays_silent_under_opt_in_contract(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "src").mkdir()
    for i in range(10):
        (repo / "src" / f"f_{i}.py").write_text("\n".join(f"a{j} = {j}" for j in range(400)) + "\n", encoding="utf-8")
        _git_commit(repo, f"[core] Refactor {i}", f"2026-12-20T10:{i * 3:02d}:00Z")

    res_optin = red.replay_repo(repo, since="2026-12-19", ledger_rel=None, allow_no_ledger_e3=False)
    assert res_optin["triggers"]["E1_same_family_or"]["episodes"] == 0
    assert res_optin["triggers"]["E3a_8c_3000loc"]["episodes"] == 0

    res_cf = red.replay_repo(repo, since="2026-12-19", ledger_rel=None, allow_no_ledger_e3=True)
    assert res_cf["triggers"]["E3a_8c_3000loc"]["episodes"] == 1
    assert res_cf["triggers"]["E3a_8c_3000loc"]["infra_majority_episodes"] == 1


def test_fixed_window_cooldown_splits_continuous_burst_after_4h() -> None:
    t0 = red.parse_iso_ts("2026-12-20T10:00:00Z")
    fires = [
        {"trigger": "E3a", "ts": t0, "iso": "2026-12-20T10:00:00Z", "sha": "a1", "subject": "[core] a", "prod_commits": 8, "prod_loc": 3100, "detail": "d"},
        {"trigger": "E3a", "ts": t0 + 3 * 3600, "iso": "2026-12-20T13:00:00Z", "sha": "a2", "subject": "[core] b", "prod_commits": 12, "prod_loc": 4000, "detail": "d"},
        # 5h after t0 (>4h fixed cooldown from episode start), even though only 2h after a2!
        {"trigger": "E3a", "ts": t0 + 5 * 3600, "iso": "2026-12-20T15:00:00Z", "sha": "a3", "subject": "[core] c", "prod_commits": 16, "prod_loc": 5000, "detail": "d"},
    ]
    eps = red.collapse_episodes(fires, cooldown_hours=4.0)
    assert len(eps) == 2
    assert eps[0].fire_count == 2
    assert eps[1].fire_count == 1

