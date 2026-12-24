"""Negative controls for hooks_smoke.py — prove the detector fires on the
failure classes it claims to catch (a smoke gate that has never seen a true
positive is unverified)."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))


def run_smoke(settings: Path) -> tuple[list[dict], int]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "hooks_smoke.py"),
         "--settings-file", str(settings), "--project-only", "--json", "--timeout", "5"],
        capture_output=True, text=True, check=False,
    )
    return json.loads(proc.stdout), proc.returncode


def write_settings(tmp_path: Path, command: str, event: str = "Stop") -> Path:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(
        {"hooks": {event: [{"hooks": [{"type": "command", "command": command}]}]}}
    ))
    return settings


def test_default_smoke_covers_only_reviewed_projects_once(tmp_path, monkeypatch):
    import hooks_smoke as smoke

    monkeypatch.setattr(smoke, "HOME", tmp_path)
    files = []
    for name in ("hutter", "iq-sex-differences", "archived", "unreviewed"):
        folder = tmp_path / "Projects" / name / ".claude"
        folder.mkdir(parents=True)
        if name == "archived":
            (folder.parent / "ARCHIVED.md").write_text("Work moved elsewhere.\n")
        files.append(write_settings(folder, f"echo {name}"))
    hooks, _, _ = smoke.collect(None, True)
    assert sorted(h.command for h in hooks) == ["echo hutter", "echo iq-sex-differences"]
    issues = smoke.lint_settings(files, check_coverage=True)
    assert [(item.source, item.status) for item in issues] == [(str(files[-1]), "fail")]
    assert len(smoke.collect(["hutter", "hutter"], True)[0]) == 1


def test_disconnected_volume_only_degrades_bulk_checks(tmp_path, monkeypatch, capsys):
    import codex_hook_compat as compat
    import codex_parity_sync as sync
    import hooks_smoke as smoke

    projects = tmp_path / "Projects"
    monkeypatch.setattr(compat, "PROJECTS", projects)
    monkeypatch.setattr(sync, "PROJECTS", projects)
    monkeypatch.setattr(compat, "REPOS", ("intel", "personal"))
    monkeypatch.setattr(smoke, "HOME", tmp_path)
    monkeypatch.setattr(smoke, "SMOKE_REPOS", compat.REPOS)
    (projects / "personal" / ".claude").mkdir(parents=True)
    write_settings(projects / "personal" / ".claude", "true")
    (projects / "personal" / ".codex").mkdir(parents=True)
    write_settings(projects / "personal" / ".codex", "true").rename(
        projects / "personal" / ".codex" / "hooks.json"
    )
    link = projects / "intel"
    link.symlink_to(tmp_path / "Volumes" / "drive" / "intel")
    monkeypatch.setattr(compat, "VOLUMES", tmp_path / "Volumes")
    args = ["--project-only", "--json"]
    assert compat.main(args) == 0
    assert [r["status"] for r in json.loads(capsys.readouterr().out)] == ["degraded", "pass"]
    assert smoke.main(args) == 0
    rows = json.loads(capsys.readouterr().out)
    assert any(r["status"] == "degraded" and "intel" in r["source"] for r in rows)
    assert any(r["status"] == "pass" and r["command"] == "true" for r in rows)
    assert smoke.main([*args, "--repo", "intel"]) == 1
    assert compat.main([*args, "--repo", "intel"]) == 1
    assert sync.main(["--check", "--repo", "intel"]) == 1
    (tmp_path / "Volumes" / "drive").mkdir(parents=True)
    assert compat.main(args) == 1
    assert smoke.main(args) == 1
    link.unlink()
    assert compat.main(args) == 1
    assert smoke.main(args) == 1


def test_an_explicit_hooks_file_and_root_run_each_hook_once(tmp_path, monkeypatch, capsys):
    import codex_hook_compat as compat

    monkeypatch.setattr(compat, "REPOS", ("one", "two", "three"))
    monkeypatch.setattr(compat, "PROJECTS", tmp_path)
    hooks_file = tmp_path / "hooks.json"
    hooks_file.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "true"}, {"type": "command", "command": "true #2"}]}]}}))
    root = tmp_path / "checkout"
    for folder in (root, *(tmp_path / name for name in compat.REPOS)):
        folder.mkdir()

    def ran(*extra):
        assert compat.main(["--hooks-file", str(hooks_file), "--json", *extra]) == 0
        return [(r["repo"], r["command"]) for r in json.loads(capsys.readouterr().out)]

    assert ran("--project-root", str(root)) == [("checkout", "true"), ("checkout", "true #2")]
    assert [repo for repo, _ in ran("--project-root", str(root), "--repo", "two")] == ["two"] * 2
    assert len(ran()) == 2 * len(compat.REPOS)


def test_failopen_syntaxerror_detected(tmp_path):
    """The 2026-06-11 class: SyntaxError swallowed by a fail-open trap, exit 0."""
    hook = tmp_path / "dead.sh"
    hook.write_text(
        "#!/usr/bin/env bash\ntrap 'exit 0' ERR\n"
        "python3 -c 'def broken(:' \n"  # SyntaxError on stderr, but exit 0 via trap
        "exit 0\n"
    )
    hook.chmod(0o755)
    results, rc = run_smoke(write_settings(tmp_path, str(hook)))
    assert rc == 1
    assert results[0]["status"] == "fail"
    assert "SyntaxError" in results[0]["problem"]


def test_missing_script_detected(tmp_path):
    results, rc = run_smoke(write_settings(tmp_path, "/nonexistent/hook.sh"))
    assert rc == 1
    assert results[0]["status"] == "fail"


def test_missing_script_with_stop_in_its_path_is_not_a_block(tmp_path):
    import codex_hook_compat as compat

    missing = f"python3 {tmp_path}/stop-gone.py"
    blocking = tmp_path / "stop-block.py"
    blocking.write_text("import sys\nprint('BLOCK: no', file=sys.stderr)\nsys.exit(2)\n")
    shim = f"CODEX_HOOK_EVENT=Stop python3 {SCRIPTS / 'codex_hook_shim.py'} "
    for command, expected in ((missing, "fail"), (f"{shim}'{missing}'", "fail"),
                              (f"python3 {blocking}", "intentional_block")):
        ref = compat.HookRef("test", "Stop", "<all>", 0, command)
        assert compat.run_hook("test", tmp_path, ref, timeout=10).status == expected, command
        results, rc = run_smoke(write_settings(tmp_path, command))
        assert (results[0]["status"], rc) == (expected, int(expected == "fail")), command


def test_malformed_json_stdout_detected(tmp_path):
    hook = tmp_path / "badjson.sh"
    hook.write_text("#!/usr/bin/env bash\necho '{\"decision\": '\nexit 0\n")
    hook.chmod(0o755)
    results, rc = run_smoke(write_settings(tmp_path, str(hook)))
    assert rc == 1
    assert "not valid JSON" in results[0]["problem"]


def test_healthy_hook_passes(tmp_path):
    hook = tmp_path / "ok.sh"
    hook.write_text("#!/usr/bin/env bash\ncat > /dev/null\nexit 0\n")
    hook.chmod(0o755)
    results, rc = run_smoke(write_settings(tmp_path, str(hook)))
    assert rc == 0
    assert results[0]["status"] == "pass"


def test_intentional_block_not_failed(tmp_path):
    hook = tmp_path / "block.sh"
    hook.write_text("#!/usr/bin/env bash\necho 'BLOCK: smoke says no' >&2\nexit 2\n")
    hook.chmod(0o755)
    results, rc = run_smoke(write_settings(tmp_path, str(hook)))
    assert rc == 0
    assert results[0]["status"] == "intentional_block"


def test_updated_input_bad_keys_detected(tmp_path):
    """CC 2.1.300 denies invalid updatedInput: an invented key or a dropped required key fails."""
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {"cmd": "ls"}}}
    hook = tmp_path / "mut.sh"
    hook.write_text(f"#!/usr/bin/env bash\ncat >/dev/null\necho '{json.dumps(out)}'\n")
    hook.chmod(0o755)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {"PreToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": str(hook)}]}]}}))
    results, rc = run_smoke(settings)
    bad = [r for r in results if r["command"] == str(hook) and r["status"] == "fail"]
    assert rc == 1 and bad
    assert "unknown Bash keys ['cmd']" in bad[0]["problem"]
    assert "drops required Bash keys ['command']" in bad[0]["problem"]


def test_check_updated_input_accepts_valid_rewrite():
    from hooks_smoke import check_updated_input

    ok = json.dumps({"hookSpecificOutput": {"updatedInput": {"command": "ls", "timeout": 5}}})
    assert check_updated_input("Bash", ok) == (True, None)
    assert check_updated_input("Bash", "plain advisory") == (False, None)


def test_relative_script_lint():
    from hooks_smoke import relative_script

    # The two F10 commands as they stood on 2026-10-21.
    assert relative_script(
        "TOOL_NAME=\"$( jq -r '.tool_name // empty' )\" bash .claude/hooks/bio-constants-gate.sh"
    ) == ".claude/hooks/bio-constants-gate.sh"
    assert relative_script(".claude/hooks/knowledge/ruff-format.sh") == ".claude/hooks/knowledge/ruff-format.sh"
    assert relative_script("uv run python3 scripts/x.py") == "scripts/x.py"
    assert relative_script('bash "$CLAUDE_PROJECT_DIR"/.claude/hooks/x.sh') is None
    assert relative_script("~/Projects/skills/hooks/x.sh") is None
    assert relative_script("cd /Users/x/repo && python3 scripts/x.py") is None
    assert relative_script("BLOCK_MSG='regenerate via scripts/.' ~/hooks/x.sh") is None
    assert relative_script("jq -r .x | grep foo/bar") is None
    assert relative_script("/usr/bin/env python3 scripts/x.py") == "scripts/x.py"
    assert relative_script("python3 hook.py") == "hook.py"
    assert relative_script("bash hook.sh --flag") == "hook.sh"
    assert relative_script("python3 /abs/hook.py") is None
    # A shell string is a command line: its redirect is no script path, its script still counts.
    assert relative_script("/bin/sh -c 'rex __internal start 2>/dev/null || true'") is None
    assert relative_script("sh -c 'bash scripts/x.sh'") == "scripts/x.sh"
    assert relative_script("python3 -c 'print(1/2)'") is None


def test_interpreter_check_flags_old_python(monkeypatch):
    import hooks_smoke

    class Proc:
        returncode, stdout, stderr = 0, "3.9\n", ""

    monkeypatch.setattr(hooks_smoke.subprocess, "run", lambda *a, **k: Proc())
    assert hooks_smoke.interpreter_check().status == "fail"
    Proc.stdout = "3.14\n"
    assert hooks_smoke.interpreter_check().status == "pass"


def _run_parallel(settings: Path, jobs: str) -> tuple[list[dict], int]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "hooks_smoke.py"), "--settings-file", str(settings),
         "--project-only", "--json", "--timeout", "1", "--jobs", jobs],
        capture_output=True, text=True, check=False,
    )
    return json.loads(proc.stdout), proc.returncode


def test_timeout_that_clears_alone_is_load_timeout(tmp_path):
    """Slow only on its first run (a busy pool), fast alone: reported, not a gate failure."""
    marker = tmp_path / "ran-once"
    hook = tmp_path / "slow-once.sh"
    hook.write_text(f"#!/usr/bin/env bash\nif [ -f {marker} ]; then exit 0; fi\ntouch {marker}\nsleep 3\n")
    hook.chmod(0o755)
    results, rc = _run_parallel(write_settings(tmp_path, str(hook)), "2")
    row = next(r for r in results if r["command"] == str(hook))
    assert row["status"] == "load_timeout" and "alone it finished" in row["problem"]
    assert rc == 0


def test_hook_that_hangs_alone_still_fails(tmp_path):
    """Positive control: a hook that is slow every time must keep failing the gate."""
    hook = tmp_path / "always-slow.sh"
    hook.write_text("#!/usr/bin/env bash\nsleep 3\n")
    hook.chmod(0o755)
    results, rc = _run_parallel(write_settings(tmp_path, str(hook)), "2")
    row = next(r for r in results if r["command"] == str(hook))
    assert row["status"] == "fail" and row["returncode"] == 124
    assert rc == 1


def test_hooks_smoke_and_codex_compat_do_not_pollute_live_skill_triggers(tmp_path):
    """Hermetic check: running Skill hooks via hooks_smoke.py or codex_hook_compat.py
    must leave live $HOME/.claude/skill-triggers.jsonl size and mtime completely untouched.
    Positive control: a hook that hardcodes the real home path and leaks skill:'unknown'
    triggers hooks_smoke.py's live-telemetry guard and exits 1."""
    import os

    import codex_hook_compat as chc

    fake_live_home = tmp_path / "live-home"
    (fake_live_home / ".claude").mkdir(parents=True)
    live_log = fake_live_home / ".claude" / "skill-triggers.jsonl"
    live_log.write_text('{"skill":"real","session":"s1"}\n', encoding="utf-8")
    before_stat = (live_log.stat().st_size, live_log.stat().st_mtime_ns)

    # Hook using $HOME/.claude/skill-triggers.jsonl (exact pattern of pretool/posttool-skill-log.sh)
    skill_hook = tmp_path / "skill-log.sh"
    skill_hook.write_text(
        '#!/usr/bin/env bash\n'
        'cat >/dev/null\n'
        'echo \'{"skill":"unknown","session":"unknown"}\' >> "$HOME/.claude/skill-triggers.jsonl"\n',
        encoding="utf-8",
    )
    skill_hook.chmod(0o755)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "hooks": {
            "PreToolUse": [{"matcher": "Skill", "hooks": [{"type": "command", "command": str(skill_hook)}]}],
            "PostToolUse": [{"matcher": "Skill", "hooks": [{"type": "command", "command": str(skill_hook)}]}],
        }
    }))

    # 1. Negative control: hooks_smoke.py with sandboxed HOME leaves live skill-triggers.jsonl untouched.
    env = {**os.environ, "HOME": str(fake_live_home)}
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "hooks_smoke.py"),
         "--settings-file", str(settings), "--project-only", "--json", "--timeout", "5"],
        capture_output=True, text=True, env=env, check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (live_log.stat().st_size, live_log.stat().st_mtime_ns) == before_stat

    # 2. Negative control: codex_hook_compat.run_hook also sandboxes HOME and leaves live log untouched.
    old_home = chc.HOME
    try:
        chc.HOME = fake_live_home
        ref = chc.HookRef(source=str(settings), event="PreToolUse", matcher="Skill", index=0, command=str(skill_hook))
        res = chc.run_hook("agent-infra", tmp_path, ref, timeout=5.0)
        assert res.status == "pass", res
    finally:
        chc.HOME = old_home
    assert (live_log.stat().st_size, live_log.stat().st_mtime_ns) == before_stat

    # 3. Positive control: a rogue hook bypassing $HOME to write directly to live_log fails the guard.
    rogue_hook = tmp_path / "rogue-skill-log.sh"
    rogue_hook.write_text(
        f'#!/usr/bin/env bash\ncat >/dev/null\n'
        f'echo \'{{"skill":"unknown","session":"hooks-smoke"}}\' >> "{live_log}"\n',
        encoding="utf-8",
    )
    rogue_hook.chmod(0o755)
    rogue_settings = write_settings(tmp_path, str(rogue_hook), event="PreToolUse")
    proc_rogue = subprocess.run(
        [sys.executable, str(SCRIPTS / "hooks_smoke.py"),
         "--settings-file", str(rogue_settings), "--project-only", "--json", "--timeout", "5"],
        capture_output=True, text=True, env=env, check=False,
    )
    assert proc_rogue.returncode == 1
    rows = json.loads(proc_rogue.stdout)
    assert any(r["status"] == "fail" and "polluted live" in (r.get("problem") or "") for r in rows)


def test_g2_hooks_smoke_and_codex_compat_do_not_pollute_live_peer_registry(tmp_path):
    """Hermetic check: running session-state-refresh.py via hooks_smoke.py and
    codex_hook_compat.py must leave /tmp/session-state-refresh/peers/ unpolluted."""
    import os

    import codex_hook_compat as chc

    live_peers = Path("/tmp/session-state-refresh/peers")
    ssr = SCRIPTS / "session-state-refresh.py"
    shim = SCRIPTS / "codex_hook_shim.py"

    def _smoke_entries() -> set[str]:
        if not live_peers.is_dir():
            return set()
        found: set[str] = set()
        for p in live_peers.rglob("*.json"):
            if p.name in ("codex-ho.json", "hooks-sm.json"):
                found.add(str(p))
        for d in live_peers.iterdir():
            if d.is_dir() and (d.name.startswith("codex-hook-compat-") or d.name.startswith("hooks-smoke-")):
                found.add(str(d))
        return found

    before = _smoke_entries()

    # 1. hooks_smoke running session-state-refresh on SessionStart & UserPromptSubmit
    settings = tmp_path / "ssr-settings.json"
    settings.write_text(json.dumps({
        "hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": f"python3 {ssr}"}]}],
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": f"python3 {ssr}"}]}],
        }
    }))
    env = {**os.environ, "ANTIGRAVITY_CONVERSATION_ID": "fake-agy-parent-id"}
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "hooks_smoke.py"),
         "--settings-file", str(settings), "--project-only", "--json", "--timeout", "5"],
        capture_output=True, text=True, env=env, check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    # 2. codex_hook_compat running session-state-refresh via codex_hook_shim on PostCompact & UserPromptSubmit
    for event in ("SessionStart", "UserPromptSubmit", "PostCompact"):
        cmd = f"CODEX_HOOK_EVENT={event} python3 {shim} 'python3 {ssr}'"
        ref = chc.HookRef(source=str(settings), event=event, matcher="<all>", index=0, command=cmd)
        res = chc.run_hook("agent-infra", SCRIPTS.parent, ref, timeout=5.0)
        assert res.status == "pass", res

    after = _smoke_entries()
    assert after == before, f"Smoke leaked peer entries: {sorted(after - before)}"
