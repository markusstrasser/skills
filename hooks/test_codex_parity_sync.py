"""A broken shared dependency must never erase hand-maintained global hooks."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_parity_sync as sync


@pytest.mark.parametrize("check", [True, False])
def test_missing_shim_preserves_whole_file(tmp_path, monkeypatch, check):
    config = tmp_path / "hooks.json"
    monkeypatch.setattr(sync, "GLOBAL_CODEX_HOOKS", config)
    commands = [
        {"type": "command", "command": f"python3 {tmp_path}/codex_hook_shim.py 'echo {name}'"}
        for name in ("one", "two")
    ]
    config.write_text(json.dumps({"hooks": {"Stop": [{"hooks": commands}]}}))
    before = config.read_bytes()
    with pytest.raises(FileNotFoundError, match="codex_hook_shim"):
        sync.sync_global_codex_hooks(check)
    assert config.read_bytes() == before


def test_live_hook_wraps_once(tmp_path, monkeypatch):
    config = tmp_path / "hooks.json"
    monkeypatch.setattr(sync, "GLOBAL_CODEX_HOOKS", config)
    hook = {"type": "command", "command": "echo ok"}
    config.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))
    assert sync.sync_global_codex_hooks(False)["wrapped"] == 1
    assert not sync.sync_global_codex_hooks(True)["would_update"]


def test_only_declared_project_servers(tmp_path):
    project = tmp_path / "agent-infra"
    project.mkdir()
    assert project.name not in sync.REPOS
    assert sync.load_project_mcp(project) == {}
    (project / ".mcp.json").write_text('{"mcpServers": {"example": {"command": "test"}}}')
    assert set(sync.load_project_mcp(project)) == {"example"}
