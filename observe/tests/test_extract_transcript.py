"""Tests for transcript source resolution and empty-versus-failed extraction."""
from __future__ import annotations

import sys
import sqlite3
from pathlib import Path

import pytest

SKILL_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS))

import extract_transcript as et  # noqa: E402
import extract_codex_transcript as ect  # noqa: E402


@pytest.fixture
def transcript_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(et, "TRANSCRIPT_BASE", tmp_path)
    return tmp_path


def test_resolve_prefers_canonical_over_topic_subdir(transcript_root: Path) -> None:
    canonical = transcript_root / "-Users-alien-Projects-agent-infra"
    subdir = transcript_root / "-Users-alien-Projects-agent-infra-research-papers-2026-06-20-refute"
    canonical.mkdir()
    subdir.mkdir()
    (canonical / "main.jsonl").write_text("{}\n")
    (subdir / "topic.jsonl").write_text("{}\n")

    resolved = et.resolve_project_dir("agent-infra")
    assert resolved == canonical


def test_find_transcripts_respects_days_window(transcript_root: Path) -> None:
    project_dir = transcript_root / "-Users-alien-Projects-agent-infra"
    project_dir.mkdir()
    recent = project_dir / "recent.jsonl"
    old = project_dir / "old.jsonl"
    recent.write_text("{}\n")
    old.write_text("{}\n")

    import os
    import time

    now = time.time()
    os.utime(recent, (now, now))
    os.utime(old, (now - 30 * 86400, now - 30 * 86400))

    found = et.find_transcripts("agent-infra", limit=5, days=7)
    assert [p.name for p in found] == ["recent.jsonl"]


@pytest.mark.parametrize("outside_window", [False, True])
def test_claude_empty_success_replaces_stale_output(
    transcript_root: Path, monkeypatch: pytest.MonkeyPatch, outside_window: bool,
) -> None:
    project_dir = transcript_root / "-Users-alien-Projects-agent-infra"
    project_dir.mkdir()
    if outside_window:
        (project_dir / "old.jsonl").write_text("{}\n")
    out = transcript_root / "output.md"
    out.write_text("previous run")
    monkeypatch.setattr(sys, "argv", ["extract_transcript.py", "agent-infra", "--days", "0", "--output", str(out)])

    assert et.main() is None
    assert out.read_text() == ""


def test_claude_missing_project_fails_without_erasing_output(
    transcript_root: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = transcript_root / "output.md"
    out.write_text("previous run")
    monkeypatch.setattr(sys, "argv", ["extract_transcript.py", "absent", "--output", str(out)])

    with pytest.raises(SystemExit) as error:
        et.main()
    assert error.value.code == 1
    assert out.read_text() == "previous run"


@pytest.mark.parametrize("outside_window", [False, True])
def test_codex_empty_success_replaces_stale_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside_window: bool,
) -> None:
    database = tmp_path / "state.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE threads (cwd TEXT, updated_at REAL)")
        if outside_window:
            connection.execute("INSERT INTO threads VALUES (?, ?)", ("/projects/agent-infra", 0))
    monkeypatch.setattr(ect, "CODEX_DB", database)
    out = tmp_path / "output.md"
    out.write_text("previous run")
    monkeypatch.setattr(sys, "argv", ["extract_codex_transcript.py", "agent-infra", "--days", "1", "--output", str(out)])

    assert ect.main() is None
    assert out.read_text() == ""


@pytest.mark.parametrize("database_exists", [False, True])
def test_codex_missing_or_broken_database_preserves_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database_exists: bool,
) -> None:
    database = tmp_path / "state.sqlite"
    if database_exists:
        database.touch()  # SQLite opens it, but the required threads table is absent.
    monkeypatch.setattr(ect, "CODEX_DB", database)
    out = tmp_path / "output.md"
    out.write_text("previous run")
    monkeypatch.setattr(sys, "argv", ["extract_codex_transcript.py", "agent-infra", "--output", str(out)])

    expected = sqlite3.OperationalError if database_exists else SystemExit
    with pytest.raises(expected) as error:
        ect.main()
    if not database_exists:
        assert error.value.code == 1
    assert out.read_text() == "previous run"


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    import json

    path.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    return path


def test_tool_result_never_flagged_as_likely_correction_while_human_pushback_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(et, "FULL_MODE", True)
    transcript = _write_jsonl(
        tmp_path / "sess-corr.jsonl",
        [
            {"type": "user", "message": {"content": "Check the failing test"}},
            {
                "type": "assistant",
                "message": {
                    "model": "claude-opus-5-5",
                    "content": [
                        {"type": "tool_use", "id": "toolu_01", "name": "Bash", "input": {"command": "pytest"}},
                    ],
                },
            },
            # Negative control 1: pure tool_result turn must NEVER be marked likely_correction
            {
                "type": "user",
                "message": {
                    "content": [
                        {"type": "tool_result", "tool_use_id": "toolu_01", "content": "ok", "is_error": False},
                    ],
                },
            },
            {
                "type": "assistant",
                "message": {"model": "claude-opus-5-5", "content": [{"type": "text", "text": "All green."}]},
            },
            # Negative control 2: isMeta / CLI wrapper text must NOT be marked likely_correction
            {
                "type": "user",
                "isMeta": True,
                "message": {"content": "<local-command-caveat>internal</local-command-caveat>"},
            },
            {
                "type": "user",
                "message": {"content": "<system-reminder>hook note</system-reminder>"},
            },
            # Positive control 1: short human pushback after assistant turn IS marked likely_correction
            {"type": "user", "message": {"content": "No, you ran the wrong suite."}},
            {
                "type": "assistant",
                "message": {
                    "model": "claude-opus-5-5",
                    "content": [
                        {"type": "tool_use", "id": "toolu_02", "name": "Read", "input": {"file_path": "a.py"}},
                    ],
                },
            },
            # Positive control 2: mixed tool_result + real short human text IS marked likely_correction
            {
                "type": "user",
                "message": {
                    "content": [
                        {"type": "tool_result", "tool_use_id": "toolu_02", "content": "aborted", "is_error": True},
                        {"type": "text", "text": "Stop, check b.py instead"},
                    ],
                },
            },
        ],
    )

    sess = et.process_transcript(transcript)
    flagged = [m["text"] for m in sess["messages"] if m.get("likely_correction")]
    assert flagged == [
        "No, you ran the wrong suite.",
        "[tool_result]\nStop, check b.py instead",
    ]
    md = et.format_markdown([sess], "agent-infra")
    assert "**USER:** [tool_result]\n\n" in md
    assert "**USER [CORRECTION]:** [tool_result]\n\n" not in md
    assert "**USER [CORRECTION]:** No, you ran the wrong suite." in md
    assert "**USER [CORRECTION]:** [tool_result]\nStop, check b.py instead" in md


def test_repl_synthetic_mirrors_are_collapsed_without_bloating_or_false_corrections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(et, "FULL_MODE", True)
    records: list[dict] = [
        {"type": "user", "message": {"content": "Scan the repo"}},
        {
            "type": "assistant",
            "message": {
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "tool_use", "id": "toolu_real_repl", "name": "REPL", "input": {"code": "await $`ls`"}},
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_real_repl", "content": "(dispatched #1)"},
                ],
            },
        },
    ]
    # Emit 25 synthetic Claude Code Mode repl_* inner-call mirror pairs (5 with is_error=True)
    for i in range(25):
        rid = f"repl_00000000-0000-0000-0000-{i:012d}"
        records.append({
            "type": "assistant",
            "isVirtual": True,
            "message": {
                "model": "<synthetic>",
                "content": [
                    {"type": "tool_use", "id": rid, "name": "Bash" if i % 5 else "Read", "input": {"command": f"echo {i}"}},
                ],
            },
        })
        records.append({
            "type": "user",
            "isVirtual": True,
            "turnCompanion": True,
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": rid, "content": "Exit code 1" if i < 5 else "", "is_error": i < 5},
                ],
            },
        })
    records.append({
        "type": "assistant",
        "message": {"model": "claude-opus-5-5", "content": [{"type": "text", "text": "Done scanning."}]},
    })
    records.append({"type": "user", "message": {"content": "Also check tests/"}})

    transcript = _write_jsonl(tmp_path / "sess-repl.jsonl", records)
    sess = et.process_transcript(transcript)

    assert sess["model"] == "claude-opus-5-5"
    assert sess["repl_mirrors_collapsed"] == 25
    # 3 pre-mirror + 1 collapsed summary + 2 post-mirror = 6 messages (not 55)
    assert sess["message_count"] == 6
    collapsed = [m for m in sess["messages"] if m["role"] == "repl_mirror"]
    assert len(collapsed) == 1
    assert "25 synthetic repl_* mirror call(s)" in collapsed[0]["text"]
    assert "Bash×20, Read×5" in collapsed[0]["text"]
    assert "5 errors" in collapsed[0]["text"]
    flagged = [m["text"] for m in sess["messages"] if m.get("likely_correction")]
    assert flagged == ["Also check tests/"]
