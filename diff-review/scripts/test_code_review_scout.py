"""The scout's default reviewers stay on subscriptions and on current models."""

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "code_review_scout", Path(__file__).with_name("code-review-scout.py")
)
scout = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scout)


def test_only_sol_api_is_metered():
    # Until 2026-12-21 --both ran `-p google`, which billed the API at every `high` closeout.
    metered = {
        name
        for name, cfg in scout.PROVIDERS.items()
        if "--subscription" not in cfg["model_flag"].split()
    }
    assert metered == {"sol-api"}


def test_both_runs_astra_and_opus():
    models = [scout.PROVIDERS[name]["model_flag"].split()[-1] for name in scout.BOTH]
    assert models == ["gpt-6.3-astra", "claude-opus-5-6"]


def test_llmx_times_out_before_the_scout_kills_it():
    for cfg in scout.PROVIDERS.values():
        flags = cfg["extra"].split()
        assert scout.dispatch_limit(cfg) > int(flags[flags.index("--timeout") + 1])
