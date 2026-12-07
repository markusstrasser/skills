#!/usr/bin/env python3
"""Check an ml-ladder preflight block.

Exit 0: every row is filled, holds a passing value and names a file that exists. Without
        --arm-score or a pass_bar it says the trivial policies were not compared.
Exit 1: a row is missing, empty, or names a file that does not exist; the positive control scored
        zero; a seed replay differed; two distinguishable states gave the same input; train and
        held-out share a group; or the score came from another regime than the deployed one.
Exit 2: the rows are complete, but a trivial policy reaches the arm's score or the pass bar, so
        the panel cannot show skill.

Scores are "k/n" strings (wins out of fights, correct out of items). Artifact paths are relative
to the preflight file.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from data_audit_lib import (  # noqa: E402
    VALID_REGIME_TAGS,
    audit_data_confounders_split,
)

ROWS = {
    "positive_control": ("what", "score", "artifact"),
    "reachable": ("policy_that_passes", "key_event_chance", "artifact"),
    "smallest": ("sub_skills", "task", "result", "artifact"),
    "replay": ("same_seed_identical", "same_code_pair", "artifact"),
    "held_out": ("split_unit", "shared_groups", "prior_use", "artifact"),
    "inputs": (
        "states_differ",
        "temporal_reachable",
        "zero_variance_columns",
        "artifact",
    ),
    "regime": ("scored_in", "matches_deployment", "artifact"),
    "watched": ("saw", "artifact"),
}
TRIVIAL_FIELDS = ("policy", "score", "artifact")

TEMPLATE = {
    "question": "what this run is meant to show, in one sentence",
    "panel": "the opponents, seeds and split every arm and trivial policy is scored on",
    "pass_bar": "k/n a result must reach to be reported as a pass, or null",
    "positive_control": {"what": "", "score": "k/n", "artifact": ""},
    "trivial": [
        {"policy": "constant", "score": "k/n", "artifact": ""},
        {"policy": "blind", "score": "k/n", "artifact": ""},
        {"policy": "random", "score": "k/n", "artifact": ""},
    ],
    "reachable": {"policy_that_passes": "", "key_event_chance": "", "artifact": ""},
    "smallest": {"sub_skills": [], "task": "", "result": "", "artifact": ""},
    "replay": {
        "same_seed_identical": None,
        "same_code_pair": "k/n vs k/n",
        "artifact": "",
    },
    "held_out": {
        "split_unit": "",
        "shared_groups": None,
        "prior_use": "",
        "artifact": "",
    },
    "inputs": {
        "states_differ": None,
        "temporal_reachable": None,
        "zero_variance_columns": [],
        "artifact": "",
    },
    "regime": {
        "scored_in": "the pipeline, state length and inputs the score came from",
        "matches_deployment": None,
        "artifact": "",
    },
    "watched": {"saw": "", "artifact": ""},
    "data_audit": {
        "run_purpose": "contrast",
        "teacher_ceilings": {"slice": "k/n"},
        "target_eval_bars": {"slice": "k/n"},
        "stream_stomp_frac": None,
        "feature_support": {"key_feature": {"density": None, "lever": ""}},
        "action_support": {"key_action": {"offered_wakes": None, "reachable": None}},
        "prior_anchor": "N/A: state why no prior/KL anchor applies, or pass anchor_cell_wr/online_cell_wr",
        "regime_validity": "REGIME_BOUND",
    },
}


def parse_score(text: object) -> tuple[int, int]:
    """Read "k/n"; raise ValueError on anything else."""
    if not isinstance(text, str) or "/" not in text:
        raise ValueError(f"score {text!r} is not k/n")
    k, n = text.replace(" ", "").split("/", 1)
    wins, total = int(k), int(n)
    if total <= 0 or not 0 <= wins <= total:
        raise ValueError(f"score {text!r} is not a count out of a positive total")
    return wins, total


def within_noise(arm: tuple[int, int], other: tuple[int, int]) -> bool:
    """True when the arm's rate is less than two standard errors above the other's."""
    p1, p2 = arm[0] / arm[1], other[0] / other[1]
    se = math.sqrt(p1 * (1 - p1) / arm[1] + p2 * (1 - p2) / other[1])
    return p1 - p2 < 2 * se or p1 <= p2


def empty(value: object) -> bool:
    return value is None or value == "" or value == "k/n"


def audit_rl_objective_split(cfg: dict) -> tuple[list[str], list[str]]:
    """Separate payoff errors from empirical warnings about the training regime."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(cfg, dict):
        return ["RL_OBJECTIVE_INVALID: expected an objective object"], []
    required = ("r_win", "r_loss", "r_timeout", "gamma", "fast_steps", "horizon_steps")
    missing = [k for k in required if cfg.get(k) is None]
    if missing:
        return [f"RL_OBJECTIVE_INCOMPLETE: missing {', '.join(missing)}"], []

    try:
        r_win, r_loss, r_timeout, gamma = (float(cfg[key]) for key in required[:4])
        fast_steps = int(cfg["fast_steps"])
        horizon_steps = int(cfg["horizon_steps"])
    except (TypeError, ValueError, OverflowError):
        return ["RL_OBJECTIVE_INVALID: payoffs, discount and step counts must be numeric"], []
    if not all(math.isfinite(value) for value in (r_win, r_loss, r_timeout)):
        return ["RL_OBJECTIVE_INVALID: terminal payoffs must be finite"], []
    if not (0.0 < gamma <= 1.0):
        errors.append(f"RL_OBJECTIVE_INVALID: gamma={gamma} must be in (0, 1]")
        return errors, warnings
    if fast_steps <= 0 or horizon_steps <= fast_steps:
        errors.append(
            f"RL_OBJECTIVE_INVALID: require 0 < fast_steps ({fast_steps}) < horizon_steps ({horizon_steps})"
        )
        return errors, warnings

    v_win_fast = (gamma**fast_steps) * r_win
    v_lose_fast = (gamma**fast_steps) * r_loss
    v_lose_late = (gamma**horizon_steps) * r_loss
    v_timeout = (gamma**horizon_steps) * r_timeout

    # Cancel the common positive fast discount before comparing. An absolute
    # epsilon on discounted values can reject a strictly better win at small scales.
    late_discount = gamma ** (horizon_steps - fast_steps)
    if r_win <= max(late_discount * r_timeout, r_loss):
        errors.append(
            f"RL_ORDER_INVERSION: V_win_fast({v_win_fast:+.4f}) does not strictly beat "
            f"max(V_timeout={v_timeout:+.4f}, V_lose_fast={v_lose_fast:+.4f})"
        )

    allow_stall = bool(cfg.get("allow_stall_incentive", False))
    if not allow_stall and ((gamma < 1.0 and r_loss < 0.0) or r_timeout > r_loss):
        errors.append(
            f"RL_STALL_INVERSION: V_timeout(T={horizon_steps})={v_timeout:+.4f}, "
            f"V_lose_late={v_lose_late:+.4f} vs V_lose_fast(t={fast_steps})={v_lose_fast:+.4f} "
            f"(gamma={gamma}, r_loss={r_loss}, r_timeout={r_timeout}) — losing policies are paid "
            "to stall or delay death; use non-negative [0, 1] payoffs (r_loss=0, r_timeout<=0) "
            "or gamma=1.0 with r_timeout<=r_loss"
        )

    if r_timeout < r_loss - 0.15 and v_timeout < v_lose_fast - 0.15:
        errors.append(
            f"RL_SUICIDE_INVERSION: r_timeout={r_timeout} is far below r_loss={r_loss} "
            f"(V_timeout={v_timeout:+.4f} vs V_lose_fast={v_lose_fast:+.4f}) — incentivizes feeding "
            "to avoid long fights"
        )

    if bool(cfg.get("dense_proxy_active", False)):
        cal = cfg.get("proxy_sign_cal")
        if cal is None or float(cal) < 0.65:
            warnings.append(
                f"RL_PROXY_UNCALIBRATED: dense/short-horizon proxy active with "
                f"proxy_sign_cal={cal!r} (< 0.65 terminal sign agreement)"
            )

    kl_sum = float(cfg.get("anchor_kl", 0.0)) + float(cfg.get("ema_kl", 0.0))
    ent_end = cfg.get("ent_end")
    if (
        kl_sum >= 0.08
        and ent_end is not None
        and float(ent_end) <= 0.001
        and bool(cfg.get("multi_head_actions", False))
        and not bool(cfg.get("per_head_entropy_floor", False))
    ):
        warnings.append(
            f"RL_BC_TETHER_ENTROPY_COLLAPSE: anchor_kl+ema_kl={kl_sum:.3f} with ent_end={ent_end} "
            "on multi-head actions without per_head_entropy_floor risks dead-action collapse & BC pinning"
        )

    top_adv_frac = float(cfg.get("top_adv_frac", 1.0))
    sil_coef = float(cfg.get("sil_coef", 0.0))
    if top_adv_frac < 0.6 and sil_coef > 0.0:
        warnings.append(
            f"RL_TRUNCATED_SIL_STARVATION: top_adv_frac={top_adv_frac} combined with "
            f"sil_coef={sil_coef} concentrates gradients on early-luck spikes and starves 0%-WR slices"
        )

    mem_steps = cfg.get("memory_window_steps")
    step_dt_s = cfg.get("median_step_dt_s")
    domain_horizon_s = cfg.get("domain_key_horizon_s")
    if (
        mem_steps is not None
        and step_dt_s is not None
        and domain_horizon_s is not None
        and not bool(cfg.get("has_persistent_state", False))
    ):
        eff_mem_s = float(mem_steps) * float(step_dt_s)
        req_s = float(domain_horizon_s)
        if eff_mem_s < req_s - 1e-6:
            warnings.append(
                f"RL_MEMORY_HORIZON_GAP: effective_memory_s={eff_mem_s:.1f}s "
                f"({int(mem_steps)} steps × {float(step_dt_s):.3f}s) < "
                f"domain_key_horizon_s={req_s:.1f}s without persistent state — "
                "unpersisted events older than effective_memory_s have zero gradient"
            )

    return errors, warnings


def check_rl_objective(cfg: dict, *, include_warnings: bool = False) -> list[str]:
    errors, warnings = audit_rl_objective_split(cfg)
    return errors + warnings if include_warnings else errors


def check_data_confounders(
    cfg: dict, *, include_warnings: bool = False, require_complete: bool = False
) -> list[str]:
    errors, warnings = audit_data_confounders_split(cfg, require_complete=require_complete)
    return errors + warnings if include_warnings else errors


def check(
    block: dict, base: Path, arm_score: str | None, *, require_complete: bool = False
) -> tuple[list[str], list[str], int, list[str]]:
    """Return problems, trivial matches, comparison count and objective warnings."""
    problems: list[str] = []
    for key in ("question", "panel"):
        if empty(block.get(key)) or block.get(key) == TEMPLATE[key]:
            problems.append(f"{key}: not filled")

    def need_file(row: str, path: object) -> None:
        if empty(path):
            problems.append(f"{row}: no artifact named")
        elif not (base / str(path)).exists():
            problems.append(f"{row}: artifact {path} does not exist")

    for row, fields in ROWS.items():
        entry = block.get(row)
        if not isinstance(entry, dict):
            problems.append(f"{row}: row missing")
            continue
        for field in fields:
            if field not in entry or (
                field != "zero_variance_columns" and empty(entry[field])
            ):
                problems.append(f"{row}.{field}: not filled")
        need_file(row, entry.get("artifact"))

    for row, field, want, meaning in (
        (
            "replay",
            "same_seed_identical",
            True,
            "one seed replayed must give the same trajectory",
        ),
        (
            "inputs",
            "states_differ",
            True,
            "two states a player tells apart must give different inputs",
        ),
        (
            "inputs",
            "temporal_reachable",
            (True, "stateless"),
            "sequential models must propagate past events into memory/logits (or declare 'stateless')",
        ),
        (
            "held_out",
            "shared_groups",
            0,
            "train and held-out must share no source group",
        ),
        (
            "regime",
            "matches_deployment",
            True,
            "score in the pipeline the model will run in",
        ),
    ):
        entry = block.get(row)
        if isinstance(entry, dict) and not empty(entry.get(field)):
            value = entry[field]
            allowed = want if isinstance(want, tuple) else (want,)
            if not any(type(value) is type(ok) and value == ok for ok in allowed):
                problems.append(f"{row}.{field} is {value!r}: {meaning}")

    control = block.get("positive_control", {})
    if isinstance(control, dict) and not empty(control.get("score")):
        try:
            if parse_score(control["score"])[0] == 0:
                problems.append(
                    "positive_control: scored zero, so a zero elsewhere reads the harness"
                )
        except ValueError as err:
            problems.append(f"positive_control: {err}")

    trivial = block.get("trivial")
    scored: list[tuple[str, tuple[int, int]]] = []
    if not isinstance(trivial, list) or not trivial:
        problems.append("trivial: no trivial policy scored")
    else:
        for i, entry in enumerate(trivial):
            name = entry.get("policy", f"#{i}") if isinstance(entry, dict) else f"#{i}"
            if not isinstance(entry, dict) or any(
                empty(entry.get(f)) for f in TRIVIAL_FIELDS
            ):
                problems.append(f"trivial[{name}]: not filled")
                continue
            need_file(f"trivial[{name}]", entry["artifact"])
            try:
                scored.append((name, parse_score(entry["score"])))
            except ValueError as err:
                problems.append(f"trivial[{name}]: {err}")

    matches: list[str] = []
    bars: list[tuple[str, tuple[int, int]]] = []
    for label, text in (
        ("the arm", arm_score),
        ("the pass bar", block.get("pass_bar")),
    ):
        if empty(text):
            continue
        try:
            bars.append((label, parse_score(text)))
        except ValueError as err:
            problems.append(f"{label}: {err}")
    for name, score in scored:
        for label, bar in bars:
            if within_noise(bar, score):
                matches.append(
                    f"trivial policy '{name}' at {score[0]}/{score[1]} reaches {label} "
                    f"at {bar[0]}/{bar[1]}: the panel cannot show skill; change the task, "
                    "panel or opponent"
                )
    rl_obj = block.get("rl_objective")
    warnings: list[str] = []
    if rl_obj is not None:
        errors, obj_warnings = audit_rl_objective_split(rl_obj)
        problems.extend(f"rl_objective: {msg}" for msg in errors)
        warnings.extend(obj_warnings)

    data_audit = block.get("data_audit")
    if data_audit is not None:
        d_errors, d_warnings = audit_data_confounders_split(
            data_audit, require_complete=require_complete
        )
        problems.extend(f"data_audit: {msg}" for msg in d_errors)
        warnings.extend(d_warnings)

    return problems, matches, len(bars), warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("preflight", nargs="?", type=Path, help="preflight.json")
    parser.add_argument("--arm-score", help="the trained arm's k/n on the same panel")
    parser.add_argument("--template", action="store_true", help="print an empty block")
    parser.add_argument(
        "--check-objective",
        type=Path,
        help="audit a standalone RL objective/config JSON file for reward/discount/collapse traps",
    )
    parser.add_argument(
        "--check-data-confounders",
        type=Path,
        help="audit a standalone data_audit JSON (or receipt/preflight containing data_audit) for confounders",
    )
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Require all 4 pre-launch data_audit pillars (or explicit 'N/A: <reason>')",
    )
    parser.add_argument("--strict", action="store_true", help="Fail on empirical diagnostic warnings too")
    args = parser.parse_args(argv)
    if args.template:
        print(json.dumps(TEMPLATE, indent=2))
        return 0
    if args.check_objective is not None and args.check_data_confounders is not None:
        parser.error("pass at most one of --check-objective or --check-data-confounders")
    if args.check_objective is not None:
        obj = json.loads(args.check_objective.read_text())
        problems, warnings = audit_rl_objective_split(obj)
    elif args.check_data_confounders is not None:
        obj = json.loads(args.check_data_confounders.read_text())
        problems, warnings = audit_data_confounders_split(
            obj, require_complete=args.require_complete
        )
    else:
        if args.preflight is None:
            parser.error("name the preflight file, or pass --template")
        block = json.loads(args.preflight.read_text())
        problems, matches, compared, warnings = check(
            block,
            args.preflight.resolve().parent,
            args.arm_score,
            require_complete=args.require_complete,
        )
    for line in warnings:
        print(f"! [DIAGNOSTIC-WARN] {line}")
    for line in problems:
        print(f"✗ {line}")
    if args.check_objective is not None:
        if not problems and not warnings:
            print("✓ rl_objective clean")
        return int(bool(problems or (args.strict and warnings)))
    if args.check_data_confounders is not None:
        if not problems and not warnings:
            print("✓ data_audit clean")
        return int(bool(problems or (args.strict and warnings)))
    for line in matches:
        print(f"! {line}")
    if problems or (args.strict and warnings):
        return 1
    if matches:
        return 2
    if not compared:
        print("✓ rows complete")
        print("! trivial policies NOT compared: pass --arm-score k/n or set pass_bar")
        return 0
    print(
        f"✓ preflight complete: {len(block['trivial'])} trivial policies below the arm or the bar"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
