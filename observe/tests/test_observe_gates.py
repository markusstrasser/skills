"""Tests for observe_gates_lib — mechanical promotion R/P."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import observe_gates_lib as og  # noqa: E402


def test_recurrence_uses_distinct_manifest_sessions_only(tmp_path):
    first = "01a28202-1111-2222-3333-111111111111"
    second = "01a28202-4444-5555-6666-222222222222"
    ids = tmp_path / "codex.md"
    ids.write_text(
        "## VALID SESSION IDS (Codex) — Use ONLY these. Never fabricate IDs.\n"
        "| Prefix | Full UUID | Source |\n|--------|-----------|--------|\n"
        f"| 01a28202 | {first} | codex |\n| 01a28202 | {second} | codex |\n"
        "\n## Session 01a28202...\nSession: aa998877\n"
        "| deadbeef | deadbeef-1111-2222-3333-111111111111 | codex |\n"
    )
    manifest = og.manifest_session_ids(ids)
    assert manifest == {first, second}

    def check(sessions, known=manifest):
        return og.verdict_for_candidate(
            {"sessions": sessions, "recurrence": 99, "checkable": True},
            manifest=known, log_text="", digest_text="", promotions_allowed=True,
        )

    assert check(["codex:" + first, "codex:" + second]).verdict == "promote"
    assert check(["01a28202", "eeeeffff"], {first, "eeeeffff"}).verdict == "promote"
    for sessions in ([first], [first, "codex:" + first], [first, "01a28202"],
                     [first, "aa998877"], [first, "01a28202-fake"], [first, ""]):
        v = check(sessions)
        assert v.verdict == "needs_evidence"
        assert v.lifecycle == "suppress"
    assert check([first, second], set()).verdict == "needs_evidence"


class ObserveGatesTest(unittest.TestCase):
    def test_recurrence_gate_fails_single_session(self) -> None:
        v = og.verdict_for_candidate(
            {
                "candidate_id": "c1",
                "sessions": ["abcd1234"],
                "recurrence": 1,
                "checkable": True,
                "summary": "novel hook for widget parser",
            },
            manifest={"abcd1234"},
            log_text="",
            digest_text="",
            promotions_allowed=True,
        )
        self.assertEqual(v.gates["recurrence"], "fail")
        self.assertIn(v.verdict, ("needs_evidence", "suppress"))

    def test_promote_when_gates_pass(self) -> None:
        v = og.verdict_for_candidate(
            {
                "candidate_id": "c2",
                "sessions": ["abcd1234", "efgh5678"],
                "recurrence": 3,
                "checkable": True,
                "summary": "novel zzyxquatch parser failure",
                "dedupe_status": "novel",
            },
            manifest={"abcd1234", "efgh5678"},
            log_text="",
            digest_text="",
            promotions_allowed=True,
        )
        self.assertEqual(v.verdict, "promote")

    def test_existing_coverage_routes_to_obs(self) -> None:
        v = og.verdict_for_candidate(
            {
                "candidate_id": "c3",
                "sessions": ["abcd1234", "efgh5678"],
                "recurrence": 3,
                "checkable": True,
                "summary": "bare python3 duckdb crash",
                "existing_coverage_match": "pretool-uv-python-guard",
            },
            manifest={"abcd1234", "efgh5678"},
            log_text="pretool-uv-python-guard already ships",
            digest_text="",
            promotions_allowed=True,
        )
        self.assertEqual(v.verdict, "obs")
        self.assertEqual(v.lifecycle, "modify")

    def test_lifecycle_add_on_promote(self) -> None:
        v = og.verdict_for_candidate(
            {
                "candidate_id": "c5",
                "sessions": ["abcd1234", "efgh5678"],
                "recurrence": 3,
                "checkable": True,
                "summary": "novel zzyxquatch parser failure",
            },
            manifest={"abcd1234", "efgh5678"},
            log_text="",
            digest_text="",
            promotions_allowed=True,
        )
        self.assertEqual(v.verdict, "promote")
        self.assertEqual(v.lifecycle, "add")

    def test_indexer_blocks_agentlogs_mode(self) -> None:
        v = og.verdict_for_candidate(
            {
                "candidate_id": "c4",
                "mode": "failures",
                "sessions": ["abcd1234", "efgh5678"],
                "recurrence": 3,
                "checkable": True,
                "summary": "missing-module duckdb",
            },
            manifest={"abcd1234", "efgh5678"},
            log_text="",
            digest_text="",
            promotions_allowed=False,
        )
        self.assertEqual(v.gates["indexer_health"], "fail")

    def test_saturation_detects_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            observe_base = root / "artifacts" / "observe"
            prior = observe_base / "prior-run"
            prior.mkdir(parents=True)
            cur = observe_base / "current-run"
            cur.mkdir(parents=True)
            row = {
                "candidate_id": "same-id",
                "summary": "bare python3 duckdb module crash repeated",
            }
            (prior / "candidates.jsonl").write_text(json.dumps(row) + "\n")
            (cur / "candidates.jsonl").write_text(json.dumps(row) + "\n")
            import observe_gates_lib as og_mod

            orig = og_mod.project_root
            og_mod.project_root = lambda: root  # type: ignore
            try:
                sat = og_mod.saturation_check(cur, lookback_runs=3)
            finally:
                og_mod.project_root = orig  # type: ignore
            self.assertTrue(sat["saturated"])
            self.assertGreater(sat["id_overlap"], 0.5)

    def test_scan_tool_failures_invoker_classifier(self) -> None:
        import scan_tool_failures as stf

        self.assertEqual(stf.invoker_kind('{"command":"launchctl list"}', "claude"), "harness")
        self.assertEqual(stf.invoker_kind('{"command":"launchctl list"}', "agy"), "harness")
        self.assertEqual(stf.invoker_kind('{"command":"python3 foo.py"}', "claude"), "interactive_agent")
        self.assertEqual(stf.invoker_kind('{"command":"python3 foo.py"}', "codex"), "interactive_agent")
        self.assertEqual(stf.invoker_kind('{"command":"python3 foo.py"}', "agy"), "interactive_agent")
        self.assertEqual(stf.invoker_kind('{"command":"python3 foo.py"}', "cursor"), "unknown")
        self.assertEqual(stf.invoker_kind('{"command":"python3 foo.py"}', None), "unknown")


if __name__ == "__main__":
    unittest.main()
