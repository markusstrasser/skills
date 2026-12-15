"""Tests for scripts/modal_ghost_guard.py (active-session safety, dry-run default, fail-closed)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import modal_ghost_guard as mgg  # noqa: E402

UTC = timezone.utc


def _sample_apps(now_utc: datetime) -> list[dict]:
    def iso(mins_ago: int) -> str:
        return (now_utc - timedelta(minutes=mins_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")

    raw = json.dumps([
        # Ghost: old ephemeral, 0 tasks, unreferenced
        {"app_id": "ap-GHOST1111111111", "description": "stale-ablation", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso(120), "stopped_at": None},
        # Protected: old ephemeral, unreferenced, but has running tasks > 0
        {"app_id": "ap-TASKS8888888888", "description": "detached-train", "state": "ephemeral (detached)", "tasks": "2", "created_at": iso(150), "stopped_at": None},
        # Protected: recent (<30m)
        {"app_id": "ap-RECENT222222222", "description": "fresh-eval", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso(12), "stopped_at": None},
        # Protected: deployed service
        {"app_id": "ap-DEPLOY333333333", "description": "image-engine", "state": "deployed", "tasks": "0", "created_at": iso(10000), "stopped_at": None},
        # Protected: referenced by active lane log
        {"app_id": "ap-LANE44444444444", "description": "wg-call-stage", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso(95), "stopped_at": None},
        # Protected: referenced by live local modal process
        {"app_id": "ap-PROC55555555555", "description": "evpo-trainer", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso(180), "stopped_at": None},
        # Protected: referenced by mission-state.md
        {"app_id": "ap-SESS66666666666", "description": "null-cohort", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso(200), "stopped_at": None},
        # Stopped app -> excluded from running list
        {"app_id": "ap-STOP77777777777", "description": "already-dead", "state": "stopped", "tasks": "0", "created_at": iso(300), "stopped_at": iso(250)},
    ])
    return mgg.parse_running_apps(raw, now_utc=now_utc)


def _sample_refs(tmp_path: Path, now_utc: datetime) -> dict:
    lanes = tmp_path / "lanes"
    lanes.mkdir()
    # Live lane referencing ap-LANE44444444444
    (lanes / "active-wg.json").write_text(json.dumps({"name": "active-wg", "pid": os.getpid(), "repo": str(tmp_path / "ge")}))
    (lanes / "active-wg.log").write_text("Launched Modal app ap-LANE44444444444\n")
    # Finished lane referencing ap-GHOST1111111111 -> MUST NOT protect ghost!
    (lanes / "finished-ablation.json").write_text(json.dumps({"name": "finished-ablation", "pid": os.getpid()}))
    (lanes / "finished-ablation.log").write_text("Old run ap-GHOST1111111111\n")
    (lanes / "finished-ablation.done").write_text("EXIT=0\n")
    # Dead-PID lane referencing ap-GHOST1111111111 -> MUST NOT protect ghost!
    (lanes / "dead-ablation.json").write_text(json.dumps({"name": "dead-ablation", "pid": 999999}))
    (lanes / "dead-ablation.log").write_text("Dead run ap-GHOST1111111111\n")

    projects = tmp_path / "Projects"
    (projects / "ge" / ".claude").mkdir(parents=True)
    (projects / "ge" / ".claude" / "mission-state.md").write_text("Active Modal run: ap-SESS66666666666\n")

    inbox = tmp_path / "inbox"
    inbox.mkdir()

    ps_out = f"55555 modal run scripts/evpo-trainer.py --gpu H100\n{os.getpid()} python3 modal_ghost_guard.py\n"
    return mgg.collect_active_references(
        lane_home=lanes,
        inbox_root=inbox,
        projects_root=projects,
        repos=("ge",),
        ps_output=ps_out,
        now_utc=now_utc,
    )


def test_classify_and_dry_run_default_never_stops(tmp_path: Path):
    now_utc = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    apps = _sample_apps(now_utc)
    refs = _sample_refs(tmp_path, now_utc)
    stopped_calls: list[str] = []

    rc, payload = mgg.run_guard(
        apply=False,
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped_calls.append(aid) or True, "ok"),
    )
    assert rc == 0
    assert stopped_calls == []  # dry-run MUST NEVER stop anything!
    assert payload["ghost_count"] == 1
    assert payload["protected_count"] == 6
    assert payload["would_stop"] == ["ap-GHOST1111111111"]

    by_id = {a["app_id"]: a for a in payload["apps"]}
    assert by_id["ap-GHOST1111111111"]["classification"] == "GHOST"
    assert "running_tasks:2" in by_id["ap-TASKS8888888888"]["reasons"]
    assert any("recent:" in r for r in by_id["ap-RECENT222222222"]["reasons"])
    assert "deployed" in by_id["ap-DEPLOY333333333"]["reasons"]
    assert any("active_lane:active-wg" in r for r in by_id["ap-LANE44444444444"]["reasons"])
    assert any("active_process:pid=55555" in r for r in by_id["ap-PROC55555555555"]["reasons"])
    assert any("active_session:mission-state:ge" in r for r in by_id["ap-SESS66666666666"]["reasons"])


def test_apply_stops_only_ghosts_and_refuses_protected_without_force(tmp_path: Path):
    now_utc = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    apps = _sample_apps(now_utc)
    refs = _sample_refs(tmp_path, now_utc)

    # Positive control: --apply stops ONLY the verified GHOST app
    stopped: list[str] = []
    rc, payload = mgg.run_guard(
        apply=True,
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped.append(aid) or True, "stopped"),
    )
    assert rc == 0
    assert stopped == ["ap-GHOST1111111111"]

    # Negative control: targeting a PROTECTED app without --force refuses (exit 2, 0 stops!)
    stopped_prot: list[str] = []
    rc_refuse, payload_refuse = mgg.run_guard(
        apply=True,
        force=False,
        target_apps=("ap-LANE44444444444",),
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped_prot.append(aid) or True, "stopped"),
    )
    assert rc_refuse == 2
    assert stopped_prot == []
    assert payload_refuse["protected_refused"][0]["app_id"] == "ap-LANE44444444444"

    # Explicit --force overrides protection when operator explicitly requests it
    stopped_force: list[str] = []
    rc_force, _ = mgg.run_guard(
        apply=True,
        force=True,
        target_apps=("ap-LANE44444444444",),
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped_force.append(aid) or True, "stopped"),
    )
    assert rc_force == 0
    assert stopped_force == ["ap-LANE44444444444"]


def test_fail_closed_on_parse_drift_and_unknown_age():
    with pytest.raises(mgg.ModalGuardError, match="parse drift"):
        mgg.parse_running_apps(json.dumps([{"wrong_field": "abc"}]))

    # Unknown created_at -> fail-closed PROTECTED:unknown_age
    apps = mgg.parse_running_apps(
        json.dumps([{"app_id": "ap-UNK1234567890", "description": "mystery", "state": "ephemeral", "tasks": 0, "created_at": None, "stopped_at": None}])
    )
    classified = mgg.classify_apps(apps, {"lanes": [], "processes": [], "session_app_ids": {}})
    assert classified[0]["classification"] == "PROTECTED"
    assert "unknown_age" in classified[0]["reasons"]

    # Missing state -> fail-closed ModalGuardError (never silently bypass deployed check)
    with pytest.raises(mgg.ModalGuardError, match="missing app_id or state"):
        mgg.parse_running_apps(json.dumps([{"app_id": "ap-NOSTATE12345", "created_at": "2026-12-01T00:00:00Z"}]))

    # Non-numeric/missing tasks -> preserved as None -> PROTECTED:unknown_tasks
    apps_bad_tasks = mgg.parse_running_apps(
        json.dumps([{"app_id": "ap-BADTASK12345", "description": "x", "state": "ephemeral", "tasks": "?", "created_at": "2026-12-01T00:00:00Z", "stopped_at": None}])
    )
    assert apps_bad_tasks[0]["tasks"] is None
    cl_bt = mgg.classify_apps(apps_bad_tasks, {"lanes": [], "processes": [], "session_app_ids": {}})
    assert "unknown_tasks" in cl_bt[0]["reasons"]


def test_b2_force_without_app_rejected_and_keep_respected(tmp_path: Path):
    now_utc = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    apps = _sample_apps(now_utc)
    refs = _sample_refs(tmp_path, now_utc)

    # --apply --force without --app MUST exit 2 and stop ZERO apps!
    stopped: list[str] = []
    rc, payload = mgg.run_guard(
        apply=True,
        force=True,
        target_apps=(),
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped.append(aid) or True, "stopped"),
    )
    assert rc == 2
    assert stopped == []
    assert payload["would_stop"] == []
    assert any("--force requires" in e for e in payload["errors"])

    # --keep stays protected even when --force --app targets that app
    stopped_keep: list[str] = []
    rc_k, payload_k = mgg.run_guard(
        apply=True,
        force=True,
        target_apps=("ap-GHOST1111111111",),
        keep_patterns=("stale-ablation",),
        apps=apps,
        refs=refs,
        stop_fn=lambda aid: (stopped_keep.append(aid) or True, "stopped"),
    )
    assert rc_k == 2
    assert stopped_keep == []
    assert payload_k["protected_refused"][0]["app_id"] == "ap-GHOST1111111111"


def test_b2_unmapped_modal_run_protects_ephemeral_and_globs_all_projects(tmp_path: Path):
    now_utc = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    iso_old = (now_utc - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    apps = mgg.parse_running_apps(
        json.dumps([
            {"app_id": "ap-GENOMICS12345", "description": "genomics-eval", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso_old, "stopped_at": None},
            {"app_id": "ap-UNMAPPED12345", "description": "arena-ppo", "state": "ephemeral", "tasks": "0", "created_at": iso_old, "stopped_at": None},
        ]),
        now_utc=now_utc,
    )

    projects = tmp_path / "Projects"
    # Non-SKILL_REPOS project (genomics!) must be discovered when repos=None
    (projects / "genomics" / ".claude").mkdir(parents=True)
    (projects / "genomics" / ".claude" / "mission-state.md").write_text("Detached run: ap-GENOMICS12345\n", encoding="utf-8")

    # Attached `modal run train.py` doesn't mention app_id or "arena-ppo" -> unmapped PID protects ephemeral apps!
    refs = mgg.collect_active_references(
        lane_home=tmp_path / "no-lanes",
        inbox_root=tmp_path / "no-inbox",
        projects_root=projects,
        repos=None,
        ps_output="77777 modal run scripts/train.py --gpu H100\n",
        now_utc=now_utc,
    )
    assert refs["session_app_ids"].get("ap-GENOMICS12345") == "mission-state:genomics"

    classified = mgg.classify_apps(apps, refs)
    by_id = {a["app_id"]: a for a in classified}
    assert by_id["ap-GENOMICS12345"]["classification"] == "PROTECTED"
    assert "active_session:mission-state:genomics" in by_id["ap-GENOMICS12345"]["reasons"]
    assert by_id["ap-UNMAPPED12345"]["classification"] == "PROTECTED"
    assert "unmapped_modal_run:pid=77777" in by_id["ap-UNMAPPED12345"]["reasons"]


def test_b2_full_lane_log_scan_and_degraded_refs_fail_closed(tmp_path: Path, monkeypatch):
    now_utc = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    iso_old = (now_utc - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    apps = mgg.parse_running_apps(
        json.dumps([
            {"app_id": "ap-LONGJOB123456", "description": "long-job", "state": "ephemeral (detached)", "tasks": "0", "created_at": iso_old, "stopped_at": None},
        ]),
        now_utc=now_utc,
    )

    # 1. Startup app ID at byte 0 followed by 80KB of training noise (far beyond 16KB tail)
    lanes = tmp_path / "lanes"
    lanes.mkdir()
    (lanes / "long-lane.json").write_text(json.dumps({"name": "long-lane", "pid": os.getpid()}))
    (lanes / "long-lane.log").write_text(
        "Created web app ap-LONGJOB123456\n" + ("step loss=0.1234567890\n" * 4000),
        encoding="utf-8",
    )
    refs = mgg.collect_active_references(
        lane_home=lanes,
        inbox_root=tmp_path / "no-inbox",
        projects_root=tmp_path / "no-projects",
        repos=(),
        ps_output="",
        now_utc=now_utc,
    )
    assert refs["degraded"] == []
    cl = mgg.classify_apps(apps, refs)
    assert cl[0]["classification"] == "PROTECTED"
    assert any("active_lane:long-lane(app_id)" in r for r in cl[0]["reasons"])

    # 2. Degraded ref collection (ps failure) -> dry-run prints [DEGRADED], --apply exits 2 with 0 stops!
    monkeypatch.delenv("MODAL_GUARD_PS_OUTPUT", raising=False)
    monkeypatch.setattr(mgg.subprocess, "check_output", lambda *a, **kw: (_ for _ in ()).throw(OSError("ps timed out")))
    deg_refs = mgg.collect_active_references(
        lane_home=tmp_path / "no-lanes",
        inbox_root=tmp_path / "no-inbox",
        projects_root=tmp_path / "no-projects",
        repos=(),
        ps_output=None,
        now_utc=now_utc,
    )
    assert any("ps_failed" in d for d in deg_refs["degraded"])

    stopped: list[str] = []
    rc_dry, pay_dry = mgg.run_guard(apply=False, apps=apps, refs=deg_refs, stop_fn=lambda aid: (stopped.append(aid) or True, "ok"))
    assert rc_dry == 0
    assert "[DEGRADED]" in mgg.render_report(pay_dry)

    rc_apply, pay_apply = mgg.run_guard(apply=True, apps=apps, refs=deg_refs, stop_fn=lambda aid: (stopped.append(aid) or True, "ok"))
    assert rc_apply == 2
    assert stopped == []
    assert any("degraded reference collection" in e for e in pay_apply["errors"])
