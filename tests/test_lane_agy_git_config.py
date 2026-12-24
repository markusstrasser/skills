"""An agy worker gets a git config it is allowed to read.

Agent shells export GIT_CONFIG_GLOBAL=~/.claude/agent-env.gitconfig and lane-agy denies its workers ~/.claude, so nearly
every plain git command failed with "Operation not permitted" and workers fell back to GIT_CONFIG_GLOBAL=/dev/null.
"""
import importlib.machinery
import importlib.util
import pathlib

LANE_AGY = pathlib.Path(__file__).resolve().parents[1] / "bin" / "lane-agy"


def worker_env(monkeypatch, home, git_config):
    loader = importlib.machinery.SourceFileLoader("lane_agy_git_config", str(LANE_AGY))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_config))
    monkeypatch.delenv("AGY_ADC_AUTH", raising=False)
    denied = [home / name for name in module.DEFAULT_READ_DENIALS]
    return module.consumer_env(), denied


def test_the_agent_git_config_is_copied_out_of_the_denied_directory(monkeypatch, tmp_path):
    config = tmp_path / ".claude" / "agent-env.gitconfig"
    config.parent.mkdir()
    config.write_text("[core]\n\tpager = cat\n")
    env, denied = worker_env(monkeypatch, tmp_path, config)
    given = pathlib.Path(env["GIT_CONFIG_GLOBAL"])
    assert given.read_text() == config.read_text()
    assert not any(given.is_relative_to(path) for path in denied)


def test_no_other_denied_file_is_copied(monkeypatch, tmp_path):
    secret = tmp_path / ".claude" / "credentials"
    secret.parent.mkdir()
    secret.write_text("token")
    env, _ = worker_env(monkeypatch, tmp_path, secret)
    assert env["GIT_CONFIG_GLOBAL"] == str(secret)
