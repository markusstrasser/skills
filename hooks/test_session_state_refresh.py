"""Tests for session-state-refresh.py (mission-state, seats, peer inbox, cadence, agy shim)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "session-state-refresh.py"
SHIM = Path(__file__).resolve().parent / "agy_hook_shim.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("session_state_refresh", HOOK)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _setup_env(monkeypatch, tmp_path: Path):
    state_dir = tmp_path / "state"
    inbox_dir = tmp_path / "inbox"
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    monkeypatch.setenv("SESSION_STATE_REFRESH_DIR", str(state_dir))
    monkeypatch.setenv("AGENT_INBOX_HOME", str(inbox_dir))
    monkeypatch.setenv("CLAUDE_CACHE_DIR", str(cache_dir))
    return state_dir, inbox_dir, cache_dir


def test_session_start_emits_mission_and_seats_without_quota_meter(monkeypatch, tmp_path: Path):
    _, _, cache_dir = _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "mission-state.md").write_text(
        "# Mission State\n- standing_auth: $10 Modal cap, execute cheap fixes directly\n- graveyard: v1-hack failed\n",
        encoding="utf-8",
    )
    now = 1_800_000_000.0
    # Positive control: even when rate-limits.tsv shows heavy burn, quota meters must stay out of agent context.
    (cache_dir / "rate-limits.tsv").write_text(
        f"2026-12-03T12:00:00+00:00\t90\t{int(now + 7200)}\t95\t{int(now + 86400)}\n",
        encoding="utf-8",
    )
    (cache_dir / "llmx-routing.json").write_text(
        json.dumps({"cli_providers": {"codex-cli": {"installed": True}, "claude-cli": {"installed": True}, "agy-cli": {"installed": True}}}),
        encoding="utf-8",
    )

    mod = _load_mod()
    out = mod.handle_payload(
        {"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "aaaa1111-xxxx"},
        now=now,
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "MISSION STATE" in ctx
    assert "standing_auth: $10 Modal cap" in ctx
    assert "RUNTIME SEATS:" in ctx
    assert "gpt-6.2-sol" in ctx
    assert "QUOTA" not in ctx
    assert "Claude sub meter" not in ctx
    assert "5h=90%" not in ctx
    assert "7d=95%" not in ctx


def test_unchanged_mission_state_not_resent_until_mtime_bump(monkeypatch, tmp_path: Path):
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    (repo / ".claude").mkdir(parents=True)
    ms = repo / ".claude" / "mission-state.md"
    ms.write_text("standing_auth: $5\n", encoding="utf-8")

    mod = _load_mod()
    base = {"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": "bbbb2222-xxxx"}
    assert mod.handle_payload({**base, "hook_event_name": "SessionStart"})
    for _ in range(30):
        assert mod.handle_payload(base) == {}
    ms.write_text("standing_auth: $25\n", encoding="utf-8")
    os.utime(ms, (time.time() + 10, time.time() + 10))
    r = mod.handle_payload(base)
    ctx = r["hookSpecificOutput"]["additionalContext"]
    assert "UPDATED .claude/mission-state.md" in ctx
    assert "standing_auth: $25" in ctx
    assert mod.handle_payload(base) == {}


def test_peer_inbox_delivers_once_and_skips_self_echo(monkeypatch, tmp_path: Path):
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()

    # Session A starts
    assert mod.handle_payload({"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "aaaa1111"})
    # Session A posts a broadcast -> must NOT echo back to Session A
    mod.post_inbox_message(str(repo), "self broadcast", to="broadcast", sender="aaaa1111-opus")
    assert mod.handle_payload({"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": "aaaa1111"}) == {}

    # Peer Session B posts a broadcast AND a direct message to aaaa1111
    mod.post_inbox_message(str(repo), "main is green at abc1234", to="broadcast", sender="cccc3333-sol")
    mod.post_inbox_message(str(repo), "check bench.py line 42", to="aaaa1111", sender="dddd4444-astra")

    r = mod.handle_payload({"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": "aaaa1111"})
    ctx = r["hookSpecificOutput"]["additionalContext"]
    assert "PEER INBOX" in ctx
    assert "main is green at abc1234" in ctx
    assert "check bench.py line 42" in ctx

    # Next turn must not duplicate already-read messages
    assert mod.handle_payload({"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": "aaaa1111"}) == {}

    # A second peer Session E still receives the broadcast (per-session offsets!)
    re_start = mod.handle_payload({"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "eeee5555"})
    assert "main is green at abc1234" in re_start["hookSpecificOutput"]["additionalContext"]
    assert "check bench.py line 42" not in re_start["hookSpecificOutput"]["additionalContext"]


def test_a_note_posted_before_a_compaction_reaches_the_model(monkeypatch, tmp_path: Path):
    """PostCompact output is never shown to the model. Until 2026-12-23 that event drained the inbox, so
    the SessionStart that follows found nothing unread and the note was lost without a trace."""
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()
    mod.post_inbox_message(str(repo), "operator ruling: keep both", to="aaaa1111", sender="bbbb2222")
    event = {"cwd": str(repo), "session_id": "aaaa1111"}
    assert mod.handle_payload({"hook_event_name": "PostCompact", **event}) == {}
    out = mod.handle_payload({"hook_event_name": "SessionStart", "source": "compact", **event})
    assert "operator ruling: keep both" in out["hookSpecificOutput"]["additionalContext"]


def test_codex_sessions_launched_together_keep_separate_identities(monkeypatch, tmp_path: Path):
    """UUIDv7 ids created within 65 s share their first eight digits. Until 2026-12-23 those sessions
    shared one state file and inbox: each hid the other as a peer and swallowed its messages."""
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()
    a, b = "01a2a461-0000-7000-8000-aaaaaaaaaaaa", "01a2a461-0001-7000-8000-bbbbbbbbbbbb"

    def turn(sid: str, event: str = "UserPromptSubmit") -> str:
        out = mod.handle_payload({"hook_event_name": event, "cwd": str(repo), "session_id": sid})
        return (out.get("hookSpecificOutput") or {}).get("additionalContext", "")

    turn(a, "SessionStart")
    assert "aaaaaaaa" in turn(b, "SessionStart")  # b sees a as a live peer

    monkeypatch.setattr(mod, "_resolve_env_session_id", lambda: a)
    mod.post_inbox_message(str(repo), "broadcast from a")
    mod.post_inbox_message(str(repo), "short address", to="bbbbbbbb")
    mod.post_inbox_message(str(repo), "full address", to=b)
    seen_by_b = turn(b)
    assert all(text in seen_by_b for text in ("broadcast from a", "short address", "full address"))
    assert turn(a) == ""

    # The old address is ambiguous, so every session that shares it gets the note.
    mod.post_inbox_message(str(repo), "old address", to="01a2a461", sender="cccc3333")
    assert "old address" in turn(a) and "old address" in turn(b)
    assert turn(a) == turn(b) == ""


def test_a_running_codex_session_keeps_its_read_position_across_the_rename(monkeypatch, tmp_path: Path):
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()
    sid = "01a2a461-0000-7000-8000-aaaaaaaaaaaa"
    path = mod.post_inbox_message(str(repo), "already read", to="01a2a461", sender="cccc3333")
    mod._save_state("01a2a461", {"turns": 3, "offsets": {path.name: path.stat().st_size}})
    assert mod.handle_payload({"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": sid}) == {}


def test_a_cut_or_dropped_direct_note_names_the_file_that_holds_it(monkeypatch, tmp_path: Path):
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()

    def drain(sid8: str) -> str:
        out = mod.handle_payload({"hook_event_name": "UserPromptSubmit", "cwd": str(repo), "session_id": sid8})
        return out["hookSpecificOutput"]["additionalContext"]

    path = mod.post_inbox_message(str(repo), "x" * 900 + " END", to="aaaa1111", sender="bbbb2222")
    ctx = drain("aaaa1111")
    assert " END" not in ctx
    assert f"[cut at 800 of 904 characters; full text in {path}]" in ctx

    for i in range(10):
        path = mod.post_inbox_message(str(repo), f"note-{i}.", to="cccc3333", sender="bbbb2222")
    ctx = drain("cccc3333")
    assert [i for i in range(10) if f"note-{i}." in ctx] == list(range(2, 10))
    assert f"(+2 older unread in {path})" in ctx

    mod.post_inbox_message(str(repo), "short", to="dddd4444", sender="bbbb2222")
    ctx = drain("dddd4444")
    assert "[cut at" not in ctx and "older unread" not in ctx


def test_peer_inbox_drops_stale_broadcasts_and_shows_date(monkeypatch, tmp_path: Path):
    _, inbox_dir, _ = _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    mod = _load_mod()
    bcast = inbox_dir / "demo-repo" / "broadcast.jsonl"
    bcast.parent.mkdir(parents=True)
    # One 48h-old broadcast (stale) and one 1h-old broadcast (fresh)
    rows = [
        {"ts": "2026-12-04T08:15:00Z", "from": "old-peer", "to": "broadcast", "message": "stale P0 landed"},
        {"ts": "2026-12-06T09:30:00Z", "from": "new-peer", "to": "broadcast", "message": "fresh fix landed"},
    ]
    bcast.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    now = 1_796_553_000.0  # 2026-12-06T10:30:00Z
    out = mod.handle_payload(
        {"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "fresh999"},
        now=now,
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "stale P0 landed" not in ctx
    assert "fresh fix landed" in ctx
    assert "[12-06 09:30 from new-peer]" in ctx


def test_agy_hook_shim_preinvocation_injects_inbox(tmp_path: Path):
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    env = os.environ.copy()
    env["SESSION_STATE_REFRESH_DIR"] = str(tmp_path / "state")
    env["AGENT_INBOX_HOME"] = str(tmp_path / "inbox")
    env["CLAUDE_CACHE_DIR"] = str(tmp_path / "cache")
    env["AGY_HOOK_STATE_DIR"] = str(tmp_path / "shim-seen")
    (tmp_path / "cache").mkdir()

    # Post message via CLI
    subprocess.run(
        [sys.executable, str(HOOK), "--post", "Opus landed fix 9999aaa", "--to", "broadcast", "--from", "opus-1", "--cwd", str(repo)],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = {
        "hookEventName": "PreInvocation",
        "conversationId": "ffff6666-test",
        "cwd": str(repo),
        "lastUserInput": "what is status?",
    }
    proc = subprocess.run(
        [sys.executable, str(SHIM), "--event", "PreInvocation", "--run", f"python3 {HOOK}"],
        input=json.dumps(payload),
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    res = json.loads(proc.stdout)
    steps = res.get("injectSteps") or []
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert "Opus landed fix 9999aaa" in msg


def test_mission_state_char_truncation_preserves_graveyard_and_next_priorities(monkeypatch, tmp_path: Path):
    """Positive control for the 19-line / >2200-char arena bug that silently clipped Graveyard."""
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "arena"
    (repo / ".claude").mkdir(parents=True)
    # 15 lines total (well under 40 lines), >3200 bytes (over 2200 chars).
    verbose_bullets = "\n".join(
        f"- **Verbose Candidate {i}:** " + ("metric=0.95 detail " * 14) for i in range(1, 10)
    )
    content = (
        "# Arena Mission State\n\n"
        "- **HEAD:** `33eb9632`\n"
        "- **Modal Budget:** `$46.71 / $50.00` (`$3.29` unspent)\n"
        f"{verbose_bullets}\n"
        "- **Next Priorities (within `$3.29` remaining cap):**\n"
        "  1. **Phase 0:** Virgin eval >=1M roots.\n"
        "  2. **Phase 1:** Blinded Mac playtest.\n"
        "- **Graveyard:** `Twice` CRN; `--cuda-graph`; `SP3O`; naive BC Rogue.\n"
    )
    raw_bytes = len(content.encode("utf-8"))
    assert len(content.splitlines()) < 40
    assert raw_bytes > 2200
    (repo / ".claude" / "mission-state.md").write_text(content, encoding="utf-8")

    mod = _load_mod()
    out = mod.handle_payload(
        {"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "trunc1111"}
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    # Must preserve head + Next Priorities + Graveyard, and report exact byte count + char/line cap.
    assert "# Arena Mission State" in ctx
    assert "Modal Budget" in ctx
    assert "Next Priorities" in ctx
    assert "Virgin eval >=1M roots." in ctx
    assert "Graveyard:" in ctx
    assert "--cuda-graph" in ctx
    assert "<=2200 chars / <=40 lines" in ctx
    assert f"{raw_bytes} bytes" in ctx
    # Extract mission section alone and verify it respects MISSION_MAX_CHARS.
    mission_part = ctx.split("\n\nRUNTIME SEATS")[0].split("MISSION STATE (.claude/mission-state.md):\n", 1)[1]
    assert len(mission_part) <= mod.MISSION_MAX_CHARS


def test_mission_state_line_truncation_preserves_heading_graveyard(monkeypatch, tmp_path: Path):
    """Positive control: >45 short lines still preserves a trailing ## Graveyard section."""
    _setup_env(monkeypatch, tmp_path)
    repo = tmp_path / "proj"
    (repo / ".claude").mkdir(parents=True)
    body = "\n".join(f"- status line {i}" for i in range(1, 55))
    content = (
        "# Proj Mission State\n"
        f"{body}\n"
        "## Graveyard\n"
        "- NEVER retry broken-v1\n"
    )
    (repo / ".claude" / "mission-state.md").write_text(content, encoding="utf-8")

    mod = _load_mod()
    out = mod.handle_payload(
        {"hook_event_name": "SessionStart", "cwd": str(repo), "session_id": "trunc2222"}
    )
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "## Graveyard" in ctx
    assert "NEVER retry broken-v1" in ctx
    assert "<=2200 chars / <=40 lines" in ctx
    assert f"{len(content.encode('utf-8'))} bytes" in ctx


def test_mission_overflow_keeps_live_constraints_and_questions_before_history(tmp_path: Path):
    mod = _load_mod()
    (tmp_path / ".claude").mkdir()
    mission = tmp_path / ".claude" / "mission-state.md"
    live = (
        "## Guardrails\n- Operator starts the judge.\n"
        "## Status\n- **Modal Budget:** $2 remaining\n"
        "## Rulings & Open Splits\n- **Ruled:** Keep both methods.\n"
        "- **Open:** Wilson or exact?\n- **Next Priorities:**\n  - Replay the witness."
    )
    history = "## Graveyard (DO NOT RE-PITCH)\n- " + "stale " * 120
    for content in (
        "# Project\n## Status\n" + "- verbose metric\n" * 84 + live + "\n" + history,
        "# Project\n" + history + "\n## Status\n- " + "x" * 1950 + "\n" + live,
        "# Project\n" + live + "\n" + history * 5,
        "# Project\n" + live + "\n## Graveyard\n" + "- obsolete\n" * 80,
    ):
        mission.write_text(content, encoding="utf-8")
        shown, _ = mod._read_mission_state(tmp_path)
        for line in live.splitlines():
            assert line in shown
        assert "truncated" in shown
        assert len(shown) <= mod.MISSION_MAX_CHARS
        assert len(shown.splitlines()) <= mod.MISSION_MAX_LINES


def test_history_cannot_displace_current_decisions_or_split_a_rule(tmp_path: Path):
    mod = _load_mod()
    (tmp_path / ".claude").mkdir()
    mission = tmp_path / ".claude" / "mission-state.md"
    current = "- **Standing auth:** local only\n- **Open decisions:**\n  - Recheck the denominator"
    verbose = "- **Graveyard:** " + "old " * 550
    for source in (current + "\n" + verbose, verbose + "\n" + current):
        mission.write_text(source, encoding="utf-8")
        shown, _ = mod._read_mission_state(tmp_path)
        assert current in shown
        assert "old old" not in shown
    mission.write_text(current, encoding="utf-8")
    assert mod._read_mission_state(tmp_path)[0] == current
    status = "## Status\n- Review in progress " + "a" * 1400
    mission.write_text(status + "\n## Graveyard\n- " + "b" * 750 + "\n" + current, encoding="utf-8")
    shown, _ = mod._read_mission_state(tmp_path)
    assert status in shown and current in shown and "bbb" not in shown


def test_stop_and_clear_stop_cli_helpers(tmp_path: Path):
    repo = tmp_path / "arena"
    repo.mkdir()
    stop_dir = tmp_path / "STOP"
    env = os.environ.copy()
    env["AGENT_STOP_DIR"] = str(stop_dir)

    # Session-targeted STOP file
    p1 = subprocess.run(
        [sys.executable, str(HOOK), "--stop", "f4d10691", "Halt: dirtying main", "--from", "coord"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    f_sid = stop_dir / "f4d10691"
    assert f_sid.is_file(), p1.stdout
    txt = f_sid.read_text(encoding="utf-8")
    assert "Halt: dirtying main" in txt
    assert "from coord" in txt

    # Project-targeted STOP file (--stop project ...)
    subprocess.run(
        [sys.executable, str(HOOK), "--stop", "project", "Freeze repo", "--cwd", str(repo)],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    f_proj = stop_dir / "arena"
    assert f_proj.is_file()
    assert "Freeze repo" in f_proj.read_text(encoding="utf-8")

    # --clear-stop removes target cleanly
    p_clr = subprocess.run(
        [sys.executable, str(HOOK), "--clear-stop", "f4d10691"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert not f_sid.exists()
    assert "cleared" in p_clr.stdout


def test_broadcast_utf8_byte_cap_preserves_direct_handoffs_and_disk_records(monkeypatch, tmp_path: Path):
    """Broadcast slice stays <= 600 UTF-8 bytes incl. multibyte & overflow note, while direct <sid8> messages stay unstarved at 800 chars."""
    _, inbox_dir, _ = _setup_env(monkeypatch, tmp_path)
    mod = _load_mod()
    repo = tmp_path / "genome-engine"
    (repo / ".git").mkdir(parents=True)
    proj_inbox = inbox_dir / "genome-engine"
    proj_inbox.mkdir(parents=True)

    # Write 10x 800-char multibyte broadcasts (would be >16 KB uncapped!)
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    bcast_path = proj_inbox / "broadcast.jsonl"
    with bcast_path.open("w", encoding="utf-8") as fh:
        for i in range(10):
            fh.write(json.dumps({"ts": now_iso, "from": f"peer{i}", "message": f"msg{i} " + ("日本語" * 260)}) + "\n")

    # Write an older direct <sid8> handoff message (~750 chars) that MUST survive unstarved
    direct_msg = "DIRECT_HANDOFF_START " + ("x" * 700) + " DIRECT_HANDOFF_END"
    (proj_inbox / "abcd1234.jsonl").write_text(
        json.dumps({"ts": now_iso, "from": "coord", "message": direct_msg}) + "\n",
        encoding="utf-8",
    )

    offsets: dict[str, int] = {}
    msgs, _ = mod._drain_inbox_with_alerts("genome-engine", "abcd1234", offsets)
    bcast_lines = [m for m in msgs if "DIRECT_HANDOFF_START" not in m]
    direct_lines = [m for m in msgs if "DIRECT_HANDOFF_START" in m]

    assert len("\n".join(bcast_lines).encode("utf-8")) <= mod.INBOX_BROADCAST_MAX_BYTES, bcast_lines
    assert any("older unread in ~/.claude/inbox/genome-engine/broadcast.jsonl" in m for m in bcast_lines)
    assert len(direct_lines) == 1
    assert "DIRECT_HANDOFF_END" in direct_lines[0]
    # Disk file retains all 10 broadcasts intact for inspection
    assert len(bcast_path.read_text(encoding="utf-8").splitlines()) == 10


def test_quota_alert_resolves_sibling_quota_state_module(monkeypatch, tmp_path: Path):
    """Positive control: _read_quota_alert must import sibling skills/hooks/quota_state.py cleanly."""
    _setup_env(monkeypatch, tmp_path)
    mod = _load_mod()
    qpath = tmp_path / "quota-state.json"
    future_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600))
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    qpath.write_text(
        json.dumps({
            "codex": {
                "status": "exhausted",
                "reason": "weekly limit reached",
                "updated_at": now_iso,
                "resets_at": future_iso,
                "fallback_hint": "use gemini",
            }
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("QUOTA_STATE_PATH", str(qpath))
    line = mod._read_quota_alert(time.time())
    assert "codex" in line and "exhausted" in line, repr(line)


def test_transcript_text_resolves_agentlogs_authorship():
    """Positive control: skills/hooks/transcript_text.py resolves ~/Projects/agentlogs/src/agentlogs/authorship.py."""
    hooks_dir = str(HOOK.parent)
    if hooks_dir not in sys.path:
        sys.path.insert(0, hooks_dir)
    import transcript_text

    assert transcript_text._AUTHORSHIP.is_file(), f"missing {transcript_text._AUTHORSHIP}"
    assert transcript_text.is_operator_authored({"type": "user", "message": {"content": "hello"}}) is True
    assert transcript_text.is_operator_authored({"type": "user", "isMeta": True, "message": {"content": "hello"}}) is False
