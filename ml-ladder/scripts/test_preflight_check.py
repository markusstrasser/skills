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


# ── Data-vs-Compute Confounder Gate (`--check-data-confounders` & `data_audit`) ─


def _clean_data_audit() -> dict:
    return {
        "teacher_ceilings": {"warrior_mri": "14/17", "mage_champion": "24/32"},
        "target_eval_bars": {"warrior_mri": "10/17", "mage_champion": "16/32"},
        "stream_stomp_frac": 0.12,
        "stream_cells": [
            {"name": "warrior", "win_rate": 0.52, "weight": 0.5},
            {"name": "warrior_vs_rogue", "win_rate": 0.44, "weight": 0.4},
            {"name": "warrior_vs_mage", "win_rate": 0.96, "weight": 0.1},
        ],
        "feature_support": {
            "cast_spell_density": {"density": 0.18, "min_density": 0.01, "lever": "EntityTransformer"},
        },
        "action_support": {
            "ground_target": {"offered_wakes": 240, "executed": 42, "reachable": True},
            "pet_button": {"offered_wakes": 180, "executed": 35, "reachable": True},
        },
        "prior_anchor": {
            "active": True,
            "anchor_cell_wr": {"wvr": 0.46, "wvw": 0.50},
            "online_cell_wr": {"wvr": 0.51, "wvw": 0.54},
            "has_ema_or_self_distill_control": False,
        },
        "verdict_claim": "KILL",
        "lever_class": "capacity_coupled",
        "compute_audit": {
            "matched_nondegenerate_samples": True,
            "effective_samples_arm": 100000,
            "effective_samples_ctrl": 95000,
            "single_truncated_cutoff": False,
            "learning_curve_slope": -0.002,
        },
        "regime_validity": "REGIME_BOUND",
        "graveyard_entries": [
            {"id": "hlgauss_v1", "regime_validity": "REGIME_BOUND"},
            {"id": "signed_stall_reward", "regime_validity": "MECHANISTIC"},
        ],
    }


def test_data_confounders_clean_negative_control_passes(tmp_path, capsys):
    p = tmp_path / "data_clean.json"
    p.write_text(json.dumps(_clean_data_audit()))
    assert pc.main(["--check-data-confounders", str(p), "--strict"]) == 0
    assert "✓ data_audit clean" in capsys.readouterr().out

    # Also passes when embedded inside preflight.json
    pf = block(tmp_path)
    pf.write_text(json.dumps(json.loads(pf.read_text()) | {"data_audit": _clean_data_audit()}))
    assert pc.main([str(pf), "--arm-score", "500/640", "--strict"]) == 0


def test_data_confounders_catches_arena_dec7_full_suite(tmp_path, capsys):
    # Positive control reproducing real verified Dec 7 Arena confounders (incl. 8,091 offered / 0 executed ground wakes).
    confounded = {
        "teacher_ceilings": {"warrior_teacher_v2_mri": "3/17", "mage_champion": "0/32"},
        "target_eval_bars": {"warrior_teacher_v2_mri": "8/17", "mage_champion": "16/32"},
        "stream_stomp_frac": 0.37,
        "feature_support": {
            "cast_spell_density": {"density": 0.0008, "lever": "EntityTransformer"},
        },
        "action_support": {
            "ground_target": {"offered_wakes": 8091, "executed": 0, "reachable": True},
            "withheld_pet": {"offered_wakes": 0, "reachable": False, "lever": "duel_withheld"},
        },
        "manipulation_check": {"name": "rare_event_split", "fired_count": 0, "reach_rate": 0.0},
        "prior_anchor": {
            "kl_coef": 0.02,
            "anchor_cell_wr": {"wvr": 0.266},
            "online_cell_wr": {"wvr": 0.50},
            "has_ema_or_self_distill_control": False,
        },
        "verdict_claim": "KILL",
        "lever_class": "capacity_coupled",
        "compute_audit": {
            "matched_nondegenerate_samples": False,
            "effective_samples_arm": 12000,
            "effective_samples_ctrl": 30000,
            "single_truncated_cutoff": True,
            "learning_curve_slope": 0.015,
        },
        "graveyard_entries": [
            {"id": "3b-kl02"},
            {"id": "3c-lam98", "regime_validity": "BOGUS_TAG"},
        ],
    }
    p = tmp_path / "data_bad.json"
    p.write_text(json.dumps(confounded))
    assert pc.main(["--check-data-confounders", str(p)]) == 1
    out = capsys.readouterr().out
    for code in (
        "DATA_TEACHER_CEILING_BELOW_BAR",
        "DATA_STREAM_STOMP_EXCESS",
        "DATA_FEATURE_SUPPORT_STARVED",
        "DATA_ACTION_ZERO_EXECUTIONS",
        "DATA_ACTION_SUPPORT_ZERO",
        "DATA_AFFORDANCE_UNREACHABLE",
        "DATA_MANIPULATION_CHECK_UNFIRED",
        "DATA_PRIOR_ANCHOR_CONFOUNDER",
        "DATA_EFFECTIVE_SAMPLE_MISMATCH",
        "DATA_COMPUTE_TRUNCATED_KILL",
        "DATA_KILL_ON_RISING_CURVE",
        "DATA_MISSING_REGIME_VALIDITY",
    ):
        assert code in out, f"expected {code} in output:\n{out}"


def test_data_confounders_zero_teacher_and_weighted_stomp_cells(tmp_path, capsys):
    cfg = {
        "teacher_ceiling": "0/32",
        "stream_cells": [
            {"name": "warrior", "win_rate": 0.45, "weight": 1.0},
            {"name": "wvm", "win_rate": 1.0, "weight": 1.0},
            {"name": "wvr", "win_rate": 0.40, "weight": 1.0},
        ],
    }
    p = tmp_path / "stomp.json"
    p.write_text(json.dumps(cfg))
    assert pc.main(["--check-data-confounders", str(p)]) == 1
    out = capsys.readouterr().out
    assert "DATA_TEACHER_CEILING_ZERO" in out
    assert "DATA_STREAM_STOMP_EXCESS" in out


def test_data_confounders_ema_control_downgrades_prior_lag_to_warning(tmp_path, capsys):
    cfg = {
        "prior_anchor": {
            "active": True,
            "anchor_wr": 0.266,
            "online_wr": 0.50,
            "has_ema_or_self_distill_control": True,
        }
    }
    p = tmp_path / "ema_ctrl.json"
    p.write_text(json.dumps(cfg))
    assert pc.main(["--check-data-confounders", str(p)]) == 0
    out = capsys.readouterr().out
    assert "! [DIAGNOSTIC-WARN] DATA_PRIOR_ANCHOR_LAG_CONTROLLED" in out
    assert pc.main(["--check-data-confounders", str(p), "--strict"]) == 1


def test_data_confounders_rejects_empty_stub_and_malformed_values(tmp_path, capsys):
    for bad, expected in (
        ({}, "DATA_AUDIT_EMPTY"),
        ({"teacher_ceiling": None}, "DATA_AUDIT_EMPTY"),
        ({"feature_support": {}}, "DATA_AUDIT_EMPTY"),
        ({"regime_validity": "REGIME_BOUND"}, "DATA_AUDIT_EMPTY"),
        ({"is_graveyard_kill": False}, "DATA_AUDIT_EMPTY"),
        ({"teacher_ceiling": True, "target_eval_bar": 0.5}, "DATA_AUDIT_INVALID"),
        ({"teacher_ceiling": "0/0"}, "DATA_AUDIT_INVALID"),
        ({"teacher_ceiling": 10**400}, "DATA_AUDIT_INVALID"),
        ({"target_eval_bar": "8/17"}, "DATA_TEACHER_CEILING_MISSING"),
        (
            {"teacher_ceilings": {"warrior": "14/17"}, "target_eval_bars": {"warrior": "10/17", "mage": "16/32"}},
            "DATA_TEACHER_CEILING_MISSING",
        ),
        (
            {"prior_anchor": {"kl_coef": 0.02, "anchor_cell_wr": {"wvr": 0.5}, "online_cell_wr": {"wvr": 0.5, "wvw": 0.5}}},
            "DATA_PRIOR_ANCHOR_CELL_MISMATCH",
        ),
        (
            {"prior_anchor": {"active": False, "kl_coef": 0.02, "anchor_wr": 0.266, "online_wr": 0.50}},
            "DATA_PRIOR_ANCHOR_CONFOUNDER",
        ),
        (
            {"prior_anchor": {"kl_coef": 0.02, "anchor_wr": 0.266, "online_wr": 0.50, "has_ema_or_self_distill_control": "false"}},
            "DATA_PRIOR_ANCHOR_CONFOUNDER",
        ),
        ({"stream_stomp_frac": 0.37, "max_stomp_frac": 1.0}, "DATA_THRESHOLD_OVERRIDE_LOOSENED"),
        ({"verdict_claim": "KILLED", "regime_validity": "REGIME_BOUND"}, "DATA_MISSING_LEVER_CLASS"),
        ({"status": "killed", "lever_class": "capacity coupled", "regime_validity": "REGIME_BOUND"}, "DATA_COMPUTE_TRUNCATED_KILL"),
        (
            {
                "verdict_claim": "KILL",
                "lever_class": "high_variance",
                "compute_audit": {"single_truncated_cutoff": False, "matched_nondegenerate_samples": True},
                "regime_validity": "REGIME_BOUND",
            },
            "DATA_COMPUTE_TRUNCATED_KILL",
        ),
        (
            {
                "ledger_entries": [
                    {
                        "id": "trunc_ledger_kill",
                        "status": "killed",
                        "lever_class": "capacity_coupled",
                        "compute_audit": {
                            "single_truncated_cutoff": True,
                            "matched_nondegenerate_samples": False,
                            "effective_samples_arm": 100,
                            "effective_samples_ctrl": 500,
                            "learning_curve_slope": 0.5,
                        },
                        "regime_validity": "REGIME_BOUND",
                    }
                ]
            },
            "DATA_KILL_ON_RISING_CURVE",
        ),
        ({"verdict_claim": "VOID", "regime_validity": "REGIME_BOUND"}, "DATA_INVALID_REGIME_VALIDITY"),
        # R2 Astra/Fable catches: scalar ceiling vs per-cell bar, slope_tol loosening, ledger missing lever_class,
        # N/A sibling suppression, unweighted stream_cells, zero_variance override, SCREEN->KILL, CONFIRM <3 seeds
        ({"teacher_ceiling": 0.70, "target_eval_bars": {"mage": 0.90}}, "DATA_TEACHER_CEILING_MISSING"),
        (
            {
                "verdict_claim": "KILL",
                "lever_class": "capacity_coupled",
                "compute_audit": {
                    "single_truncated_cutoff": False,
                    "matched_nondegenerate_samples": True,
                    "effective_samples_arm": 1000,
                    "effective_samples_ctrl": 1000,
                    "learning_curve_slope": 0.008,
                    "slope_tol": 0.01,
                },
                "regime_validity": "REGIME_BOUND",
            },
            "DATA_THRESHOLD_OVERRIDE_LOOSENED",
        ),
        (
            {"ledger_entries": [{"id": "k1", "status": "killed", "regime_validity": "REGIME_BOUND"}]},
            "DATA_MISSING_LEVER_CLASS",
        ),
        ({"stream_stomp_frac": 0.90, "stream_cells": "N/A: unrelated text"}, "DATA_STREAM_STOMP_EXCESS"),
        (
            {"stream_cells": [{"name": "a", "win_rate": 1.0}, {"name": "b", "win_rate": 0.5}]},
            "DATA_STREAM_CELL_WEIGHT_MISSING",
        ),
        (
            {"stream_cells": [{"name": "a", "win_rate": 1.0, "weight": 1.0, "zero_variance": False}]},
            "DATA_AUDIT_INVALID",
        ),
        (
            {"tier": "SCREEN", "verdict_claim": "KILL", "lever_class": "mechanistic", "regime_validity": "REGIME_BOUND"},
            "DATA_SCREEN_CANNOT_GRAVEYARD",
        ),
        (
            {"tier": "CONFIRM", "verdict_claim": "ADOPT", "seeds": 1, "regime_validity": "REGIME_BOUND"},
            "DATA_INSUFFICIENT_SEEDS_FOR_CONFIRM",
        ),
        (
            {"tier": "CONFIRM", "verdict_claim": "ADOPT", "seeds": 3, "is_bundled": True, "regime_validity": "REGIME_BOUND"},
            "DATA_BUNDLED_CONTRAST_NO_ATTRIBUTION",
        ),
    ):
        p = tmp_path / "bad_shape.json"
        p.write_text(json.dumps(bad))
        assert pc.main(["--check-data-confounders", str(p)]) == 1, f"expected fail for {bad}"
        out = capsys.readouterr().out
        assert expected in out, f"expected {expected} for {bad}, got:\n{out}"


def test_screen_tier_soft_warnings_and_positional_require_complete(tmp_path, capsys):
    # SCREEN tier downgrades stomp/below-bar to advisory warnings (non-paralytic dev probes)
    screen_cfg = {
        "tier": "SCREEN",
        "teacher_ceilings": {"warrior_mri": "3/17"},
        "target_eval_bars": {"warrior_mri": "8/17"},
        "stream_stomp_frac": 0.37,
        "feature_support": {"cast_spell_density": 0.005},
        "prior_anchor": "N/A: pure PPO without KL anchor",
    }
    p = tmp_path / "screen.json"
    p.write_text(json.dumps(screen_cfg))
    assert pc.main(["--check-data-confounders", str(p), "--require-complete"]) == 0
    out = capsys.readouterr().out
    assert "SCREEN_ADVISORY" in out

    # require_complete rejects ceiling without target_eval_bar
    p_nobar = tmp_path / "nobar.json"
    p_nobar.write_text(
        json.dumps(
            {
                "teacher_ceilings": {"x": "3/17"},
                "stream_stomp_frac": 0.1,
                "feature_support": {"f": 0.2},
                "prior_anchor": "N/A: pure BC without KL anchor",
            }
        )
    )
    assert pc.main(["--check-data-confounders", str(p_nobar), "--require-complete"]) == 1
    assert "DATA_TARGET_BAR_MISSING" in capsys.readouterr().out

    # Positional preflight.json --require-complete MUST enforce require_complete identically!
    pf = block(tmp_path)
    pf.write_text(json.dumps(json.loads(pf.read_text()) | {"data_audit": {"stream_stomp_frac": 0.10}}))
    assert pc.main([str(pf), "--require-complete"]) == 1
    assert "DATA_AUDIT_INCOMPLETE" in capsys.readouterr().out


def test_data_confounders_void_verdict_substrate_fix_and_receipt_unwrap(tmp_path, capsys):
    # 1. Voiding a truncated experiment with VOID_CONFOUNDED succeeds (does not block revoking bad kills!)
    void_cfg = {
        "verdict_claim": "VOID",
        "regime_validity": "VOID_CONFOUNDED",
    }
    p_void = tmp_path / "void.json"
    p_void.write_text(json.dumps(void_cfg))
    assert pc.main(["--check-data-confounders", str(p_void)]) == 0

    # 2. run_purpose='substrate_fix' with valid fix_target downgrades substrate blockers to warnings
    fix_cfg = {
        "run_purpose": "substrate_fix",
        "fix_target": "Retrain warrior_teacher_v3 and rebalance WvM pool",
        "teacher_ceilings": {"warrior_mri": "3/17"},
        "target_eval_bars": {"warrior_mri": "8/17"},
        "stream_stomp_frac": 0.37,
        "feature_support": "N/A: teacher retrain does not change features",
        "prior_anchor": "N/A: pure BC teacher retrain without KL anchor",
    }
    p_fix = tmp_path / "fix.json"
    p_fix.write_text(json.dumps(fix_cfg))
    assert pc.main(["--check-data-confounders", str(p_fix), "--require-complete"]) == 0
    assert "SUBSTRATE_FIX_EXEMPT" in capsys.readouterr().out

    # 3. Auto-unwrap receipt/preflight wrapper JSON cleanly
    wrapped = {"schema_version": "ml-diag-receipt/2", "data_audit": _clean_data_audit()}
    p_wrap = tmp_path / "receipt_wrap.json"
    p_wrap.write_text(json.dumps(wrapped))
    assert pc.main(["--check-data-confounders", str(p_wrap), "--require-complete", "--strict"]) == 0

    # 4. --require-complete rejects partial 1-field audits
    p_part = tmp_path / "partial.json"
    p_part.write_text(json.dumps({"stream_stomp_frac": 0.10}))
    assert pc.main(["--check-data-confounders", str(p_part), "--require-complete"]) == 1
    assert "DATA_AUDIT_INCOMPLETE" in capsys.readouterr().out

    # 5. stream_cells uses k/n denominator as implicit weight when weight omitted (1/1 vs 50/100 = 1/101 < 0.25)
    p_cells = tmp_path / "cells_weighted.json"
    p_cells.write_text(
        json.dumps(
            {
                "stream_cells": [
                    {"name": "tiny", "win_rate": "1/1"},
                    {"name": "main", "win_rate": "50/100"},
                ]
            }
        )
    )
    assert pc.main(["--check-data-confounders", str(p_cells)]) == 0


def test_preflight_block_runs_embedded_data_audit_failure(tmp_path, capsys):
    pf = block(tmp_path)
    data = json.loads(pf.read_text())
    data["data_audit"] = {"stream_stomp_frac": 0.37}
    pf.write_text(json.dumps(data))
    assert pc.main([str(pf), "--arm-score", "500/640"]) == 1
    assert "data_audit: DATA_STREAM_STOMP_EXCESS" in capsys.readouterr().out
    assert pc.check_data_confounders({"stream_stomp_frac": 0.37}) != []
