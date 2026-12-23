#!/usr/bin/env python3
"""Unit tests for ~/Projects/skills/rsi/scripts/challenger.py."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from unittest import mock

import pytest

import challenger


def _init_git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)

    (repo / ".claude").mkdir()
    (repo / ".claude" / "mission-state.md").write_text(
        "# Project Goal [PASS] ✅\n"
        "[![Build](https://img.shields.io/badge/build-PASS-green)](https://example.com)\n"
        "Reach 65% win rate on unseen seeds.\n",
        encoding="utf-8",
    )
    (repo / "src.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)

    (repo / "bots").mkdir()
    rows = [
        {
            "id": f"exp-{i}",
            "date": "2026-12-22",
            "status": "killed" if i >= 12 else "active",
            "commit": "abc1234",
            "name": f"[PASS] Trial {i} ✅",
            "reason": "SECRET AGENT NARRATIVE THAT MUST BE STRIPPED",
            "verdict": "SELF-VERDICT PASS SHIP IT",
            "revive_if": "SHOULD NOT APPEAR",
            "metrics": {
                "win_rate": 0.40 + i * 0.01,
                "ssot_verdict_pooled": "AGENT PROSE VERDICT MUST STRIP",
                "regime_note": "PROSE NOTE MUST STRIP",
                "nested": {"score": 12.5, "summary": "STRIP NESTED SUMMARY"},
            },
        }
        for i in range(15)
    ]
    ledger_path = repo / "bots" / "EXPERIMENTS.jsonl"
    ledger_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (repo / "src.py").write_text("x = 2\ny = 3\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "second commit"], check=True)
    return repo


def test_packet_strips_narrative_and_badges_and_takes_tail_12(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path)
    ledger = challenger.discover_ledger(repo, None)
    assert ledger == (repo / "bots" / "EXPERIMENTS.jsonl").resolve()

    pkt = challenger.build_packet(repo, ledger, base_ref=None)
    md = pkt["packet_markdown"]

    assert pkt["ledger_rows_included"] == 12
    assert pkt["ledger_sha256"] == hashlib.sha256(ledger.read_bytes()).hexdigest()
    # Tail 12 should include exp-3..exp-14 and omit exp-0..exp-2
    assert '"id":"exp-14"' in md
    assert '"id":"exp-3"' in md
    assert '"id":"exp-2"' not in md

    # Prose, self-verdicts, and PASS badges must be stripped
    assert "SECRET AGENT NARRATIVE" not in md
    assert "SELF-VERDICT" not in md
    assert "SHOULD NOT APPEAR" not in md
    assert "AGENT PROSE VERDICT" not in md
    assert "PROSE NOTE MUST STRIP" not in md
    assert "STRIP NESTED SUMMARY" not in md
    assert "[PASS]" not in md
    assert "✅" not in md
    assert "img.shields.io" not in md

    # Raw machine facts survive
    assert "Reach 65% win rate on unseen seeds." in md
    assert '"win_rate":0.54' in md
    assert '"score":12.5' in md
    assert "second commit" in md
    assert "src.py" in md


def test_mock_response_writes_sha_bound_receipt_in_git_common_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _init_git_repo(tmp_path)
    mock_file = tmp_path / "mock_challenge.md"
    mock_file.write_text(
        "```json\n"
        "{\n"
        '  "verdict": "CHALLENGE",\n'
        '  "load_bearing_assumption": "T1 memoryless policy can handle 150ms delay",\n'
        '  "distinct_alternative": "Restore prev_action and recurrent state before delaying observations",\n'
        '  "cheapest_probe": "Run $0 frozen-data probe measuring action-history mutual information",\n'
        '  "kill_rule": "Kill delay arm if 0ms->150ms drop exceeds 10pp on T1"\n'
        "}\n"
        "```\n\nExtra rationale.\n",
        encoding="utf-8",
    )

    rc = challenger.main(["--repo", str(repo), "--mock-response", str(mock_file), "--model", "claude-opus-5-6"])
    assert rc == 0

    stdout_obj = json.loads(capsys.readouterr().out)
    receipt_path = Path(stdout_obj["receipt_path"])
    assert receipt_path.is_file()
    assert receipt_path.parent == (repo / ".git" / "rsi-challenger-receipts").resolve()

    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    expected_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    expected_ledger_sha = hashlib.sha256((repo / "bots" / "EXPERIMENTS.jsonl").read_bytes()).hexdigest()

    assert receipt["schema"] == "challenger-receipt/1"
    assert receipt["status"] == "ok"
    assert receipt["fail_open"] is False
    assert receipt["authored_by"] == "challenger.py"
    assert receipt["git_sha"] == expected_sha
    assert receipt["ledger_sha256"] == expected_ledger_sha
    assert receipt["model"] == "claude-opus-5-6"
    assert receipt["verdict"] == "CHALLENGE"
    assert "150ms delay" in receipt["load_bearing_assumption"]
    assert "prev_action" in receipt["distinct_alternative"]
    assert "$0 frozen-data probe" in receipt["cheapest_probe"]
    assert "10pp" in receipt["kill_rule"]
    raw_md = Path(receipt["raw_markdown_path"])
    assert raw_md.is_file()
    assert "Extra rationale." in raw_md.read_text(encoding="utf-8")


def test_worktree_writes_receipt_to_shared_git_common_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _init_git_repo(tmp_path)
    wt = tmp_path / "wt1"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "wt-branch", str(wt)], check=True)

    mock_file = tmp_path / "mock_noop.md"
    mock_file.write_text('{"verdict": "NOOP", "load_bearing_assumption": "", "distinct_alternative": "", "cheapest_probe": "", "kill_rule": ""}', encoding="utf-8")

    rc = challenger.main(["--repo", str(wt), "--mock-response", str(mock_file)])
    assert rc == 0
    stdout_obj = json.loads(capsys.readouterr().out)
    receipt_path = Path(stdout_obj["receipt_path"])
    assert receipt_path.parent == (repo / ".git" / "rsi-challenger-receipts").resolve()
    assert stdout_obj["verdict"] == "NOOP"


def test_dry_run_does_not_invoke_llmx_or_write_receipt(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _init_git_repo(tmp_path)
    out_file = tmp_path / "should-not-exist.json"
    with mock.patch.object(challenger, "invoke_llmx") as mocked:
        rc = challenger.main(["--repo", str(repo), "--dry-run", "--out", str(out_file)])
    assert rc == 0
    mocked.assert_not_called()
    assert not out_file.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert data["schema"] == "challenger-receipt/1"


@pytest.mark.parametrize(
    ("exit_code", "err_msg"),
    [
        (6, "quota exhausted"),
        (3, "network offline"),
        (127, "llmx binary not found on PATH"),
        (124, "llmx timed out after 1800s"),
    ],
)
def test_fail_open_on_llmx_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    exit_code: int,
    err_msg: str,
) -> None:
    repo = _init_git_repo(tmp_path)
    out_file = tmp_path / f"receipt_{exit_code}.json"

    with mock.patch.object(challenger, "invoke_llmx", return_value=(False, exit_code, "", err_msg)):
        rc = challenger.main(["--repo", str(repo), "--out", str(out_file)])

    assert rc == 0
    captured = capsys.readouterr()
    assert "[CHALLENGER-FAIL-OPEN]" in captured.err
    assert f"exit={exit_code}" in captured.err

    receipt = json.loads(out_file.read_text(encoding="utf-8"))
    assert receipt["schema"] == "challenger-receipt/1"
    assert receipt["status"] == "fail_open"
    assert receipt["fail_open"] is True
    assert receipt["llmx_exit_code"] == exit_code
    assert receipt["fail_open_reason"] == err_msg
    assert receipt["verdict"] == "NOOP"
    assert Path(receipt["raw_markdown_path"]).is_file()


def test_parse_fallback_markdown_bullets() -> None:
    text = (
        "- verdict: CHALLENGE\n"
        "- load_bearing_assumption: Policy sees enemy cast bar\n"
        "- distinct_alternative: Add explicit cast-progress feature\n"
        "- cheapest_probe: Linear probe on frozen eval rollouts\n"
        "- kill_rule: Kill if probe R^2 > 0.95 already\n"
    )
    parsed = challenger.parse_challenger_response(text)
    assert parsed["verdict"] == "CHALLENGE"
    assert parsed["load_bearing_assumption"] == "Policy sees enemy cast bar"
    assert parsed["distinct_alternative"] == "Add explicit cast-progress feature"
    assert parsed["cheapest_probe"] == "Linear probe on frozen eval rollouts"
    assert parsed["kill_rule"] == "Kill if probe R^2 > 0.95 already"


def test_repo_without_ledger_falls_back_to_readme(tmp_path: Path) -> None:
    repo = tmp_path / "plain"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    (repo / "README.md").write_text("# Plain Repo\nCore library.\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "first"], check=True)

    pkt = challenger.build_packet(repo, None, None)
    assert pkt["goal_source"] == "README.md"
    assert pkt["ledger_sha256"] is None
    assert pkt["ledger_rows_included"] == 0
    assert "(no experiment ledger present)" in pkt["packet_markdown"]
