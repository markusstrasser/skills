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


def _init_git_repo(tmp_path: Path, *, with_readme: bool = False) -> Path:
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
    if with_readme:
        (repo / "README.md").write_text("# Operator Goal\nOptimize forward pass latency.\n", encoding="utf-8")
    (repo / "src.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)

    (repo / "bots").mkdir()
    rows = [
        {
            "id": f"exp-{i}",
            "date": "2026-12-22",
            "status": "killed" if i >= 12 else "active",
            "family": "delay_fix",
            "commit": "abc1234",
            "name": f"[PASS] Forward pass trial {i} ✅",
            "one_line": "ONE LINE PROSE SIGNAGE MUST BE STRIPPED",
            "reason": "SECRET AGENT NARRATIVE THAT MUST BE STRIPPED",
            "verdict": "SELF-VERDICT PASS SHIP IT",
            "revive_if": "Reopen if GRU decay >= 1.5s",
            "metrics": {
                "win_rate": 0.40 + i * 0.01,
                "signed_delta": "-0.37",
                "reasoning_tokens": 1200,
                "summary": {"wr": 0.48, "note": "STRIP NESTED STRING NOTE"},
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
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "AGENT COMMIT SUBJECT MUST BE STRIPPED"],
        check=True,
    )
    return repo


def test_packet_strips_narrative_commit_subjects_and_one_line_while_preserving_evidence(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path)
    ledger = challenger.discover_ledger(repo, None)
    assert ledger == (repo / "bots" / "EXPERIMENTS.jsonl").resolve()

    pkt = challenger.build_packet(repo, ledger, base_ref=None)
    md = pkt["packet_markdown"]

    assert pkt["ledger_rows_included"] == 12
    assert pkt["git_dirty"] is False
    assert pkt["ledger_sha256"] == hashlib.sha256(ledger.read_bytes()).hexdigest()
    assert '"id":"exp-14"' in md
    assert '"id":"exp-3"' in md
    assert '"id":"exp-2"' not in md

    # Prose, commit subjects, one_line, self-verdicts, and status badges must be stripped
    assert "SECRET AGENT NARRATIVE" not in md
    assert "ONE LINE PROSE SIGNAGE" not in md
    assert "AGENT COMMIT SUBJECT MUST BE STRIPPED" not in md
    assert "SELF-VERDICT" not in md
    assert "AGENT PROSE VERDICT" not in md
    assert "PROSE NOTE MUST STRIP" not in md
    assert "STRIP NESTED SUMMARY" not in md
    assert "STRIP NESTED STRING NOTE" not in md
    assert "[PASS]" not in md
    assert "✅" not in md
    assert "img.shields.io" not in md

    # Machine evidence, signed numbers, domain phrase "Forward pass", numeric summary dicts, and revive_if survive!
    assert "Reach 65% win rate on unseen seeds." in md
    assert '"win_rate":0.54' in md
    assert '"signed_delta":"-0.37"' in md
    assert '"reasoning_tokens":1200' in md
    assert '"summary":{"wr":0.48}' in md
    assert '"revive_if":"Reopen if GRU decay >= 1.5s"' in md
    assert "Forward pass trial 14" in md
    assert '"score":12.5' in md
    assert "src.py" in md


def test_scrub_text_preserves_signed_numbers_and_domain_phrases_symmetrically() -> None:
    assert challenger.scrub_text("-0.37") == "-0.37"
    assert challenger.scrub_text("forward pass latency") == "forward pass latency"
    assert challenger.scrub_text("[PASS] result") == "result"
    assert challenger.scrub_text("[FAIL] result") == "result"
    assert challenger.scrub_text("VERIFIED PASS ok") == "ok"
    assert challenger.scrub_text("VERIFIED FAIL ok") == "ok"


def test_readme_preferred_over_agent_mission_state_and_dirty_flag(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path, with_readme=True)
    (repo / "src.py").write_text("dirty = True\n", encoding="utf-8")

    pkt = challenger.build_packet(repo, None, None)
    assert pkt["goal_source"] == "README.md"
    assert pkt["goal_source_kind"] == "readme"
    assert pkt["git_dirty"] is True
    assert "Optimize forward pass latency." in pkt["packet_markdown"]


def test_cross_lab_auto_selection_for_codex_claude_and_agy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _init_git_repo(tmp_path)
    for k in ("CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX", "CODEX_CI", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "ANTIGRAVITY_CONVERSATION_ID", "AGY_SESSION_ID"):
        monkeypatch.delenv(k, raising=False)

    # Codex caller -> auto-selects Claude Opus 5.6 (cross_lab=True)
    monkeypatch.setenv("CODEX_THREAD_ID", "codex-123")
    assert challenger.main(["--repo", str(repo), "--dry-run"]) == 0
    d_codex = json.loads(capsys.readouterr().out)
    assert d_codex["caller_lab"] == "openai"
    assert d_codex["reviewer_lab"] == "anthropic"
    assert d_codex["model"] == "claude-opus-5-6"
    assert d_codex["cross_lab"] is True

    # Claude caller -> auto-selects GPT-6.3 Astra (cross_lab=True)
    monkeypatch.delenv("CODEX_THREAD_ID")
    monkeypatch.setenv("CLAUDE_SESSION_ID", "claude-123")
    assert challenger.main(["--repo", str(repo), "--dry-run"]) == 0
    d_claude = json.loads(capsys.readouterr().out)
    assert d_claude["caller_lab"] == "anthropic"
    assert d_claude["reviewer_lab"] == "openai"
    assert d_claude["model"] == "gpt-6.3-astra"
    assert d_claude["cross_lab"] is True

    # Same-lab explicit override -> cross_lab=False honestly flagged!
    assert challenger.main(["--repo", str(repo), "--dry-run", "--model", "claude-opus-5-6"]) == 0
    d_same = json.loads(capsys.readouterr().out)
    assert d_same["cross_lab"] is False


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
    assert receipt["git_dirty"] is False
    assert len(receipt["packet_sha256"]) == 64
    assert receipt["ledger_sha256"] == expected_ledger_sha
    assert receipt["model"] == "claude-opus-5-6"
    assert receipt["verdict"] == "CHALLENGE"
    assert "150ms delay" in receipt["load_bearing_assumption"]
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


@pytest.mark.parametrize(
    ("exit_code", "err_msg"),
    [
        (6, "quota exhausted"),
        (3, "network offline"),
        (127, "llmx binary not found on PATH"),
        (124, "llmx timed out after 300s"),
    ],
)
def test_fail_open_emits_unavailable_never_noop(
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
    assert "[CHALLENGER-UNAVAILABLE]" in captured.err
    assert f"exit={exit_code}" in captured.err

    receipt = json.loads(out_file.read_text(encoding="utf-8"))
    assert receipt["schema"] == "challenger-receipt/1"
    assert receipt["status"] == "unavailable"
    assert receipt["fail_open"] is True
    assert receipt["llmx_exit_code"] == exit_code
    assert receipt["fail_open_reason"] == err_msg
    assert receipt["verdict"] == "UNAVAILABLE"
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
