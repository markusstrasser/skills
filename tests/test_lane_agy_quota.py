"""A 429 that agy marks retryable must not end an agy lane as an exhausted quota.

On 2026-12-02 two genome-engine lanes (ge-delivery-speed2, ge-spans-2b) ended with exit 86 on
"RESOURCE_EXHAUSTED (code 429): Individual quota reached ... Resets in 123h", which agy's AGY_ERROR
JSON marked "retryable": true. A Neon xhigh probe on the same account answered at once, and
ge-spans-2b resumed and kept working two minutes later. lane-agy now retries such a 429 as capacity
(exit 85 after its wait budget) and keeps exit 86 for a quota error agy does not mark retryable.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
import types

import pytest

LANE_AGY = pathlib.Path(__file__).resolve().parents[1] / "bin" / "lane-agy"
CONV = "509b085c-1d23-4c9c-bff4-66e64f9594c6"
SHORT = ("RESOURCE_EXHAUSTED (code 429): Individual quota reached. Please upgrade your subscription "
         "to increase your limits. Resets in 123h9m3s.")
FAKE = f"""#!{sys.executable}
import json, os
retryable = os.environ["FAKE_RETRYABLE"] == "1"
print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                  "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
print("error: Individual quota reached. Please upgrade your subscription to increase your limits. "
      "Resets in 123h9m3s. (response may be truncated)")
print("AGY_ERROR: " + json.dumps({{"short_error": {SHORT!r}, "status": "RESOURCE_EXHAUSTED", "error_code": 429,
                                   "code_kind": "http", "retryable": retryable, "error_id": "x-1"}}))
print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "ERROR", "response": "",
                  "error": "Individual quota reached. Please upgrade your subscription to increase your limits."}}}}))
raise SystemExit(1)
"""


def load(monkeypatch, tmp_path, retryable):
    loader = importlib.machinery.SourceFileLoader("lane_agy_quota", str(LANE_AGY))
    spec = importlib.util.spec_from_loader("lane_agy_quota", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    fake = tmp_path / "fake-agy"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_RETRYABLE", "1" if retryable else "0")
    monkeypatch.setattr(module, "consumer_env", lambda: dict(os.environ))
    return module, fake


@pytest.mark.parametrize(("retryable", "expected"), [(True, 85), (False, 86)], ids=["retryable", "final"])
def test_quota_429_is_capacity_only_when_agy_marks_it_retryable(monkeypatch, tmp_path, retryable, expected):
    module, fake = load(monkeypatch, tmp_path, retryable)
    rc, conversation = module.run_turn([str(fake)], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == expected
    assert conversation == CONV


def test_capacity_budget_counts_waiting_and_not_work(monkeypatch, tmp_path):
    # Two capacity errors 25 minutes of work apart used to end the lane after a single 5 s wait.
    module, fake = load(monkeypatch, tmp_path, retryable=True)
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon", "LANE_AGY_CAPACITY_WAIT_S": "40"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", [str(fake)]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    clock, sleeps = iter(range(0, 10**6, 1500)), []
    monkeypatch.setattr(module, "time", types.SimpleNamespace(monotonic=lambda: next(clock), sleep=sleeps.append))
    assert module.main("false", "task") == 85
    assert sleeps == [5, 10, 20]
