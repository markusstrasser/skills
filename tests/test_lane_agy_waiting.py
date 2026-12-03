"""An agy turn that ends while the worker waits on a background command must not end the lane.

On 2026-12-02 ge-spans-2b's worker replied "Waiting for the targeted pytest run to complete before executing the new
test suite and full required gates." and agy ended the turn with SUCCESS: lane-agy returned 0, the lane showed done,
and no gate ran. Nothing wakes a headless worker when its background task finishes. lane-agy now continues such a
turn (exit 89 after WAITING_CONTINUES) and tells every worker up front that it runs headless.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys

LANE_AGY = pathlib.Path(__file__).resolve().parents[1] / "bin" / "lane-agy"
CONV = "509b085c-1d23-4c9c-bff4-66e64f9594c6"
WAITING_REPLY = ("Switched the reader onto htslib and wrote the tests. Waiting for the targeted pytest run to complete "
                 "before executing the new test suite and full required gates.")
FAKE = f"""#!{sys.executable}
import json, os, pathlib, sys
count = pathlib.Path(os.environ["FAKE_COUNT"])
n = int(count.read_text()) if count.exists() else 0
count.write_text(str(n + 1))
pathlib.Path(os.environ["FAKE_PROMPTS"]).open("a").write(json.dumps(sys.argv[sys.argv.index("-p") + 1]) + "\\n")
waiting = n < int(os.environ["FAKE_WAITS"])
print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                  "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "SUCCESS",
                  "response": {WAITING_REPLY!r} if waiting else os.environ.get("FAKE_DONE", "Report written; gates pass.")}}}}))
"""


def load(monkeypatch, tmp_path, waits):
    loader = importlib.machinery.SourceFileLoader("lane_agy_waiting", str(LANE_AGY))
    spec = importlib.util.spec_from_loader("lane_agy_waiting", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    fake = tmp_path / "fake-agy"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_COUNT", str(tmp_path / "count"))
    monkeypatch.setenv("FAKE_PROMPTS", str(tmp_path / "prompts"))
    monkeypatch.setenv("FAKE_WAITS", str(waits))
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module, "consumer_env", lambda: dict(os.environ))
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", [str(fake)]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    return module, tmp_path / "count", tmp_path / "prompts"


def prompts(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_waiting_reply_is_not_success(monkeypatch, tmp_path):
    module, _, _ = load(monkeypatch, tmp_path, waits=1)
    rc, _ = module.run_turn([str(tmp_path / "fake-agy")], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == module.WAITING


def test_a_report_that_mentions_waiting_early_still_ends(monkeypatch, tmp_path):
    module, _, _ = load(monkeypatch, tmp_path, waits=0)
    monkeypatch.setenv("FAKE_DONE", "Waiting for the suite cost 40 s. " + "All gates pass; the report is written. " * 12)
    rc, _ = module.run_turn([str(tmp_path / "fake-agy")], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == 0


def test_main_continues_until_the_worker_finishes(monkeypatch, tmp_path):
    module, count, sent = load(monkeypatch, tmp_path, waits=2)
    assert module.main("false", "task") == 0
    assert count.read_text() == "3"
    first, *later = prompts(sent)
    assert first.startswith(module.HEADLESS_NOTE) and first.endswith("task")
    assert all(prompt.startswith(module.WAITING_PROMPT) and prompt.endswith("task") for prompt in later)


def test_main_stops_after_repeated_waiting_turns(monkeypatch, tmp_path):
    module, count, _ = load(monkeypatch, tmp_path, waits=99)
    assert module.main("false", "task") == module.WAITING
    assert count.read_text() == str(module.WAITING_CONTINUES + 1)
