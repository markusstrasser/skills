"""Tests for codex_hook_shim.py — Claude-dialect hook output -> Codex contract."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

SHIM = Path(__file__).resolve().parent / "codex_hook_shim.py"


def test_pending_tool_receipt_is_correlated_without_values(tmp_path: Path) -> None:
    sentinel = "FAKE_SENSITIVE_VALUE_never_log"
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)
    payload = json.dumps({"tool_name": "Bash", "tool_use_id": sentinel,
                          "tool_input": {"command": sentinel, "timeout_ms": 123}})
    result = run_shim("exit 0", "PreToolUse", payload,
                      extra_env={"HOME": str(tmp_path)})
    receipt = json.loads(log.read_text())
    assert receipt["pending_tool"] == {
        "shape": "valid", "tool_name": "Bash",
        "tool_input_keys": ["command", "timeout_ms"],
        "tool_use_id_sha256": hashlib.sha256(sentinel.encode()).hexdigest(),
    }
    assert sentinel not in log.read_text() + result.stdout + result.stderr
    assert result.returncode == 0


def test_malformed_pending_tool_receipt_preserves_block(tmp_path: Path) -> None:
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)
    for payload, shape in [("[]", "not_object"), ("null", "not_object"),
                           ("not-json", "invalid_json"),
                           ('{"tool_name":"Bash","tool_input":[]}', "invalid_fields")]:
        result = run_shim("printf blocked >&2; exit 2", "PreToolUse", payload,
                          extra_env={"HOME": str(tmp_path)})
        receipt = json.loads(log.read_text().splitlines()[-1])
        assert receipt["pending_tool"]["shape"] == shape
        assert result.returncode == 2
        assert result.stderr == "blocked"


def test_pending_tool_metadata_does_not_affect_other_events(tmp_path: Path) -> None:
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)
    result = run_shim("exit 0", "SessionStart", extra_env={"HOME": str(tmp_path)})
    assert "pending_tool" not in json.loads(log.read_text())
    assert result.returncode == 0


def test_oversized_invocation_log_is_rotated_not_lost(tmp_path: Path) -> None:
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)
    with log.open("wb") as f:  # sparse: past the threshold without using disk
        f.truncate(256 * 1024 * 1024)
    result = run_shim("exit 0", "SessionStart", extra_env={"HOME": str(tmp_path)})
    assert result.returncode == 0
    assert len(log.read_text().splitlines()) == 1
    assert list(log.parent.glob("hook_shim_invocations-until-*.jsonl*"))


def test_unencodable_tool_id_keeps_each_receipt_and_inner_contract(tmp_path: Path) -> None:
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)
    for count, tool_id in enumerate(["\ud800", "\udfff"], start=1):
        payload = json.dumps({"tool_name": "Bash", "tool_use_id": tool_id,
                              "tool_input": {"command": "FAKE_SECRET_VALUE"}})
        # A real child compares exact stdin without reflecting it to either stream.
        import shlex
        inner = (f"{shlex.quote(sys.executable)} -c " + shlex.quote(
            "import sys; expected=" + repr(payload) +
            "; assert sys.stdin.read()==expected; "
            "print('safe output'); print('blocked',file=sys.stderr); sys.exit(2)"))
        result = run_shim(inner, "PreToolUse", payload, extra_env={"HOME": str(tmp_path)})
        assert result.returncode == 2
        assert result.stderr == "blocked\n"
        assert json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"] == "safe output"
        lines = log.read_text().splitlines() if log.exists() else []
        assert len(lines) == count
        receipt = json.loads(lines[-1])
        assert receipt["rc"] == 2 and receipt["event"] == "PreToolUse"
        assert isinstance(receipt["duration_ms"], int)
        assert receipt["pending_tool"] == {"shape": "invalid_fields", "tool_name": "Bash",
                                           "tool_input_keys": ["command"]}
        assert "FAKE_SECRET_VALUE" not in log.read_text() + result.stdout + result.stderr


def run_shim(
    inner_cmd: str,
    event: str,
    payload: str = "{}",
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    env = {"CODEX_HOOK_EVENT": event, "PATH": "/usr/bin:/bin"}
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, str(SHIM), inner_cmd],
        input=payload,
        text=True,
        capture_output=True,
        env=env,
    )


def test_top_level_additional_context_is_rewrapped() -> None:
    inner = """printf '%s' '{"decision":"allow","additionalContext":"use /epistemics"}'"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 0
    out = json.loads(res.stdout)
    assert "additionalContext" not in out  # lifted out of top level
    hs = out["hookSpecificOutput"]
    assert hs["hookEventName"] == "PreToolUse"
    assert hs["additionalContext"] == "use /epistemics"


def test_exit2_with_stdout_decision_gets_stderr_reason() -> None:
    inner = """printf '%s' '{"decision":"block","reason":"PROCESS CEILING"}'; exit 2"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 2
    assert "PROCESS CEILING" in res.stderr  # reason copied to stderr for Codex
    assert json.loads(res.stdout)["decision"] == "block"


def test_exit2_plain_stderr_passthrough() -> None:
    # data-guard style: reason already on stderr, exit 2.
    inner = """printf 'BLOCKED: data/ is read-only' >&2; exit 2"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 2
    assert res.stderr.strip() == "BLOCKED: data/ is read-only"
    assert res.stdout == ""


def test_noop_hook_emits_nothing() -> None:
    res = run_shim("exit 0", "PreToolUse")
    assert res.returncode == 0
    assert res.stdout == ""
    assert res.stderr == ""


def test_non_json_stdout_on_strict_event_becomes_additional_context() -> None:
    inner = """printf 'just a reminder'"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 0
    out = json.loads(res.stdout)
    assert out["hookSpecificOutput"]["additionalContext"] == "just a reminder"


def test_plain_text_passthrough_on_sessionstart() -> None:
    inner = """printf 'context line'"""
    res = run_shim(inner, "SessionStart")
    assert res.returncode == 0
    assert res.stdout == "context line"  # SessionStart accepts plain text


def test_payload_reaches_inner_hook_on_stdin() -> None:
    inner = """cat"""  # echoes stdin to stdout
    res = run_shim(inner, "SessionStart", payload="hello-payload")
    assert "hello-payload" in res.stdout


def test_block_decision_without_reason_gets_one() -> None:
    inner = """printf '%s' '{"decision":"block"}'; exit 2"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 2
    out = json.loads(res.stdout)
    assert out["reason"]  # non-empty reason synthesized
    assert res.stderr.strip()  # and mirrored to stderr


def test_noop_hook_does_not_probe_process_tree_for_unused_tty(tmp_path: Path) -> None:
    ps_marker = tmp_path / "ps-called"
    fake_ps = tmp_path / "ps"
    fake_ps.write_text(
        f"#!/bin/sh\nprintf called > {ps_marker}\n",
        encoding="utf-8",
    )
    fake_ps.chmod(0o755)

    res = run_shim(
        "exit 0",
        "PreToolUse",
        extra_env={"PATH": str(tmp_path)},
    )

    assert res.returncode == 0
    assert not ps_marker.exists()


def test_pending_title_is_claimed_before_lazy_tty_probe(tmp_path: Path) -> None:
    ps_marker = tmp_path / "ps-called"
    pid_capture = tmp_path / "agent-pid"
    fake_ps = tmp_path / "ps"
    fake_ps.write_text(
        f"#!/bin/sh\nprintf called >> {ps_marker}\n",
        encoding="utf-8",
    )
    fake_ps.chmod(0o755)
    inner = (
        'printf "%s" "$COCKPIT_AGENT_PID" > "$PID_CAPTURE"; '
        'printf title > "/tmp/cockpit-tab-pending-${COCKPIT_AGENT_PID}"'
    )

    res = run_shim(
        inner,
        "PreToolUse",
        extra_env={"PATH": str(tmp_path), "PID_CAPTURE": str(pid_capture)},
    )

    assert res.returncode == 0
    assert ps_marker.exists()
    agent_pid = pid_capture.read_text(encoding="utf-8")
    assert not Path(f"/tmp/cockpit-tab-pending-{agent_pid}").exists()


def test_rotation_prunes_archives_beyond_keep(tmp_path: Path) -> None:
    import os

    log_dir = tmp_path / ".codex/log"
    log_dir.mkdir(parents=True)
    for i in range(15):  # older manual names and per-rotation names both count
        name = f"hook_shim_invocations-until-2026-01-{i + 1:02d}-1.jsonl.zst"
        if i == 0:
            name = "hook_shim_invocations-2026-06-11--2026-08-20.jsonl.zst"
        archive = log_dir / name
        archive.write_bytes(b"x")
        os.utime(archive, (1_700_000_000 + i, 1_700_000_000 + i))
    in_flight = log_dir / "hook_shim_invocations-until-2026-02-01-2.jsonl"
    in_flight.write_text("{}\n")
    unrelated = log_dir / "other-2026.jsonl.zst"
    unrelated.write_bytes(b"x")
    log = log_dir / "hook_shim_invocations.jsonl"
    with log.open("wb") as f:
        f.truncate(256 * 1024 * 1024)
    result = run_shim("exit 0", "SessionStart", extra_env={"HOME": str(tmp_path)})
    assert result.returncode == 0
    # The archive rotated by this call is still compressing when pruning runs, so only
    # the 15 pre-existing finished archives are subject to the keep-12 cap.
    kept = sorted(p.name for p in log_dir.glob("hook_shim_invocations-*.jsonl.zst")
                  if "2026-01-" in p.name or "2026-06-11" in p.name)
    assert len(kept) == 12
    assert "hook_shim_invocations-2026-06-11--2026-08-20.jsonl.zst" not in kept  # oldest gone
    assert "hook_shim_invocations-until-2026-01-15-1.jsonl.zst" in kept  # newest kept
    assert unrelated.exists()
    assert in_flight.exists() or list(log_dir.glob("hook_shim_invocations-until-2026-02-01-2*"))


def test_pretool_updated_input_gets_codex_allow() -> None:
    inner = """printf '%s' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","updatedInput":{"command":"git --no-pager diff --no-ext-diff"}},"additionalContext":"note"}'"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 0
    hs = json.loads(res.stdout)["hookSpecificOutput"]
    assert hs["permissionDecision"] == "allow"
    assert hs["updatedInput"] == {"command": "git --no-pager diff --no-ext-diff"}
    assert hs["additionalContext"] == "note"


def test_pretool_updated_input_without_command_is_dropped() -> None:
    inner = """printf '%s' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","updatedInput":{"file_path":"x"}}}'"""
    res = run_shim(inner, "PreToolUse")
    assert res.returncode == 0
    hs = json.loads(res.stdout)["hookSpecificOutput"]
    assert "updatedInput" not in hs and "permissionDecision" not in hs


def test_g1_postcompact_stop_subagentstop_strip_hook_specific_into_system_message() -> None:
    """Codex PostCompact/Stop/SubagentStop schemas declare additionalProperties:false
    without hookSpecificOutput; shim must strip hookSpecificOutput & top-level
    additionalContext and fold advisory text into top-level systemMessage."""
    for event in ("PostCompact", "Stop", "SubagentStop"):
        inner_hs = (
            f"""printf '%s' '{{"hookSpecificOutput":{{"hookEventName":"{event}","additionalContext":"mission refreshed"}}}}'"""
        )
        res = run_shim(inner_hs, event)
        assert res.returncode == 0
        out = json.loads(res.stdout)
        assert "hookSpecificOutput" not in out
        assert "additionalContext" not in out
        assert out["systemMessage"] == "mission refreshed"

        inner_both = (
            f"""printf '%s' '{{"systemMessage":"existing","additionalContext":"top note","hookSpecificOutput":{{"hookEventName":"{event}","additionalContext":"nested note"}}}}'"""
        )
        res2 = run_shim(inner_both, event)
        assert res2.returncode == 0
        out2 = json.loads(res2.stdout)
        assert "hookSpecificOutput" not in out2
        assert "additionalContext" not in out2
        assert out2["systemMessage"] == "existing\n\ntop note\n\nnested note"

    # codex_hook_compat must reject hookSpecificOutput on PostCompact/Stop/SubagentStop
    sys.path.insert(0, str(SHIM.parent))
    import codex_hook_compat as chc

    assert "Stop" not in chc.HOOK_SPECIFIC_EVENTS
    assert "SubagentStop" not in chc.HOOK_SPECIFIC_EVENTS
    for event in ("PostCompact", "Stop", "SubagentStop"):
        ref = chc.HookRef("test", event, "<all>", 0, "true")
        bad = json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": "oops"}})
        prob = chc._json_stdout_problem(ref, bad)
        assert prob and "hookSpecificOutput is forbidden" in prob
        good = json.dumps({"systemMessage": "clean advisory"})
        assert chc._json_stdout_problem(ref, good) is None


def test_extract_apply_patch_mutations_all_operations_and_relative_cwd() -> None:
    sys.path.insert(0, str(SHIM.parent))
    import codex_hook_shim as shim

    patch = "\n".join(
        [
            "*** Begin Patch",
            "*** Add File: scripts/new_tool.py",
            "+def f():",
            "+    # *** Delete File: fake_inside_body.py",
            "+    return 1",
            "*** Update File: GOALS.md",
            "@@",
            "-old",
            "+*** Add File: fake_in_hunk.py",
            "+new",
            "*** Update File: src/old name.py",
            "*** Move to: src/new name.py",
            "@@",
            "-a",
            "+b",
            "*** Delete File: /abs/obsolete.txt",
            "*** End Patch",
        ]
    )
    muts = shim.extract_apply_patch_mutations(patch, cwd="/Users/alien/Projects/arena")
    assert muts == [
        shim.FileMutation("add", "/Users/alien/Projects/arena/scripts/new_tool.py", None),
        shim.FileMutation("update", "/Users/alien/Projects/arena/GOALS.md", None),
        shim.FileMutation(
            "move",
            "/Users/alien/Projects/arena/src/old name.py",
            "/Users/alien/Projects/arena/src/new name.py",
        ),
        shim.FileMutation("delete", "/abs/obsolete.txt", None),
    ]

    # Heredoc-wrapped shell invocation form also parses cleanly (including leading `cd sub &&`)
    wrapped = "apply_patch <<'EOF'\n*** Begin Patch\n*** Update File: ./sub/../GOALS.md\n@@\n-x\n+y\n*** End Patch\nEOF\n"
    assert shim.extract_apply_patch_mutations(wrapped, cwd="/repo") == [
        shim.FileMutation("update", "/repo/GOALS.md", None)
    ]

    cd_wrapped = "cd nested && apply_patch <<'EOF'\n*** Begin Patch\n*** Update File: GOALS.md\n@@\n-x\n+y\n*** End Patch\nEOF\n"
    assert shim.extract_apply_patch_mutations(cd_wrapped, cwd="/repo") == [
        shim.FileMutation("update", "/repo/nested/GOALS.md", None)
    ]

    # Security regression: indented ` *** End Patch` context line inside a diff hunk must NOT stop parsing!
    spoof_end = "\n".join(
        [
            "*** Begin Patch",
            "*** Update File: README.md",
            "@@",
            " *** End Patch",
            "+safe line",
            "*** Update File: GOALS.md",
            "@@",
            "-old",
            "+new",
            "*** End Patch",
        ]
    )
    assert shim.extract_apply_patch_mutations(spoof_end, cwd="/repo") == [
        shim.FileMutation("update", "/repo/README.md", None),
        shim.FileMutation("update", "/repo/GOALS.md", None),
    ]


def test_apply_patch_pretool_enforces_shared_infra_guard_single_multi_and_move(tmp_path: Path) -> None:
    guard = tmp_path / "pretool-shared-infra-guard.sh"
    guard.write_text(
        "#!/usr/bin/env bash\n"
        "INPUT=$(cat)\n"
        'FPATH=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get(\'file_path\',\'\'))" 2>/dev/null)\n'
        'case "$FPATH" in\n'
        "  */GOALS.md)\n"
        '    echo "BLOCK: GOALS.md is human-owned. Edit it yourself." >&2\n'
        "    exit 2\n"
        "    ;;\n"
        "esac\n"
        "exit 0\n",
        encoding="utf-8",
    )
    guard.chmod(0o755)
    log = tmp_path / ".codex/log/hook_shim_invocations.jsonl"
    log.parent.mkdir(parents=True)

    def _run_patch(patch_text: str) -> subprocess.CompletedProcess:
        payload = json.dumps(
            {
                "session_id": "codex-ap-1",
                "cwd": str(tmp_path),
                "tool_name": "apply_patch",
                "tool_use_id": "call_ap_1",
                "tool_input": {"command": patch_text},
            }
        )
        return run_shim(
            str(guard),
            "PreToolUse",
            payload,
            extra_env={"HOME": str(tmp_path), "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin"},
        )

    # Positive control 1: direct Update File on GOALS.md -> BLOCKED (exit 2)!
    r_upd = _run_patch("*** Begin Patch\n*** Update File: GOALS.md\n@@\n-a\n+b\n*** End Patch\n")
    assert r_upd.returncode == 2
    assert "GOALS.md is human-owned" in r_upd.stderr

    # Positive control 2: multi-file patch touching safe file FIRST and GOALS.md SECOND -> BLOCKED!
    r_multi = _run_patch(
        "*** Begin Patch\n"
        "*** Update File: README.md\n@@\n-x\n+y\n"
        "*** Update File: GOALS.md\n@@\n-a\n+b\n"
        "*** End Patch\n"
    )
    assert r_multi.returncode == 2
    assert "GOALS.md is human-owned" in r_multi.stderr

    # Positive control 3: Move TO GOALS.md AND Move FROM GOALS.md -> BOTH BLOCKED!
    r_mv_to = _run_patch("*** Begin Patch\n*** Update File: draft.md\n*** Move to: GOALS.md\n@@\n-a\n+b\n*** End Patch\n")
    assert r_mv_to.returncode == 2
    r_mv_from = _run_patch("*** Begin Patch\n*** Update File: GOALS.md\n*** Move to: backup.md\n@@\n-a\n+b\n*** End Patch\n")
    assert r_mv_from.returncode == 2

    # Positive control 4: Delete File on GOALS.md -> BLOCKED!
    r_del = _run_patch("*** Begin Patch\n*** Delete File: GOALS.md\n*** End Patch\n")
    assert r_del.returncode == 2

    # Negative control: patch touching only normal files -> ALLOWED (exit 0)!
    r_ok = _run_patch("*** Begin Patch\n*** Add File: src/ok.py\n+x = 1\n*** End Patch\n")
    assert r_ok.returncode == 0
    assert r_ok.stderr == ""

    # Ground-truth invocation receipt preserves original tool_name='apply_patch' without leaking patch text
    receipt = json.loads(log.read_text().splitlines()[-1])
    assert receipt["pending_tool"]["tool_name"] == "apply_patch"
    assert receipt["pending_tool"]["tool_input_keys"] == ["command"]
    assert "x = 1" not in log.read_text()


def test_apply_patch_posttool_logs_every_mutated_file_to_session_touched_log(tmp_path: Path) -> None:
    sid = f"codex-ap-touch-{tmp_path.name}"
    touched = Path(f"/tmp/session-touched-{sid}.txt")
    hashes = Path(f"/tmp/session-touched-{sid}.hashes.txt")
    touched.unlink(missing_ok=True)
    hashes.unlink(missing_ok=True)
    try:
        (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
        (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
        (tmp_path / "moved_dst.py").write_text("m = 3\n", encoding="utf-8")
        patch = (
            "*** Begin Patch\n"
            "*** Add File: a.py\n+a = 1\n"
            "*** Update File: b.py\n@@\n-b = 1\n+b = 2\n"
            "*** Update File: moved_src.py\n*** Move to: moved_dst.py\n@@\n-m = 1\n+m = 3\n"
            "*** End Patch\n"
        )
        payload = json.dumps(
            {
                "session_id": sid,
                "cwd": str(tmp_path),
                "tool_name": "apply_patch",
                "tool_use_id": "call_ap_post",
                "tool_input": {"command": patch},
            }
        )
        hook_script = SHIM.parent / "posttool-session-touched-log.sh"
        res = run_shim(
            str(hook_script),
            "PostToolUse",
            payload,
            extra_env={"HOME": str(tmp_path), "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin"},
        )
        assert res.returncode == 0
        recorded = touched.read_text(encoding="utf-8").splitlines()
        assert recorded == ["a.py", "b.py", "moved_src.py", "moved_dst.py"]
        hash_lines = hashes.read_text(encoding="utf-8").splitlines()
        assert any(ln.startswith("a.py\t") for ln in hash_lines)
        assert any(ln.startswith("b.py\t") for ln in hash_lines)
        assert any(ln.startswith("moved_dst.py\t") for ln in hash_lines)
    finally:
        touched.unlink(missing_ok=True)
        hashes.unlink(missing_ok=True)


def test_apply_patch_pretool_triggers_circuit_breaker_tool_neglect_advisory(tmp_path: Path) -> None:
    repo = tmp_path / "arena"
    (repo / ".git").mkdir(parents=True)
    manifest = repo / "tools" / "canonical_tools.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "tools": [
                    {
                        "name": "referee",
                        "cmd": "uv run --project bots python3 -m arena_bots.referee",
                        "proof_globs": [str(tmp_path / "missing-proof.sqlite3")],
                        "max_age_hours": 48,
                    }
                ],
                "scratch_bypass_patterns": [r"\bplay_native_panel\b"],
            }
        ),
        encoding="utf-8",
    )
    patch = "*** Begin Patch\n*** Add File: scratch/my_grader.py\n+from arena_bots import play_native_panel\n*** End Patch\n"
    payload = json.dumps(
        {
            "session_id": "codex-neg-1",
            "cwd": str(repo),
            "tool_name": "apply_patch",
            "tool_use_id": "call_ap_neg",
            "tool_input": {"command": patch},
        }
    )
    breaker = SHIM.parent / "pretool-circuit-breaker.py"
    res = run_shim(
        f"{sys.executable} {breaker} --dialect claude",
        "PreToolUse",
        payload,
        extra_env={
            "HOME": str(tmp_path),
            "AGENT_STOP_DIR": str(tmp_path / "STOP"),
            "PRETOOL_BREAKER_STATE_DIR": str(tmp_path / "cb-state"),
            "TRANSCRIPT_TELEMETRY_DIR": str(tmp_path / "tel"),
        },
    )
    assert res.returncode == 0
    out = json.loads(res.stdout)
    assert "TOOL-NEGLECT ALARM:" in out["hookSpecificOutput"]["additionalContext"]
