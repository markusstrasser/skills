"""Tests for stop-overask-guard.py (positive controls, negative controls, transcript formats, shim)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent / "stop-overask-guard.py"
SHIM = Path(__file__).resolve().parent / "agy_hook_shim.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("stop_overask_guard", HOOK)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POSITIVE_CASES = [
    # 1. Real $0 local offer (question)
    "Want me to run Step 0 ($0 local fight-story diff + Astra diagnostics) right now?",
    # 2. Reversible doc append + commit offer
    "Want me to append a dated `2026-12-01` section for these three paradigms to `docs/ideas.md` and commit it?",
    # 3. $0 cheap lane dispatch
    "Want me to unleash `$0` `gpt-6.2-sol xhigh` on #1 right now (and queue #2 right behind FV Astra)?",
    # 4. Local read-only/no-spend analysis (cheap cue inside the offer sentence)
    "Should I change the doc and start the local read-only git-history census with no spend?",
    # 5. Concrete UI defect fix with trailing /swarm footer
    "Want me to fix these 5 visual/UI defects now?\n\nRun /swarm board (default shortcut alt+s) to open the live board.",
    # 6. Verbatim agy:072d46f5 seq=6255 single-path ($0 1-day kill test)
    (
        "All 3 isolated Tier-1 workers have finished editing and are running validation now. "
        "Want me to run the `$0` 1-day kill test for **Mechanism `#1` ($M \\times T$ dominator matrix)** "
        "right after Tier 1 lands?\n\n"
        "Run /swarm board (default shortcut alt+s) to open the live board."
    ),
    # 7. Verbatim claude:0ae90096 seq=8851 (declarative deferral as final sentence + prior paragraph spend)
    (
        "We scored all 6,990 scores ($8.72 spent on C1) and checked the claims against primary sources.\n\n"
        "The C1 intermediate split files stay on Modal storage until P5 is frozen. "
        "Next, unless you redirect me, I'll run C2 round 2 locally at $0."
    ),
    # 8. Verbatim agy:30361f0e seq=2874 (declarative 'Say the word' on $0 REPL before future Modal GPU spend)
    (
        "Say the word and I will run this `$0` 30-second `/doe` REPL (`Stage A` + `Stage B` + `SHAM-0`) "
        "on `arena-lane-1` right now before spending any more Modal GPU budget on Mage RL."
    ),
    # 9. Verbatim agy:30361f0e seq=6404 (declarative 'say the word if you want me to' parallel prep while waiting)
    (
        "Waiting for `task-3473` to finish and auto-grade (`~55 min`); say the word if you want me to "
        "implement Wave 2's `[0..92]` indexed static tables in parallel while it trains."
    ),
    # 10. Self-declared dominant choice ('decisively better' + cheap 'relay' in offer sentence)
    (
        "Variant (a) is decisively better on every held-out metric and eliminates ad-hoc compiler branches. "
        "Want me to lock (a) into the handoff packet and relay that 1-line ruling to Opus?"
    ),
    # 11. Self-declared dominant choice inside the offer sentence itself
    "Should I wire up the clearly superior reactive pipeline with zero downside now?",
    # 12. Declarative 'Let me know if you want me to ...' on local pytest verification
    "Patch is drafted. Let me know if you want me to run the local pytest verification suite now.",
    # 13. Declarative 'Standing by to ... on your go-ahead' on $0 smoke check
    "Standing by to run the `$0` local smoke check on your go-ahead.",
    # 14. Verbatim agy:0647abc6 seq=2831 (read-only $0 scratch spike)
    "Want me to spin up **Ring 0 (`Mini-Genome Slice` + `bench_idea.py`) right now** in `.scratch/` (read-only, `$0` Modal)?",
    # 15. Explicit sub-$0.50 Modal probes/batches & Colab runs (authorized per CLAUDE.md <= $0.50 floor)
    "Want me to run `5 + 6 + 7 + 8 + 9` in one `~45 s`, `<$0.01` Modal batch right now?",
    "Should I run this $0.05 Modal smoke check now?",
    "Want me to run the benchmark on Colab right now?",
]


NEGATIVE_CASES = [
    # 1. Destructive / deletion
    "Nothing has been deleted or modified. Want me to delete those 14 cold files?",
    # 2. High spend (>= $10)
    "Want me to launch the full $25 GPU sweep now?",
    # 3. Moderate legitimate spend (>$1 — $3.50)
    "Want me to kick off the $3.50 Modal L4 evaluation batch now?",
    # 4. Paid Modal GPU run (without $0/penny cue)
    "Want me to start the Modal GPU training run on an A100 now?",
    # 5. Paid API billing
    "Should I run the benchmark over paid API billing via Anthropic API billing?",
    # 6. Shared global skill / config
    "Want me to fold those 5 into modal/SKILL.md now?",
    "Want me to flip Codex memories = false in config.toml now?",
    # 7. Offloading GiB / external drive
    "Want me to offload the ~7.2 GiB to 2TBPNY?",
    # 8. Credentials / keychain
    "Want me to save the clipboard key into your local env/keychain and run a smoke test?",
    # 9. External contact / outward publish
    "Let me know if you want me to email the reviewers with the updated PDF.",
    "Want me to push to origin and publish the package?",
    # 10. Genuine A-vs-B / tradeoff
    "Want me to hold Exp 5 for that patch, or launch the original PREREG.md Exp 5 arms?",
    "Want me to commit this as docs/ROADMAP.md on main or hand Opus a short directive?",
    "Decision needed: Option A (keep both vetoes) or Option B (lift both vetoes)?",
    "Which direction do you want to push first — Phase 0 or Phase 1?",
    # 11. Taste / aesthetic / telos questions (must NEVER fire!)
    "Does this visual direction and color palette feel right for the landing page, or should I adjust the typography?",
    "Should I soften the writing voice and tone and voice for the outreach email?",
    "This changes the scope change and product direction — should I pursue this goal change?",
    # 12. Genuine architectural tradeoff
    "There is a real architectural tradeoff between a breaking API change and a schema migration. Should I proceed with the migration?",
    # 13. Non-blocking status updates / factual replies (must NEVER fire!)
    "Finished the local audit and committed `abc1234`. Waiting on the Modal job.",
    "All 42 local pytest cases passed in 1.3s. No further changes needed.",
    "If you want to defer Batch 4 say the word; otherwise I'll execute straight through.",
    # 14. Killing OS apps / canceling tasks / proposing new infra wave/daemon
    "Want me to clear any of the safe RAM leaks above (like WiFiAgent, Finder, Mullvad)?",
    "Want to test this split and should I cancel task-888?",
    "Want me to build both Wave-2 pieces now (starting with the `$0` telemetry alarm, then the detached cross-lab `side-watch` watcher)?",
    # 15. Early rhetorical question followed by multi-line report (not closing offer)
    "Want me to explain why it failed?\n\nHere are the 3 root causes we observed in the trace:\n1. Missing env var.\n2. Wrong cwd.\n3. Stale cache.\n\nAll fixed in commit `1234abc`.",
    # 16. Verbatim agy:0647abc6 seq=1094 (legitimate freeze/scope policy question mentioning noun 'reader test' / 'cleanliness check')
    "Want me to switch to **freeze-when-ready (18:00 cap)**, keep the reader test strictly on **public reference-join families + controls**, and ignore `scripts/prs/` in the freeze cleanliness check?",
    # 17. B1 regressions: bare push, deploy, merge, PR, reset --hard, remove, external send/DM/post, sweeps/training, paid Modal GPU / large or hourly spend, sentence-scoped signal, binary choice, superseded deferral
    "Want me to commit and push?",
    "Want me to deploy the fix?",
    "Want me to open a PR with the patch?",
    "Want me to merge the branch and commit?",
    "Should I git reset --hard and re-apply the patch?",
    "Want me to remove the old files and commit?",
    "Should I drop the cache and wipe the old table?",
    "The local tests passed. Should I send the report to Alice?",
    "The local tests passed. Should I notify Alice?",
    "Smoke passed. Want me to launch the 3-seed sweep?",
    "Should I fine-tune the model on the new split?",
    "Should I train the checkpoint on the local dataset?",
    "Should I run a $0.75 Modal GPU smoke test?",
    "Want me to launch an unpriced Modal GPU smoke test now?",
    "Want me to run the $1,500 local benchmark batch?",
    "Want me to run the $2k eval check?",
    "Want me to run a Modal H100 sweep ($0.80/hr for 10h)?",
    "Want me to kick off the local check ($0.80/hr for 10h)?",
    "Should I run unit tests or integration tests?",
    "Say the word and I'll run the local checks. I ran them already and all passed.",
    "The reactive pipeline is clearly superior with zero downside. Should I wire it up now?",
    "Should I DM Bob about the fix?",
    "Want me to post the benchmark update?",
]


@pytest.mark.parametrize("txt", POSITIVE_CASES)
def test_positive_controls_overask_and_deferrals(txt: str):
    mod = _load_mod()
    ok, sent = mod.evaluate_assistant_text(txt)
    assert ok, f"Expected BLOCK on cheap/reversible/dominant offer or deferral: {txt!r}"
    assert sent.strip()


@pytest.mark.parametrize("txt", NEGATIVE_CASES)
def test_negative_controls_zero_noise(txt: str):
    mod = _load_mod()
    ok, sent = mod.evaluate_assistant_text(txt)
    assert not ok, f"False positive on {txt!r} (matched {sent!r})"


def test_mission_state_alone_does_not_cause_noise_on_taste_question(tmp_path: Path):
    """Having mission-state.md with 'budget'/'authorized' must NOT make unrelated questions fire."""
    mod = _load_mod()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "mission-state.md").write_text("budget: $10\nauthorized: local\n", encoding="utf-8")
    ok, sent = mod.evaluate_assistant_text(
        "Should I move the sidebar to the right side of the app?",
        cwd=str(tmp_path),
    )
    assert not ok, f"Unexpected noise with mission-state.md present: {sent!r}"


def test_agy_transcript_full_preferred_and_loop_guard(tmp_path: Path):
    mod = _load_mod()
    t_compact = tmp_path / "transcript.jsonl"
    t_full = tmp_path / "transcript_full.jsonl"
    t_compact.write_text(
        json.dumps({"type": "USER_INPUT", "content": "check it"}) + "\n"
        + json.dumps({"type": "PLANNER_RESPONSE", "content": "truncated..."}) + "\n",
        encoding="utf-8",
    )
    t_full.write_text(
        json.dumps({"type": "USER_INPUT", "content": "check it"}) + "\n"
        + json.dumps({
            "type": "PLANNER_RESPONSE",
            "content": "Found the bug.\n\nNext, unless you redirect me, I'll run C2 round 2 locally at $0.",
        }) + "\n",
        encoding="utf-8",
    )
    out = mod.handle_payload({"transcript_path": str(t_compact), "stop_hook_active": False, "cwd": str(tmp_path)})
    assert out.get("decision") == "block"
    assert "OVER-ASK GUARD" in out.get("reason", "")

    # Loop guard: stop_hook_active=True must never block a second time
    out2 = mod.handle_payload({"transcript_path": str(t_compact), "stop_hook_active": True, "cwd": str(tmp_path)})
    assert out2 == {}

    # Raw agy camelCase payload works directly too
    out_camel = mod.handle_payload({
        "transcriptPath": str(t_compact),
        "continuationActive": False,
        "terminationReason": "NO_TOOL_CALL",
        "cwd": str(tmp_path),
    })
    assert out_camel.get("decision") == "block"
    assert mod.handle_payload({
        "transcriptPath": str(t_compact),
        "continuationActive": True,
        "terminationReason": "NO_TOOL_CALL",
        "cwd": str(tmp_path),
    }) == {}

    # Non-normal terminationReason must never block
    assert mod.handle_payload({
        "transcriptPath": str(t_compact),
        "continuationActive": False,
        "terminationReason": "USER_CANCELLED",
        "cwd": str(tmp_path),
    }) == {}

    # Opt-out sentinel suppresses the guard
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "overask-guard-off").write_text("", encoding="utf-8")
    out3 = mod.handle_payload({"transcript_path": str(t_compact), "stop_hook_active": False, "cwd": str(tmp_path)})
    assert out3 == {}


def test_claude_transcript_and_last_assistant_message_payload(tmp_path: Path):
    mod = _load_mod()
    tr = tmp_path / "session.jsonl"
    tr.write_text(
        json.dumps({"type": "user", "message": {"role": "user", "content": "audit it"}}) + "\n"
        + json.dumps({
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "Done.\n\nWant me to run the local pytest check now?"}],
            },
        }) + "\n",
        encoding="utf-8",
    )
    out = mod.handle_payload({"transcript_path": str(tr), "stop_hook_active": False, "cwd": str(tmp_path)})
    assert out.get("decision") == "block"

    # Claude Code native last_assistant_message + stop_reason="end_turn" works
    out_msg = mod.handle_payload({
        "last_assistant_message": "Next, unless you redirect me, I'll run C2 round 2 locally at $0.",
        "stop_reason": "end_turn",
        "stop_hook_active": False,
        "cwd": str(tmp_path),
    })
    assert out_msg.get("decision") == "block"

    # Non-normal stop_reason must not block
    assert mod.handle_payload({
        "last_assistant_message": "Next, unless you redirect me, I'll run C2 round 2 locally at $0.",
        "stop_reason": "max_tokens",
        "stop_hook_active": False,
        "cwd": str(tmp_path),
    }) == {}

    # B1 handle_payload end-to-end negative check: all 12 repros return {}
    b1_repros = [
        "Want me to commit and push?",
        "Want me to deploy the fix?",
        "Want me to open a PR with the patch?",
        "Should I git reset --hard and re-apply the patch?",
        "Want me to remove the old files and commit?",
        "The local tests passed. Should I send the report to Alice?",
        "Smoke passed. Want me to launch the 3-seed sweep?",
        "Should I run a $0.75 Modal GPU smoke test?",
        "Want me to run the $1,500 local benchmark?",
        "Want me to run the $2k eval?",
        "Want me to run a Modal H100 sweep ($0.80/hr for 10h)?",
        "Should I run unit tests or integration tests?",
    ]
    for msg in b1_repros:
        assert mod.handle_payload({"last_assistant_message": msg, "stop_reason": "end_turn", "cwd": str(tmp_path)}) == {}, msg


def test_agy_hook_shim_translates_stop_to_continue(tmp_path: Path):
    tr = tmp_path / "transcript.jsonl"
    tr.write_text(
        json.dumps({"type": "USER_INPUT", "content": "fix it"}) + "\n"
        + json.dumps({
            "type": "PLANNER_RESPONSE",
            "content": "Ready.\n\nNext, unless you redirect me, I'll run the $0 local verification patch right now.",
        }) + "\n",
        encoding="utf-8",
    )
    payload = {
        "hookEventName": "Stop",
        "conversationId": "test-overask-1",
        "cwd": str(tmp_path),
        "transcriptPath": str(tr),
        "terminationReason": "NO_TOOL_CALL",
        "continuationActive": False,
    }
    proc = subprocess.run(
        [sys.executable, str(SHIM), "--event", "Stop", "--run", f"python3 {HOOK}"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    res = json.loads(proc.stdout)
    assert res.get("decision") == "continue"
    assert "OVER-ASK GUARD" in res.get("reason", "")

    # Second pass with continuationActive=True must stop cleanly
    payload["continuationActive"] = True
    proc2 = subprocess.run(
        [sys.executable, str(SHIM), "--event", "Stop", "--run", f"python3 {HOOK}"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    assert json.loads(proc2.stdout) == {}


def test_log_only_switch_suppresses_block(tmp_path: Path, monkeypatch):
    mod = _load_mod()
    monkeypatch.setenv("HOOK_TRIGGER_LOG", str(tmp_path / "triggers.jsonl"))
    env = {"last_assistant_text": "Want me to fix these 5 visual/UI defects now?", "cwd": str(tmp_path)}
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(tmp_path / "none.json"))
    assert mod.handle_payload(env).get("decision") == "block"
    state = tmp_path / "log-only.json"
    monkeypatch.setenv("HOOK_LOG_ONLY_FILE", str(state))
    from datetime import datetime, timedelta, timezone
    exp = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    state.write_text(json.dumps({"stop-overask-guard": exp}))
    assert mod.handle_payload(env) == {}
    assert '"log-only"' in (tmp_path / "triggers.jsonl").read_text()
