"""Hermetic positive & negative control tests for peer-session-count.sh & sessionstart-peer-session-warn.sh."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
PEER_COUNT = HOOKS_DIR / "peer-session-count.sh"
PEER_WARN = HOOKS_DIR / "sessionstart-peer-session-warn.sh"


def _slug(cwd: Path) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "-", str(cwd.resolve()))


def _touch_mtime(path: Path, epoch: float) -> None:
    os.utime(path, (epoch, epoch))


def _run_count(cwd: Path, env_extra: dict[str, str]) -> int:
    env = dict(os.environ)
    env.update(env_extra)
    proc = subprocess.run(
        ["bash", str(PEER_COUNT), str(cwd)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
        timeout=15,
    )
    return int(proc.stdout.strip())


def test_stale_2_day_old_transcript_ignored_and_fresh_counted(tmp_path: Path):
    """improvement-log.md:4572: a fixture peer whose transcript is 2 days old must NOT count as active."""
    repo = tmp_path / "repo"
    repo.mkdir()
    claude_dir = tmp_path / "claude"
    state_dir = tmp_path / "state"
    (claude_dir / "sessions").mkdir(parents=True)
    proj_dir = claude_dir / "projects" / _slug(repo)
    proj_dir.mkdir(parents=True)
    state_dir.mkdir()

    now = 1_800_000_000.0
    two_days_ago = now - 2 * 86400
    five_min_ago = now - 300

    # Stale peer PID 11111 (transcript + session metadata 2 days old)
    stale_meta = claude_dir / "sessions" / "11111.json"
    stale_meta.write_text(json.dumps({"pid": 11111, "sessionId": "stale-sid", "updatedAt": int(two_days_ago * 1000)}))
    _touch_mtime(stale_meta, two_days_ago)
    stale_tr = proj_dir / "stale-sid.jsonl"
    stale_tr.write_text("{}\n")
    _touch_mtime(stale_tr, two_days_ago)

    # Active peer PID 22222 (session metadata old, but transcript updated 5 min ago)
    active_meta = claude_dir / "sessions" / "22222.json"
    active_meta.write_text(json.dumps({"pid": 22222, "sessionId": "active-sid", "updatedAt": int(two_days_ago * 1000)}))
    _touch_mtime(active_meta, two_days_ago)
    active_tr = proj_dir / "active-sid.jsonl"
    active_tr.write_text("{}\n")
    _touch_mtime(active_tr, five_min_ago)

    base_env = {
        "PEER_CLAUDE_DIR": str(claude_dir),
        "PEER_CODEX_DIR": str(tmp_path / "codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_NOW_EPOCH": str(now),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
    }

    # Stale peer alone -> 0 active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111"}) == 0
    # Active peer alone -> 1 active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "22222"}) == 1
    # Both together -> 1 active (stale filtered out)
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111,22222"}) == 1
    # Filter disabled (0) -> both counted
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "11111,22222", "PEER_ACTIVE_MAX_IDLE_SEC": "0"}) == 2


def test_tab_tool_mtime_and_etime_fallback(tmp_path: Path):
    """Fresh tab-tool marker or newly launched process counts; 16-day-old idle daemon does not."""
    repo = tmp_path / "repo"
    repo.mkdir()
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    now = 1_800_000_000.0

    # PID 33333: fresh tab-tool marker (10 min old)
    tab_fresh = state_dir / "claude-tab-tool-33333"
    tab_fresh.write_text("Edit foo.py")
    _touch_mtime(tab_fresh, now - 600)

    # PID 44444: stale tab-tool marker (90 min old)
    tab_stale = state_dir / "claude-tab-tool-44444"
    tab_stale.write_text("Read bar.py")
    _touch_mtime(tab_stale, now - 5400)

    base_env = {
        "PEER_CLAUDE_DIR": str(tmp_path / "empty_claude"),
        "PEER_CODEX_DIR": str(tmp_path / "empty_codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_NOW_EPOCH": str(now),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
    }

    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "33333"}) == 1
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "44444"}) == 0

    # Brand-new tab with no files yet (etime = 120s <= 2700s) -> active
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "55555", "PEER_PROC_ETIME_SEC_55555": "120"}) == 1
    # 16-day-old daemon with no recent activity (etime = 1400000s > 2700s) -> ignored
    assert _run_count(repo, {**base_env, "PEER_CANDIDATE_PIDS": "66666", "PEER_PROC_ETIME_SEC_66666": "1400000", "PEER_PROC_COMM_66666": "codex"}) == 0


def test_sessionstart_peer_session_warn_suppresses_stale_and_warns_active(tmp_path: Path):
    """End-to-end SessionStart hook stays silent on stale peers and warns on active peers."""
    repo = tmp_path / "repo"
    repo.mkdir()
    claude_dir = tmp_path / "claude"
    state_dir = tmp_path / "state"
    (claude_dir / "sessions").mkdir(parents=True)
    proj_dir = claude_dir / "projects" / _slug(repo)
    proj_dir.mkdir(parents=True)
    state_dir.mkdir()

    now = time.time()
    stale_meta = claude_dir / "sessions" / "77777.json"
    stale_meta.write_text(json.dumps({"pid": 77777, "sessionId": "s-old", "updatedAt": int((now - 90000) * 1000)}))
    _touch_mtime(stale_meta, now - 90000)
    (proj_dir / "s-old.jsonl").write_text("{}\n")
    _touch_mtime(proj_dir / "s-old.jsonl", now - 90000)

    active_tab = state_dir / "claude-tab-tool-88888"
    active_tab.write_text("Bash pytest")
    _touch_mtime(active_tab, now - 60)

    payload = json.dumps({"cwd": str(repo), "session_id": "my-sess"})
    common = {
        **os.environ,
        "PEER_CLAUDE_DIR": str(claude_dir),
        "PEER_CODEX_DIR": str(tmp_path / "empty_codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_ACTIVE_MAX_IDLE_SEC": "2700",
        "HOOK_TRIGGER_LOG": str(tmp_path / "triggers.jsonl"),
        "CLAUDE_HOOK_SMOKE": "0",
    }

    p_stale = subprocess.run(
        ["bash", str(PEER_WARN)],
        input=payload,
        capture_output=True,
        text=True,
        env={**common, "PEER_CANDIDATE_PIDS": "77777"},
        check=True,
        timeout=15,
    )
    assert "PEER SESSION" not in p_stale.stdout

    p_active = subprocess.run(
        ["bash", str(PEER_WARN)],
        input=payload,
        capture_output=True,
        text=True,
        env={**common, "PEER_CANDIDATE_PIDS": "77777,88888"},
        check=True,
        timeout=15,
    )
    assert "PEER SESSION: 1 active peer session(s)" in p_active.stdout


def test_b11_default_idle_is_zero_for_mutation_guards_and_2700_for_sessionstart(tmp_path: Path):
    """B11: peer-session-count.sh defaults to idle=0 so mutation guards protect dirty idle peers,
    while sessionstart-peer-session-warn.sh explicitly passes 2700 to quiet stale-tab advisories."""
    repo = tmp_path / "repo"
    repo.mkdir()
    claude_dir = tmp_path / "claude"
    state_dir = tmp_path / "state"
    (claude_dir / "sessions").mkdir(parents=True)
    proj_dir = claude_dir / "projects" / _slug(repo)
    proj_dir.mkdir(parents=True)
    state_dir.mkdir()

    now = time.time()
    two_days_ago = now - 2 * 86400
    stale_meta = claude_dir / "sessions" / "77777.json"
    stale_meta.write_text(json.dumps({"pid": 77777, "sessionId": "s-idle", "updatedAt": int(two_days_ago * 1000)}))
    _touch_mtime(stale_meta, two_days_ago)
    (proj_dir / "s-idle.jsonl").write_text("{}\n")
    _touch_mtime(proj_dir / "s-idle.jsonl", two_days_ago)

    # Explicitly clear PEER_ACTIVE_MAX_IDLE_SEC to test true default behavior.
    clean_env = {k: v for k, v in os.environ.items() if k != "PEER_ACTIVE_MAX_IDLE_SEC"}
    clean_env.update({
        "PEER_CLAUDE_DIR": str(claude_dir),
        "PEER_CODEX_DIR": str(tmp_path / "empty_codex"),
        "PEER_STATE_DIR": str(state_dir),
        "PEER_CANDIDATE_PIDS": "77777",
        "HOOK_TRIGGER_LOG": str(tmp_path / "triggers.jsonl"),
        "CLAUDE_HOOK_SMOKE": "0",
    })

    # 1. Default peer-session-count.sh (used by mutation guards) MUST still count the idle peer.
    proc_cnt = subprocess.run(
        ["bash", str(PEER_COUNT), str(repo)],
        capture_output=True, text=True, env=clean_env, check=True, timeout=15,
    )
    assert int(proc_cnt.stdout.strip()) == 1

    # 2. git-stash-guard calling real peer-session-count.sh MUST block bare `git stash` on that idle peer.
    stash_payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git stash"}, "cwd": str(repo)})
    proc_stash = subprocess.run(
        ["bash", str(HOOKS_DIR / "pretool-git-stash-guard.sh")],
        input=stash_payload, capture_output=True, text=True, env=clean_env, timeout=15,
    )
    assert proc_stash.returncode == 2, (proc_stash.stdout, proc_stash.stderr)

    # 3. sessionstart-peer-session-warn.sh with PEER_ACTIVE_MAX_IDLE_SEC unset passes 2700 -> stays silent.
    warn_payload = json.dumps({"cwd": str(repo), "session_id": "my-sess"})
    proc_warn = subprocess.run(
        ["bash", str(PEER_WARN)],
        input=warn_payload, capture_output=True, text=True, env=clean_env, check=True, timeout=15,
    )
    assert "PEER SESSION" not in proc_warn.stdout


def test_b11_agy_ancestor_detection_and_no_blind_peer_drop(tmp_path: Path):
    """B11: Under `agy` (or any unrecognized parent), a real Claude/Codex peer must NOT be dropped
    to 0; `agy` peers are discovered and `agy` descendants are excluded as mine."""
    repo = (tmp_path / "repo").resolve()
    repo.mkdir()

    def _run_with_fake_procs(
        *,
        parent_comm: str,
        pgrep_map: dict[str, list[int]],
        lsof_pids: list[int],
        proc_table: dict[int, tuple[int, str]],
    ) -> int:
        fake_bin = tmp_path / f"bin_{parent_comm}_{len(lsof_pids)}_{sum(lsof_pids)}"
        fake_bin.mkdir(exist_ok=True)

        # Fake pgrep -x <name>
        pgrep_script = fake_bin / "pgrep"
        cases = []
        for name, pids in pgrep_map.items():
            body = "; ".join(f"echo {p}" for p in pids) if pids else "true"
            cases.append(f'  "{name}") {body} ;;')
        pgrep_script.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "-x" ]; then\n'
            '  case "$2" in\n'
            + "\n".join(cases)
            + "\n  esac\nfi\n"
        )
        pgrep_script.chmod(0o755)

        # Fake lsof -a -d cwd -Fpn -p <csv>
        lsof_script = fake_bin / "lsof"
        lsof_lines = "".join(f'printf "p%s\\nn%s\\n" "{p}" "{repo}"\n' for p in lsof_pids)
        lsof_script.write_text("#!/bin/sh\n" + lsof_lines)
        lsof_script.chmod(0o755)

        # Fake ps -o comm=|ppid= -p <pid>: map the actual bash helper PID's ppid to 5000 (simulated parent).
        ps_script = fake_bin / "ps"
        ps_cases_comm = []
        ps_cases_ppid = []
        for pid, (ppid, comm) in proc_table.items():
            ps_cases_comm.append(f'    {pid}) echo "{comm}" ;;')
            ps_cases_ppid.append(f'    {pid}) echo "{ppid}" ;;')
        ps_cases_comm.append(f'    5000) echo "{parent_comm}" ;;')
        ps_cases_ppid.append('    5000) echo "1" ;;')
        # Any unknown PID (the bash $$ running peer-session-count.sh) has comm=bash and ppid=5000.
        ps_cases_comm.append('    *) echo "bash" ;;')
        ps_cases_ppid.append('    *) echo "5000" ;;')
        ps_script.write_text(
            "#!/bin/sh\n"
            'field="$2"; pid="$4"\n'
            'if [ "$field" = "comm=" ]; then\n'
            '  case "$pid" in\n' + "\n".join(ps_cases_comm) + "\n  esac\n"
            'elif [ "$field" = "ppid=" ]; then\n'
            '  case "$pid" in\n' + "\n".join(ps_cases_ppid) + "\n  esac\n"
            "fi\n"
        )
        ps_script.chmod(0o755)

        env = {k: v for k, v in os.environ.items() if k not in ("PEER_CANDIDATE_PIDS", "PEER_ACTIVE_MAX_IDLE_SEC")}
        env["PATH"] = f"{fake_bin}:{os.environ['PATH']}"
        proc = subprocess.run(
            ["bash", str(PEER_COUNT), str(repo)],
            capture_output=True, text=True, env=env, check=True, timeout=15,
        )
        return int(proc.stdout.strip())

    # 1. agy caller (5000) + 1 live Claude peer (6000) -> MUST be 1 (not dropped to 0!)
    assert _run_with_fake_procs(
        parent_comm="agy",
        pgrep_map={"claude": [6000], "codex": [], "agy": [5000]},
        lsof_pids=[5000, 6000],
        proc_table={6000: (1, "claude")},
    ) == 1

    # 2. agy caller (5000) + 1 live Codex peer (6001) -> MUST be 1
    assert _run_with_fake_procs(
        parent_comm="agy",
        pgrep_map={"claude": [], "codex": [6001], "agy": [5000]},
        lsof_pids=[5000, 6001],
        proc_table={6001: (1, "codex")},
    ) == 1

    # 3. agy caller (5000) + its own descendant codex child (5100, ppid=5000) -> MUST be 0
    assert _run_with_fake_procs(
        parent_comm="agy",
        pgrep_map={"claude": [], "codex": [5100], "agy": [5000]},
        lsof_pids=[5000, 5100],
        proc_table={5100: (5000, "codex")},
    ) == 0

    # 4. claude caller (5000) + 1 independent agy peer (7000) -> MUST be 1
    assert _run_with_fake_procs(
        parent_comm="claude",
        pgrep_map={"claude": [5000], "codex": [], "agy": [7000]},
        lsof_pids=[5000, 7000],
        proc_table={7000: (1, "agy")},
    ) == 1

    # 5. unrecognized caller (zsh, 5000) + 1 independent claude peer (6000) -> MUST be 1
    assert _run_with_fake_procs(
        parent_comm="zsh",
        pgrep_map={"claude": [6000], "codex": [], "agy": []},
        lsof_pids=[6000],
        proc_table={6000: (1, "claude")},
    ) == 1

