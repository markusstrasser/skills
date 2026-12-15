"""Positive, negative, and hermetic control tests for scripts/sync_global_rules.py."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

import sync_global_rules as sgr

SCRIPT = HOOKS_DIR / "sync_global_rules.py"


def _seed_fake_home(home: Path) -> sgr.SyncPaths:
    claude_dir = home / ".claude"
    rules_dir = claude_dir / "rules"
    rules_dir.mkdir(parents=True)

    claude_md = claude_dir / "CLAUDE.md"
    claude_md.write_text("# Global Core Rules\n\nPrimary evidence first.\n", encoding="utf-8")

    (rules_dir / "answer-format.md").write_text(
        "# Answer format\n\nLead with the outcome.\n", encoding="utf-8"
    )
    (rules_dir / "console-output.md").write_text(
        "---\npaths:\n  - \"**/*.py\"\n---\n\n# Console Output\n\nNo carriage returns.\n",
        encoding="utf-8",
    )
    (rules_dir / "llmx-routing.md").write_text(
        "# llmx Transport Routing\n\n- **GPT** defaults to `gpt-6.3-astra`.\n",
        encoding="utf-8",
    )
    (rules_dir / "ml-spend-and-playtest.md").write_text(
        "# ML Spend, Lever Order & Playtest Gate\n\n- Require `ml-diag-receipt/2`.\n",
        encoding="utf-8",
    )
    (rules_dir / "plan-review-gate.md").write_text(
        "---\npaths:\n  - \".claude/plans/**\"\n---\n\n# Plan Review Gate\n\n## When to review\n\nLocal probes first.\n",
        encoding="utf-8",
    )
    (rules_dir / "wakeup-cadence.md").write_text(
        "# Wakeup Cadence\n\n- Use `bgrun` or `lane run`.\n",
        encoding="utf-8",
    )
    (rules_dir / "research-tool-gotchas.md").write_text(
        "---\npaths:\n  - \"research/**\"\n---\n\n# Research Tool Gotchas\n\nCLAUDE_ONLY_SENTINEL.\n",
        encoding="utf-8",
    )

    # Seed pre-existing drifted agy plugin (missing version, stale model) + Codex symlink to CLAUDE.md.
    agy_plugin = home / ".gemini" / "config" / "plugins" / "claude-rules"
    (agy_plugin / "rules").mkdir(parents=True)
    (agy_plugin / "plugin.json").write_text(json.dumps({"name": "claude-rules"}), encoding="utf-8")
    (agy_plugin / "rules" / "AGENTS.md").write_text("stale gpt-6.2-astra\n", encoding="utf-8")

    codex_dir = home / ".codex"
    codex_dir.mkdir(parents=True)
    codex_agents = codex_dir / "AGENTS.md"
    codex_agents.symlink_to(claude_md)

    return sgr.SyncPaths.default(home=home)


def test_sync_replaces_drifted_files_and_preserves_claude_md_behind_symlink(tmp_path: Path) -> None:
    paths = _seed_fake_home(tmp_path)
    original_claude = paths.claude_md.read_bytes()
    original_inode = paths.claude_md.stat().st_ino

    # Positive control: --check before sync detects drift on all 3 targets and mutates nothing.
    before = sgr.sync_all(paths, check=True)
    assert all(not st.in_sync for st in before), before
    assert paths.codex_agents.is_symlink(), "--check must not modify symlink"

    # Run sync.
    synced = sgr.sync_all(paths, check=False)
    assert all(st.in_sync and st.action == "updated" for st in synced), synced

    # Symlink safety: ~/.codex/AGENTS.md is now a regular file, and ~/.claude/CLAUDE.md is bit-identical.
    assert not paths.codex_agents.is_symlink()
    assert paths.codex_agents.is_file()
    assert paths.claude_md.read_bytes() == original_claude
    assert paths.claude_md.stat().st_ino == original_inode

    # Content verification: both agy and Codex carry canonical rules and exclude Claude-only rules.
    agy_text = paths.agy_rules_md.read_text(encoding="utf-8")
    codex_text = paths.codex_agents.read_text(encoding="utf-8")
    for text in (agy_text, codex_text):
        assert "gpt-6.3-astra" in text
        assert "gpt-6.2-astra" not in text
        assert "ml-diag-receipt/2" in text
        assert "Wakeup Cadence" in text
        assert "CLAUDE_ONLY_SENTINEL" not in text
        assert "## Path-Scoped Rules (read on demand)" in text
        assert "`~/.claude/rules/console-output.md` (`**/*.py`)" in text
        assert "`~/.claude/rules/plan-review-gate.md` (`.claude/plans/**`)" in text
        # Path-scoped bodies are pointed to, NOT flattened unconditionally into Codex/agy.
        assert "No carriage returns." not in text
        assert "Local probes first." not in text
        assert "---\npaths:" not in text

    assert "Global Core Rules" in codex_text
    assert "Claude Project & Checkpoint Interop" in agy_text
    assert "Claude Project & Checkpoint Interop" not in codex_text

    # plugin.json now includes version for `agy plugin validate --strict`.
    manifest = json.loads(paths.agy_plugin_json.read_text(encoding="utf-8"))
    assert manifest["name"] == "claude-rules"
    assert manifest["version"] == sgr.PLUGIN_VERSION

    # Post-sync --check reports all targets in sync.
    after = sgr.sync_all(paths, check=True)
    assert all(st.in_sync and st.action == "in sync" for st in after), after


def test_negative_controls_drift_detection_and_size_caps(tmp_path: Path) -> None:
    paths = _seed_fake_home(tmp_path)
    sgr.sync_all(paths, check=False)

    # 1. Source rule edit -> --check flags drift without mutating targets.
    llmx = paths.claude_rules_dir / "llmx-routing.md"
    llmx.write_text("# llmx Transport Routing\n\n- **GPT** defaults to `gpt-6.4-astra`.\n", encoding="utf-8")
    st_drift = sgr.sync_all(paths, check=True)
    drifted_names = {st.name for st in st_drift if not st.in_sync}
    assert "agy:claude-rules/rules/AGENTS.md" in drifted_names
    assert "codex:~/.codex/AGENTS.md" in drifted_names
    assert "gpt-6.4-astra" not in paths.agy_rules_md.read_text(encoding="utf-8")
    sgr.sync_all(paths, check=False)

    # 2. Removing version from plugin.json -> --check catches it.
    paths.agy_plugin_json.write_text('{"name": "claude-rules"}\n', encoding="utf-8")
    st_manifest = sgr.sync_all(paths, check=True)
    assert any(st.name == "agy:claude-rules/plugin.json" and not st.in_sync for st in st_manifest)
    sgr.sync_all(paths, check=False)

    # 3. Replacing codex AGENTS.md with a symlink -> --check catches it.
    paths.codex_agents.unlink()
    paths.codex_agents.symlink_to(paths.claude_md)
    st_sym = sgr.sync_all(paths, check=True)
    assert any(st.name == "codex:~/.codex/AGENTS.md" and not st.in_sync for st in st_sym)

    # 4. Oversized rule exceeds agy 24 KB limit -> fail-loud ValueError.
    (paths.claude_rules_dir / "huge.md").write_text("# Huge\n\n" + ("x" * 25_000) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="24000-byte"):
        sgr.sync_all(paths, check=True)


def test_emit_agy_worker_context_positive_and_negative(tmp_path: Path) -> None:
    paths = _seed_fake_home(tmp_path)
    sgr.sync_all(paths, check=False)

    # Positive control: swarm worker (root conv != own conv) receives synced rules.
    worker_out = sgr.emit_agy_worker_context(
        env={
            "ANTIGRAVITY_CONVERSATION_ID": "worker-1111",
            "ANTIGRAVITY_ROOT_CONVERSATION_ID": "coord-0000",
        },
        agy_rules_md=paths.agy_rules_md,
    )
    hs = worker_out.get("hookSpecificOutput")
    assert isinstance(hs, dict)
    assert hs["hookEventName"] == "SessionStart"
    assert "gpt-6.3-astra" in hs["additionalContext"]
    assert "ml-diag-receipt/2" in hs["additionalContext"]

    # Negative control 1: top-level agy (no root conv id) emits {} (no duplication).
    assert (
        sgr.emit_agy_worker_context(
            env={"ANTIGRAVITY_CONVERSATION_ID": "coord-0000"},
            agy_rules_md=paths.agy_rules_md,
        )
        == {}
    )

    # Negative control 2: root conv == own conv emits {}.
    assert (
        sgr.emit_agy_worker_context(
            env={
                "ANTIGRAVITY_CONVERSATION_ID": "coord-0000",
                "ANTIGRAVITY_ROOT_CONVERSATION_ID": "coord-0000",
            },
            agy_rules_md=paths.agy_rules_md,
        )
        == {}
    )


def test_hermetic_cli_standalone_end_to_end(tmp_path: Path) -> None:
    _seed_fake_home(tmp_path)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path)}

    p_before = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_before.returncode == 1, p_before.stdout + p_before.stderr

    p_sync = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_sync.returncode == 0, p_sync.stdout + p_sync.stderr

    p_after = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_after.returncode == 0, p_after.stdout + p_after.stderr

    # Hermetic CLI invocation of --emit-agy-worker-context
    p_worker = subprocess.run(
        [sys.executable, str(SCRIPT), "--emit-agy-worker-context"],
        input="{}",
        capture_output=True,
        text=True,
        env={
            **env,
            "ANTIGRAVITY_CONVERSATION_ID": "w-1",
            "ANTIGRAVITY_ROOT_CONVERSATION_ID": "c-0",
        },
        check=False,
    )
    assert p_worker.returncode == 0, p_worker.stderr
    payload = json.loads(p_worker.stdout)
    assert "gpt-6.3-astra" in payload["hookSpecificOutput"]["additionalContext"]


def test_byte_cap_check_positive_and_negative_controls(tmp_path: Path) -> None:
    """--check enforces global instruction byte caps on CLAUDE.md, agy rules, and codex AGENTS.md."""
    paths = _seed_fake_home(tmp_path)
    sgr.sync_all(paths, check=False)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path)}

    # Positive control: small canonical set passes both check_byte_caps() and CLI --check.
    caps_ok = sgr.check_byte_caps(paths)
    assert len(caps_ok) == 4
    assert all(c.ok and c.over_by == 0 for c in caps_ok), caps_ok
    p_ok = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_ok.returncode == 0, p_ok.stdout + p_ok.stderr
    assert "budget claude:~/.claude/CLAUDE.md" in p_ok.stdout
    assert "budget claude:always-loaded" in p_ok.stdout
    assert "budget agy:claude-rules/rules/AGENTS.md" in p_ok.stdout
    assert "budget codex:~/.codex/AGENTS.md" in p_ok.stdout

    # Negative control 1: synced agy rules exceeds 16 KiB governance cap (still under 24 KB hard cap).
    bloat_rule = paths.claude_rules_dir / "bloat.md"
    bloat_rule.write_text("# Bloat\n\n" + ("a" * (sgr.AGY_RULES_CAP_BYTES + 200)) + "\n", encoding="utf-8")
    sgr.sync_all(paths, check=False)
    caps_agy_over = {c.name: c for c in sgr.check_byte_caps(paths)}
    assert not caps_agy_over["agy:claude-rules/rules/AGENTS.md"].ok
    assert caps_agy_over["agy:claude-rules/rules/AGENTS.md"].over_by > 0
    assert caps_agy_over["claude:~/.claude/CLAUDE.md"].ok
    p_agy_over = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_agy_over.returncode == 1, p_agy_over.stdout + p_agy_over.stderr
    assert "BYTE-CAP EXCEEDED" in p_agy_over.stderr
    assert "agy:claude-rules/rules/AGENTS.md" in p_agy_over.stderr
    assert "OVER (+" in p_agy_over.stdout
    bloat_rule.unlink()

    # Negative control 2: ~/.claude/CLAUDE.md exceeds 12 KiB governance cap.
    orig_claude = paths.claude_md.read_text(encoding="utf-8")
    paths.claude_md.write_text("# Global Core Rules\n\n" + ("b" * (sgr.CLAUDE_MD_MAX_BYTES + 100)) + "\n", encoding="utf-8")
    sgr.sync_all(paths, check=False)
    caps_claude_over = {c.name: c for c in sgr.check_byte_caps(paths)}
    assert not caps_claude_over["claude:~/.claude/CLAUDE.md"].ok
    p_claude_over = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_claude_over.returncode == 1, p_claude_over.stdout + p_claude_over.stderr
    assert "BYTE-CAP EXCEEDED" in p_claude_over.stderr
    assert "claude:~/.claude/CLAUDE.md" in p_claude_over.stderr

    # Negative control 3: combined ~/.codex/AGENTS.md exceeds 24 KiB governance cap while individual files fit.
    paths.claude_md.write_text("# Global Core Rules\n\n" + ("c" * 11_000) + "\n", encoding="utf-8")
    bloat_rule.write_text("# Bloat\n\n" + ("d" * 13_500) + "\n", encoding="utf-8")
    sgr.sync_all(paths, check=False)
    caps_codex_over = {c.name: c for c in sgr.check_byte_caps(paths)}
    assert caps_codex_over["claude:~/.claude/CLAUDE.md"].ok
    assert caps_codex_over["agy:claude-rules/rules/AGENTS.md"].ok
    assert not caps_codex_over["codex:~/.codex/AGENTS.md"].ok
    p_codex_over = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert p_codex_over.returncode == 1, p_codex_over.stdout + p_codex_over.stderr
    assert "BYTE-CAP EXCEEDED" in p_codex_over.stderr
    assert "codex:~/.codex/AGENTS.md" in p_codex_over.stderr
    bloat_rule.unlink()
    paths.claude_md.write_text(orig_claude, encoding="utf-8")
    sgr.sync_all(paths, check=False)
    assert (
        subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, env=env, check=False).returncode
        == 0
    )


def test_code_aware_html_comment_strip_and_global_always_cap(tmp_path: Path) -> None:
    paths = _seed_fake_home(tmp_path)
    paths.claude_md.write_text(
        "# Global Core Rules\n\n"
        "<!-- secret maintainer comment: strip me -->\n"
        "Keep inline `` `<!-- session: abc -->` `` intact.\n\n"
        "```md\n<!-- fenced comment stays -->\n```\n",
        encoding="utf-8",
    )
    (paths.claude_rules_dir / "answer-format.md").write_text(
        "# Answer format\n\n<!-- multi\nline\ncomment -->\nLead with the outcome.\n",
        encoding="utf-8",
    )
    sgr.sync_all(paths, check=False)
    agy_text = paths.agy_rules_md.read_text(encoding="utf-8")
    codex_text = paths.codex_agents.read_text(encoding="utf-8")

    # Generated headers & AGY_INTEROP_SECTION survive; source HTML comments stripped; code blocks survive.
    assert "GENERATED by skills/hooks/sync_global_rules.py" in agy_text
    assert "<!-- session: ... -->" in agy_text
    assert "multi\nline\ncomment" not in agy_text
    assert "secret maintainer comment" not in codex_text
    assert "<!-- session: abc -->" in codex_text
    assert "<!-- fenced comment stays -->" in codex_text

    # Stripped canonical bytes pass GLOBAL_ALWAYS_MAX_BYTES even when raw comments exceed cap.
    (paths.claude_rules_dir / "commented.md").write_text(
        "# Commented\n\n<!-- " + ("z" * 20_000) + " -->\nShort rule.\n",
        encoding="utf-8",
    )
    caps_commented = {c.name: c for c in sgr.check_byte_caps(paths)}
    assert caps_commented["claude:always-loaded"].ok
    (paths.claude_rules_dir / "commented.md").unlink()

    # Unstripped content exceeding GLOBAL_ALWAYS_MAX_BYTES warns on sync (rc 0) and fails --check (rc 1).
    (paths.claude_rules_dir / "over-always.md").write_text(
        "# Over\n\n" + ("w" * (sgr.GLOBAL_ALWAYS_MAX_BYTES + 200)) + "\n",
        encoding="utf-8",
    )
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path)}
    p_sync = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env, check=False)
    assert p_sync.returncode == 0, p_sync.stdout + p_sync.stderr
    assert "WARN: BYTE-CAP EXCEEDED" in p_sync.stderr
    p_chk = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env, check=False)
    assert p_chk.returncode == 1
    assert "claude:always-loaded" in p_chk.stderr
