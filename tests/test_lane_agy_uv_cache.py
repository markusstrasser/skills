"""An agy lane's uv must run inside Antigravity's terminal sandbox.

On 2026-12-02 every `uv run` in agy lanes failed with "Failed to initialize cache at ~/.cache/uv ...
Operation not permitted": bin/lane exports that cache, and the sandbox cannot write it. Workers then asked to run
the command unsandboxed, headless mode denied it, and ge-delivery-speed2 and ge-spans-2b ended with their gates
unrun. lane-agy now gives each real worker a cache inside its checkout, excluded from git, and runs uv offline.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

LANE_AGY = pathlib.Path(__file__).resolve().parents[1] / "bin" / "lane-agy"
CONV = "509b085c-1d23-4c9c-bff4-66e64f9594c6"
FAKE = f"""#!{sys.executable}
import json, os, pathlib
pathlib.Path(os.environ["FAKE_ENV"]).write_text(json.dumps({{k: os.environ.get(k) for k in ("UV_CACHE_DIR", "UV_OFFLINE")}}))
print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                  "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "SUCCESS",
                  "response": "Report written; gates pass."}}}}))
"""


def run_main(monkeypatch, tmp_path, worker):
    loader = importlib.machinery.SourceFileLoader("lane_agy_uv", str(LANE_AGY))
    spec = importlib.util.spec_from_loader("lane_agy_uv", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    fake = tmp_path / "fake-agy"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.chdir(checkout)
    monkeypatch.setenv("FAKE_ENV", str(tmp_path / "env.json"))
    monkeypatch.setenv("UV_CACHE_DIR", str(pathlib.Path.home() / ".cache" / "uv"))  # what bin/lane exports
    monkeypatch.delenv("UV_OFFLINE", raising=False)
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon"}.items():
        monkeypatch.setenv(key, value)
    if worker:
        monkeypatch.setenv("LANE_WORKER", "1")
    else:
        monkeypatch.delenv("LANE_WORKER", raising=False)
    monkeypatch.setattr(module, "consumer_env", lambda: dict(os.environ))
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", [str(fake)]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    assert module.main("false", "task") == 0
    return module, checkout, json.loads((tmp_path / "env.json").read_text())


def test_a_worker_gets_a_writable_offline_cache_inside_its_checkout(monkeypatch, tmp_path):
    module, checkout, seen = run_main(monkeypatch, tmp_path, worker=True)
    cache = checkout / module.UV_CACHE_NAME
    assert seen == {"UV_CACHE_DIR": str(cache), "UV_OFFLINE": "1"} and cache.is_dir()
    module.sandbox_uv_cache(checkout)  # a resumed lane must not add the entry twice
    exclude = (checkout / ".git" / "info" / "exclude").read_text().splitlines()
    assert exclude.count(f"/{module.UV_CACHE_NAME}/") == 1
    status = subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True, check=True)
    assert status.stdout == ""


def test_outside_a_lane_the_environment_is_left_alone(monkeypatch, tmp_path):
    _, checkout, seen = run_main(monkeypatch, tmp_path, worker=False)
    assert seen == {"UV_CACHE_DIR": str(pathlib.Path.home() / ".cache" / "uv"), "UV_OFFLINE": None}
    assert not (checkout / ".lane-agy-uv-cache").exists()
