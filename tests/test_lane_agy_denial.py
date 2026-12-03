"""A headless permission denial must not make an agy lane look finished.

On 2026-12-01 an agy lane ran a networked command, Antigravity's headless mode auto-denied it,
and agy ended the turn with SUCCESS and an empty response; lane-agy returned 0 and the lane showed
DONE with no output. lane-agy now reports exit 87 for that turn and continues the conversation.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys

LANE_AGY = pathlib.Path(__file__).resolve().parents[1] / "bin" / "lane-agy"
CONV = "509b085c-1d23-4c9c-bff4-66e64f9594c6"
FAKE = f"""#!{sys.executable}
import json, os, pathlib
count = pathlib.Path(os.environ["FAKE_COUNT"])
n = int(count.read_text()) if count.exists() else 0
count.write_text(str(n + 1))
deny = n < int(os.environ["FAKE_DENIALS"])
lost = n < int(os.environ.get("FAKE_LOST", "0"))
if lost:
    print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                      "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
    print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "ERROR", "response": "",
                      "error": "NOT_FOUND (code 404): Requested entity was not found."}}}}))
    raise SystemExit(1)
print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                  "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "SUCCESS",
                  "response": os.environ.get("FAKE_DENY_TEXT", "") if deny else "report written",
                  "denied_actions": [{{"action": "command"}}] if deny else []}}}}))
"""


def load(monkeypatch, tmp_path, denials):
    loader = importlib.machinery.SourceFileLoader("lane_agy", str(LANE_AGY))
    spec = importlib.util.spec_from_loader("lane_agy", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    fake = tmp_path / "fake-agy"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_COUNT", str(tmp_path / "count"))
    monkeypatch.setenv("FAKE_DENIALS", str(denials))
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module, "consumer_env", lambda: dict(os.environ))
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", [str(fake)]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    return module, tmp_path / "count"


def test_denied_turn_is_not_success(monkeypatch, tmp_path):
    module, _ = load(monkeypatch, tmp_path, denials=1)
    rc, _ = module.run_turn([str(tmp_path / "fake-agy")], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == module.DENIED


def test_a_denial_cuts_the_turn_even_after_progress_text(monkeypatch, tmp_path):
    # agy joins a turn's progress replies, so a turn cut by a denial can end on text such as
    # "running all slow tests in test_scale.py now." (ge-delivery-speed2, 2026-12-02).
    module, _ = load(monkeypatch, tmp_path, denials=1)
    monkeypatch.setenv("FAKE_DENY_TEXT", "Updated the plant; running all slow tests in test_scale.py now.")
    rc, _ = module.run_turn([str(tmp_path / "fake-agy")], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == module.DENIED


def test_clean_turn_still_succeeds(monkeypatch, tmp_path):
    module, _ = load(monkeypatch, tmp_path, denials=0)
    rc, _ = module.run_turn([str(tmp_path / "fake-agy")], "gemini-4-neon-xhigh", "p", "", tmp_path / "s")
    assert rc == 0


def test_main_continues_after_denials(monkeypatch, tmp_path):
    module, count = load(monkeypatch, tmp_path, denials=2)
    assert module.main("false", "task") == 0
    assert count.read_text() == "3"


def test_main_stops_after_repeated_denials(monkeypatch, tmp_path):
    module, count = load(monkeypatch, tmp_path, denials=9)
    assert module.main("false", "task") == module.DENIED
    assert count.read_text() == str(module.DENIAL_CONTINUES + 1)


def test_main_continues_after_backend_not_found(monkeypatch, tmp_path):
    module, count = load(monkeypatch, tmp_path, denials=0)
    monkeypatch.setenv("FAKE_LOST", "2")
    assert module.main("false", "task") == 0
    assert count.read_text() == "3"
