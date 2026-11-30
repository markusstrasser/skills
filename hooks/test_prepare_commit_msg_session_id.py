"""Regression tests for race-safe commit provenance across Claude, Codex and agy."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "prepare-commit-msg-session-id.sh"


class PrepareCommitMessageSessionIdTest(unittest.TestCase):
    def run_hook(
        self,
        *,
        claude_id: str | None,
        codex_id: str | None,
        shared_id: str,
        claude_code_id: str | None = None,
        agy_id: str | None = None,
    ) -> str:
        with tempfile.TemporaryDirectory(prefix="session-trailer-") as raw:
            root = Path(raw)
            (root / ".claude").mkdir()
            (root / ".claude" / "current-session-id").write_text(shared_id)
            message = root / "COMMIT_EDITMSG"
            message.write_text("[test] Exercise trailer\n")
            env = os.environ.copy()
            # A test run from inside an agent session inherits real ids; clear them all.
            for name in (
                "CLAUDE_SESSION_ID",
                "CLAUDE_CODE_SESSION_ID",
                "CODEX_THREAD_ID",
                "ANTIGRAVITY_CONVERSATION_ID",
            ):
                env.pop(name, None)
            # The global pointer file must not leak in either.
            env["HOME"] = str(root)
            if claude_id is not None:
                env["CLAUDE_SESSION_ID"] = claude_id
            if claude_code_id is not None:
                env["CLAUDE_CODE_SESSION_ID"] = claude_code_id
            if codex_id is not None:
                env["CODEX_THREAD_ID"] = codex_id
            if agy_id is not None:
                env["ANTIGRAVITY_CONVERSATION_ID"] = agy_id
            subprocess.run(
                ["bash", str(SCRIPT), str(message), "message"],
                cwd=root,
                env=env,
                check=True,
            )
            return message.read_text()

    def test_codex_thread_beats_shared_peer_file(self) -> None:
        message = self.run_hook(claude_id=None, codex_id="codex-own", shared_id="peer")
        self.assertTrue(message.endswith("Session-ID: codex-own\n"))
        self.assertNotIn("Session-ID: peer", message)

    def test_claude_session_precedes_codex_thread(self) -> None:
        message = self.run_hook(
            claude_id="claude-own", codex_id="codex-own", shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: claude-own\n"))

    def test_agy_conversation_beats_shared_peer_file(self) -> None:
        """An agy shell has only ANTIGRAVITY_CONVERSATION_ID. Before this fix it fell
        through to the shared file and stamped the peer that started last (genomics
        f4d27cb909 carried a Claude review session's id)."""
        message = self.run_hook(
            claude_id=None, codex_id=None, agy_id="agy-own", shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: agy-own\n"))
        self.assertNotIn("Session-ID: peer", message)

    def test_codex_thread_precedes_agy_conversation(self) -> None:
        message = self.run_hook(
            claude_id=None, codex_id="codex-own", agy_id="agy-own", shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: codex-own\n"))

    def test_no_process_identity_adds_no_trailer(self) -> None:
        """The shared pointer names whoever started last, so it never stamps a commit."""
        message = self.run_hook(claude_id=None, codex_id=None, shared_id="peer")
        self.assertNotIn("Session-ID:", message)

    def test_hook_process_claude_code_id_beats_shared_peer_file(self) -> None:
        """A Claude hook process (e.g. a Stop-hook auto-checkpoint commit) has only
        CLAUDE_CODE_SESSION_ID; it must stamp that, not whatever a peer last wrote."""
        message = self.run_hook(
            claude_id=None, claude_code_id="hook-own", codex_id=None, shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: hook-own\n"))
        self.assertNotIn("Session-ID: peer", message)

    def test_claude_session_precedes_claude_code_session(self) -> None:
        message = self.run_hook(
            claude_id="shell-own", claude_code_id="hook-own", codex_id="codex-own", shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: shell-own\n"))

    def test_claude_code_session_precedes_codex_thread(self) -> None:
        message = self.run_hook(
            claude_id=None, claude_code_id="hook-own", codex_id="codex-own", shared_id="peer"
        )
        self.assertTrue(message.endswith("Session-ID: hook-own\n"))


if __name__ == "__main__":
    unittest.main()
