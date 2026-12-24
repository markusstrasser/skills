"""An agy lane in a linked worktree of a virtual uv project runs on the main checkout's venv.

On 2026-12-02 agy lanes could not run `just test`: bin/lane gives their workers no UV_PROJECT_ENVIRONMENT (Claude
sessions get it from hooks/pretool-uv-worktree-venv-guard.py), so `uv run` tried to build a fresh .venv offline from
an empty cache, and ge-spans-2b ran main's .venv/bin/python by hand to get its gates through.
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
VIRTUAL = '[project]\nname = "x"\nversion = "0"\n'
PACKAGED = VIRTUAL + '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
FAKE = f"""#!{sys.executable}
import json, os, pathlib
pathlib.Path(os.environ["FAKE_ENV"]).write_text(json.dumps({{k: os.environ.get(k) for k in ("UV_PROJECT_ENVIRONMENT", "UV_NO_SYNC")}}))
print(json.dumps({{"event": "init", "conversation_id": "{CONV}",
                  "init": {{"model": "gemini-4-neon-xhigh", "permission_mode": "proceed-in-sandbox"}}}}))
print(json.dumps({{"event": "result", "result": {{"conversation_id": "{CONV}", "status": "SUCCESS",
                  "response": "Report written; gates pass."}}}}))
"""


def load():
    loader = importlib.machinery.SourceFileLoader("lane_agy_shared_venv", str(LANE_AGY))
    spec = importlib.util.spec_from_loader("lane_agy_shared_venv", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def repo_with_worktree(root, pyproject):
    main = root / "main"
    main.mkdir(parents=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-C", str(main)]
    subprocess.run(["git", "init", "-q", str(main)], check=True)
    (main / "pyproject.toml").write_text(pyproject)
    subprocess.run([*git, "add", "pyproject.toml"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    worktree = root / "lane"
    subprocess.run([*git, "worktree", "add", "-q", "--detach", str(worktree)], check=True)
    python = main / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    return main.resolve(), worktree


def test_a_worktree_of_a_virtual_project_uses_the_main_venv_without_sync(tmp_path):
    main, worktree = repo_with_worktree(tmp_path, VIRTUAL)
    assert load().shared_project_env(worktree) == {"UV_PROJECT_ENVIRONMENT": str(main / ".venv"), "UV_NO_SYNC": "1"}


def test_a_packaged_project_a_worktree_with_its_own_venv_and_main_itself_keep_their_own(tmp_path):
    module = load()
    _, packaged = repo_with_worktree(tmp_path / "packaged", PACKAGED)
    main, own = repo_with_worktree(tmp_path / "own", VIRTUAL)
    (own / ".venv").mkdir()
    assert module.shared_project_env(packaged) == {}
    assert module.shared_project_env(own) == {}
    assert module.shared_project_env(main) == {}


def test_a_worker_in_such_a_worktree_hands_the_main_venv_to_agy(monkeypatch, tmp_path):
    main, worktree = repo_with_worktree(tmp_path, VIRTUAL)
    module = load()
    fake = tmp_path / "fake-agy"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.chdir(worktree)
    monkeypatch.setenv("FAKE_ENV", str(tmp_path / "env.json"))
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.delenv("UV_NO_SYNC", raising=False)
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon", "LANE_WORKER": "1"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module, "consumer_env", lambda: dict(os.environ))
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", [str(fake)]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    assert module.main("false", "task") == 0
    seen = json.loads((tmp_path / "env.json").read_text())
    assert seen == {"UV_PROJECT_ENVIRONMENT": str(main / ".venv"), "UV_NO_SYNC": "1"}


def test_a_worktree_with_other_dependencies_says_its_gates_run_on_main_packages(monkeypatch, tmp_path, capsys):
    main, worktree = repo_with_worktree(tmp_path, VIRTUAL)
    module = load()
    monkeypatch.chdir(worktree)
    for key, value in {"LANE_HOME": str(tmp_path), "LANE_NAME": "t", "LANE_AGY_EFFORT": "xhigh",
                       "LANE_AGY_MODEL": "neon", "LANE_WORKER": "1"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module, "worker_command", lambda model, effort: ("gemini-4-neon-xhigh", ["unused"]))
    monkeypatch.setattr(module, "check_selection", lambda *args: None)
    prompts = []
    monkeypatch.setattr(module, "run_turn", lambda command, variant, prompt, *rest: (prompts.append(prompt), (0, CONV))[1])

    def run():
        for key in ("UV_PROJECT_ENVIRONMENT", "UV_NO_SYNC", "UV_CACHE_DIR", "UV_OFFLINE"):
            monkeypatch.setenv(key, "")
            monkeypatch.delenv(key)
        assert module.main("false", "task") == 0
        assert os.environ["UV_PROJECT_ENVIRONMENT"] == str(main / ".venv")
        return capsys.readouterr().out, prompts.pop()

    log, prompt = run()
    assert "[DEGRADED]" not in log and "main's packages" not in prompt
    (worktree / "uv.lock").write_text("version = 2\n")
    log, prompt = run()
    assert "[DEGRADED] dependency files differ from the main checkout (uv.lock)" in log
    assert "dependency files (uv.lock) differ" in prompt and prompt.endswith("task")
