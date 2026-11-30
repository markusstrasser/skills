"""preflight_check: a complete block passes, a hole fails, a trivial policy at the arm's score stops."""

import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "preflight_check", Path(__file__).with_name("preflight_check.py")
)
pc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pc)


def block(tmp_path: Path, trivial: str = "9/640") -> Path:
    (tmp_path / "a.txt").write_text("x")
    data = {
        "question": "does the trained caster beat the panel",
        "panel": "three frozen opponents, roots 200800-200815, both seats",
        "pass_bar": None,
        "positive_control": {
            "what": "script vs passive",
            "score": "16/16",
            "artifact": "a.txt",
        },
        "trivial": [
            {"policy": "stand and fire", "score": trivial, "artifact": "a.txt"}
        ],
        "reachable": {
            "policy_that_passes": "script",
            "key_event_chance": "0.3",
            "artifact": "a.txt",
        },
        "smallest": {
            "sub_skills": ["hold still"],
            "task": "one cast",
            "result": "32/32",
            "artifact": "a.txt",
        },
        "replay": {
            "same_seed_identical": True,
            "same_code_pair": "31/64 vs 34/64",
            "artifact": "a.txt",
        },
        "held_out": {
            "split_unit": "opening root",
            "shared_groups": 0,
            "prior_use": "none",
            "artifact": "a.txt",
        },
        "regime": {
            "scored_in": "native host, full duel",
            "matches_deployment": True,
            "artifact": "a.txt",
        },
        "inputs": {
            "states_differ": True,
            "temporal_reachable": True,
            "zero_variance_columns": [],
            "artifact": "a.txt",
        },
        "watched": {
            "saw": "195 casts started, 0 finished, all broken by own movement",
            "artifact": "a.txt",
        },
    }
    path = tmp_path / "preflight.json"
    path.write_text(json.dumps(data))
    return path


def test_complete_block_passes(tmp_path):
    assert pc.main([str(block(tmp_path)), "--arm-score", "500/640"]) == 0


def test_trivial_policy_at_the_arm_score_stops(tmp_path, capsys):
    # arena 2026-11-24: weight search 626/640, standing still and pressing Heavy 624/640
    assert pc.main([str(block(tmp_path, "624/640")), "--arm-score", "626/640"]) == 2
    assert "cannot show skill" in capsys.readouterr().out


def test_trivial_policy_at_the_pass_bar_stops(tmp_path):
    path = block(tmp_path, "39/39")
    data = json.loads(path.read_text())
    data["pass_bar"] = "39/39"
    path.write_text(json.dumps(data))
    assert pc.main([str(path)]) == 2


def test_missing_row_and_missing_artifact_fail(tmp_path, capsys):
    path = block(tmp_path)
    data = json.loads(path.read_text())
    del data["watched"]
    data["smallest"]["artifact"] = "gone.txt"
    path.write_text(json.dumps(data))
    assert pc.main([str(path)]) == 1
    out = capsys.readouterr().out
    assert "watched: row missing" in out and "gone.txt does not exist" in out


def test_positive_control_at_zero_fails(tmp_path, capsys):
    path = block(tmp_path)
    data = json.loads(path.read_text())
    data["positive_control"]["score"] = "0/16"
    path.write_text(json.dumps(data))
    assert pc.main([str(path)]) == 1
    assert "reads the harness" in capsys.readouterr().out


def test_unfilled_template_fails(tmp_path):
    path = tmp_path / "preflight.json"
    path.write_text(json.dumps(pc.TEMPLATE))
    assert pc.main([str(path)]) == 1


@pytest.mark.parametrize(
    ("row", "field", "bad", "said"),
    [
        ("replay", "same_seed_identical", False, "same trajectory"),
        ("inputs", "states_differ", False, "different inputs"),
        ("inputs", "temporal_reachable", False, "propagate past events"),
        ("held_out", "shared_groups", 5, "share no source group"),
        ("regime", "matches_deployment", False, "pipeline the model will run in"),
    ],
)
def test_failing_values_fail(tmp_path, capsys, row, field, bad, said):
    path = block(tmp_path)
    data = json.loads(path.read_text())
    data[row][field] = bad
    path.write_text(json.dumps(data))
    assert pc.main([str(path), "--arm-score", "500/640"]) == 1
    assert said in capsys.readouterr().out


def test_no_arm_score_and_no_bar_says_nothing_was_compared(tmp_path, capsys):
    assert pc.main([str(block(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "NOT compared" in out and "below the arm" not in out


def test_stateless_temporal_reachable_passes(tmp_path):
    path = block(tmp_path)
    data = json.loads(path.read_text())
    data["inputs"]["temporal_reachable"] = "stateless"
    path.write_text(json.dumps(data))
    assert pc.main([str(path), "--arm-score", "500/640"]) == 0


def test_rl_objective_catches_arena_stall_tether_and_sil_traps(tmp_path, capsys):
    # The signed payoff fails even when the two regularizer diagnostics are advisory.
    bad_cfg = {
        "r_win": 1.0,
        "r_loss": -1.0,
        "r_timeout": -0.65,
        "gamma": 0.999,
        "fast_steps": 350,
        "horizon_steps": 1500,
        "anchor_kl": 0.06,
        "ema_kl": 0.05,
        "ent_end": 0.0005,
        "multi_head_actions": True,
        "per_head_entropy_floor": False,
        "top_adv_frac": 0.40,
        "sil_coef": 0.04,
    }
    cfg_path = tmp_path / "obj_bad.json"
    cfg_path.write_text(json.dumps(bad_cfg))
    assert pc.main(["--check-objective", str(cfg_path)]) == 1
    out = capsys.readouterr().out
    assert "RL_STALL_INVERSION" in out
    assert "! [DIAGNOSTIC-WARN] RL_BC_TETHER_ENTROPY_COLLAPSE" in out
    assert "! [DIAGNOSTIC-WARN] RL_TRUNCATED_SIL_STARVATION" in out


def test_rl_objective_catches_positive_timeout_and_uncalibrated_proxy(tmp_path, capsys):
    cfg = {
        "r_win": 1.0,
        "r_loss": 0.0,
        "r_timeout": 0.1,
        "gamma": 0.9995,
        "fast_steps": 350,
        "horizon_steps": 1500,
        "dense_proxy_active": True,
        "proxy_sign_cal": 0.098,
    }
    p = tmp_path / "obj_proxy.json"
    p.write_text(json.dumps(cfg))
    assert pc.main(["--check-objective", str(p)]) == 1
    out = capsys.readouterr().out
    assert "RL_STALL_INVERSION" in out
    assert "RL_PROXY_UNCALIBRATED" in out


@pytest.mark.parametrize(
    ("r_timeout", "gamma"),
    [(0.0, 1.0), (0.0, 0.9995), (-0.1, 0.9995), (0.0, 0.95)],
)
def test_rl_objective_clean_nonnegative_configs_pass(tmp_path, r_timeout, gamma):
    good = {
        "r_win": 1.0,
        "r_loss": 0.0,
        "r_timeout": r_timeout,
        "gamma": gamma,
        "fast_steps": 350,
        "horizon_steps": 1500,
        "anchor_kl": 0.03,
        "ema_kl": 0.02,
        "ent_end": 0.002,
        "multi_head_actions": True,
        "per_head_entropy_floor": True,
        "top_adv_frac": 1.0,
        "sil_coef": 0.0,
    }
    p = tmp_path / "obj_good.json"
    p.write_text(json.dumps(good))
    assert pc.main(["--check-objective", str(p)]) == 0


def test_rl_objective_warns_on_memory_horizon_gap_without_blocking(tmp_path, capsys):
    # Positive control: Arena 64-decision window (~6.7s) vs 24s-300s CD mechanics warns loudly.
    cfg = {
        "r_win": 1.0,
        "r_loss": 0.0,
        "r_timeout": 0.0,
        "gamma": 0.9995,
        "fast_steps": 350,
        "horizon_steps": 1500,
        "memory_window_steps": 64,
        "median_step_dt_s": 0.105,
        "domain_key_horizon_s": 120.0,
        "has_persistent_state": False,
    }
    p = tmp_path / "obj_mem_gap.json"
    p.write_text(json.dumps(cfg))
    assert pc.main(["--check-objective", str(p)]) == 0
    out = capsys.readouterr().out
    assert "RL_MEMORY_HORIZON_GAP" in out
    assert "6.7s" in out
    assert pc.main(["--check-objective", str(p), "--strict"]) == 1

    # With persistent state (e.g. log-spaced recurrent/SSM bank), gap warning clears.
    cfg["has_persistent_state"] = True
    p.write_text(json.dumps(cfg))
    assert pc.main(["--check-objective", str(p), "--strict"]) == 0


def test_preflight_block_runs_embedded_rl_objective(tmp_path, capsys):
    path = block(tmp_path)
    data = json.loads(path.read_text())
    data["rl_objective"] = {
        "r_win": 1.0,
        "r_loss": -1.0,
        "r_timeout": -0.65,
        "gamma": 0.999,
        "fast_steps": 350,
        "horizon_steps": 1500,
    }
    path.write_text(json.dumps(data))
    assert pc.main([str(path), "--arm-score", "500/640"]) == 1
    assert "RL_STALL_INVERSION" in capsys.readouterr().out


@pytest.mark.parametrize("embedded", [False, True])
def test_warning_only_requires_strict_to_fail(tmp_path, capsys, embedded):
    cfg = {
        "r_win": 1, "r_loss": 0, "r_timeout": 0, "gamma": 0.999,
        "fast_steps": 350, "horizon_steps": 1500, "dense_proxy_active": True,
    }
    errors, warnings = pc.audit_rl_objective_split(cfg)
    assert errors == pc.check_rl_objective(cfg) == []
    assert warnings == pc.check_rl_objective(cfg, include_warnings=True)
    if embedded:
        path = block(tmp_path)
        path.write_text(json.dumps(json.loads(path.read_text()) | {"rl_objective": cfg}))
        args = [str(path)]
    else:
        path = tmp_path / "objective.json"
        path.write_text(json.dumps(cfg))
        args = ["--check-objective", str(path)]
    for flags, status in (([], 0), (["--strict"], 1)):
        assert pc.main([*args, *flags]) == status
        assert "! [DIAGNOSTIC-WARN] RL_PROXY_UNCALIBRATED" in capsys.readouterr().out
