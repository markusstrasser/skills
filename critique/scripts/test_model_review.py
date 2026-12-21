from __future__ import annotations

import importlib.util
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch, MagicMock

SCRIPT_DIR = Path(__file__).resolve().parent
MODEL_REVIEW_PATH = SCRIPT_DIR / "model-review.py"
SPEC = importlib.util.spec_from_file_location("model_review_script", MODEL_REVIEW_PATH)
assert SPEC is not None and SPEC.loader is not None
model_review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model_review)


@contextlib.contextmanager
def patched_llmx_chat(mock_chat):
    with (
        patch.object(model_review.dispatch_core, "_LLMX_CHAT", mock_chat),
        patch.object(model_review.dispatch_core, "_LLMX_VERSION", "test"),
    ):
        yield


class ModelReviewDispatchTest(unittest.TestCase):
    def test_llmx_reexec_checks_the_environment_when_interpreters_share_a_binary(self):
        import sys

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tool_env = root / ".local/share/uv/tools/llmx"
            caller_env = root / "research/.venv"
            binary = root / "system-python"
            binary.touch()
            for env in (tool_env, caller_env):
                (env / "bin").mkdir(parents=True)
                (env / "bin/python3").symlink_to(binary)
            for env in (caller_env, tool_env):
                with (
                    self.subTest(env=env.name), patch.dict(sys.modules, {"llmx": None}),
                    patch.object(Path, "home", return_value=root),
                    patch.object(sys, "prefix", str(env)),
                    patch.object(sys, "executable", str(env / "bin/python3")),
                    patch.object(os, "execv") as restart,
                ):
                    model_review._reexec_under_llmx_python_if_needed()
                    if env == caller_env:
                        self.assertEqual(restart.call_args.args[0] if restart.called else None,
                                         str(tool_env / "bin/python3"))
                    else:
                        restart.assert_not_called()

    def test_cross_talk_forwards_explicit_claude_api(self):
        with patch.object(model_review, 'dispatch', return_value={}) as call:
            model_review.dispatch_cross_talk(self.review_dir, self.ctx_files, ['claude'], 'review', False, claude_api=True)
        self.assertTrue(call.call_args.kwargs['claude_api'])

    def test_claude_api_preflight_rejects_axis_without_claude(self):
        with patch('sys.argv', ['model-review.py', '--preflight', '--claude-api', '--axes', 'correctness']), patch.object(model_review, 'run_preflight') as probe:
            with self.assertRaises(SystemExit) as error:
                model_review.main()
        self.assertEqual(error.exception.code, 2)
        probe.assert_not_called()

    def test_claude_api_preflight_is_dry_and_keeps_gpt_probe(self):
        calls = []
        def fake_run(args, **kwargs):
            calls.append(args)
            if args[1] == 'info':
                payload = {}
            elif args[1] == 'probe':
                self.assertIn('gpt-6.3-astra', args)
                payload = {'verdict': 'available'}
            elif '--auth' in args:
                self.assertIn('--dry-run', args)
                self.assertIn('anthropic-direct', args)
                payload = {'auth': 'api', 'provider': 'anthropic-direct', 'transport': 'anthropic-direct-api', 'model': 'claude-opus-5-6'}
            else:
                self.assertIn('gpt-6.3-astra', args)
                payload = {'auth': 'subscription', 'transport': 'codex-cli'}
            return subprocess.CompletedProcess(args, 0, json.dumps(payload), '')
        with patch('shutil.which', return_value='/fake/llmx'), patch.object(subprocess, 'run', side_effect=fake_run):
            self.assertEqual(model_review.run_preflight(self.review_dir, claude_api=True), 0)
        receipt = json.loads((self.review_dir/'.model-review/preflight-latest.json').read_text())
        self.assertEqual(receipt['claude_api_route']['live_entitlement'], 'NOT_PROBED')
        self.assertEqual(sum(args[1] == 'probe' for args in calls), 1)

    def test_claude_api_preflight_refuses_wrong_route_before_probe(self):
        with patch('shutil.which', return_value='/fake/llmx'), patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{"auth":"api","provider":"anthropic","transport":"anthropic-api"}', '')) as call:
            self.assertEqual(model_review.run_preflight(self.review_dir, claude_api=True), 1)
        self.assertEqual(call.call_count, 1)

    def test_claude_api_rejects_explicit_claude_entitlement_probe(self):
        with patch('sys.argv', ['model-review.py', '--preflight', '--claude-api', '--preflight-subscription-model', 'claude-opus-5-6']), patch.object(model_review, 'run_preflight') as probe:
            with self.assertRaises(SystemExit) as error:
                model_review.main()
        self.assertEqual(error.exception.code, 2)
        probe.assert_not_called()

    def test_explicit_claude_api_only_and_no_limit_fallback(self):
        self.ctx_files['claude'] = self.ctx_files['formal']
        calls = []
        def fake_dispatch(**kwargs):
            calls.append(kwargs)
            return MagicMock(status='quota', error_message='monthly limit', latency=0,
                             error_type='quota', retryable=False, error_path=None)
        with patch.object(model_review.dispatch_core, 'dispatch', side_effect=fake_dispatch):
            result = model_review.dispatch(self.review_dir, self.ctx_files, ['claude', 'formal'],
                                           'review', False, claude_api=True)
        self.assertEqual(len(calls), 2)
        by_profile = {call['profile']: call for call in calls}
        self.assertIn('claude_direct_review', by_profile)
        self.assertEqual(model_review.dispatch_core.PROFILES['claude_direct_review'].auth, 'api')
        self.assertIsNone(by_profile['formal_review'].get('auth'))
        self.assertEqual(result['claude']['exit_code'], 1)
        self.assertEqual(result['claude']['requested_auth'], 'api')

    def test_claude_default_keeps_subscription_profile(self):
        self.ctx_files['claude'] = self.ctx_files['formal']
        result_stub = MagicMock(status='quota', error_message='limit', latency=0,
                               error_type='quota', retryable=False, error_path=None)
        with patch.object(model_review.dispatch_core, 'dispatch', return_value=result_stub) as call:
            model_review.dispatch(self.review_dir, self.ctx_files, ['claude'], 'review', False)
        self.assertIsNone(call.call_args.kwargs.get('auth'))
        self.assertEqual(model_review.dispatch_core.PROFILES['claude_review'].auth, 'subscription')

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.review_dir = Path(self.temp_dir.name)
        self.ctx_files = {}
        for axis in ("arch", "formal", "domain"):
            ctx = self.review_dir / f"{axis}-context.md"
            ctx.write_text("context")
            self.ctx_files[axis] = ctx

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_dispatch_calls_both_models_and_writes_output(self) -> None:
        call_log: list[dict] = []

        def mock_chat(**kwargs):
            call_log.append(kwargs)
            resp = MagicMock()
            resp.content = f"output for {kwargs.get('model', '?')}"
            resp.latency = 1.0
            return resp

        with patched_llmx_chat(mock_chat):
            result = model_review.dispatch(
                self.review_dir,
                self.ctx_files,
                ["arch", "formal"],
                "Review this",
                has_governance=False,
            )

        self.assertEqual(result["arch"]["exit_code"], 0)
        self.assertGreater(result["arch"]["size"], 0)
        self.assertEqual(result["formal"]["exit_code"], 0)
        self.assertGreater(result["formal"]["size"], 0)
        # Both models called
        models_called = {c["model"] for c in call_log}
        self.assertIn(model_review.GEMINI_PRIMARY_MODEL, models_called)
        self.assertTrue(any("gpt-6.3-astra" in m for m in models_called), models_called)

    def test_dispatch_preserves_same_model_profiles(self) -> None:
        """Astra correctness must not inherit formal's API billing and high effort."""
        from types import SimpleNamespace

        self.ctx_files["correctness"] = self.ctx_files["formal"]
        calls = []

        def mock_chat(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(content="mock review", latency=0.01, usage={})

        with patched_llmx_chat(mock_chat):
            result = model_review.dispatch(
                self.review_dir, self.ctx_files, ["correctness", "formal"],
                "Review the profile contract", has_governance=False,
            )

        self.assertEqual(len(calls), 2)
        self.assertEqual({c["model"] for c in calls}, {"gpt-6.3-astra"})
        self.assertEqual(
            {(c["auth"], c["reasoning_effort"]) for c in calls},
            {("subscription", "medium"), ("api", "high")},
        )
        for axis, profile_name in (("correctness", "gpt_general"), ("formal", "formal_review")):
            self.assertEqual(result[axis]["exit_code"], 0)
            meta = json.loads((self.review_dir / f"{axis}-output.meta.json").read_text())
            profile = model_review.dispatch_core.PROFILES[profile_name]
            self.assertEqual(meta["requested_profile"], profile_name)
            self.assertEqual(meta["auth"], profile.auth)
            self.assertEqual(meta["resolved_kwargs"]["reasoning_effort"], profile.reasoning_effort)

    def test_agy_quota_failure_preserves_the_selected_reviewer(self) -> None:
        profiles = model_review.dispatch_core.PROFILES
        profile = model_review.replace(profiles["deep_review"], provider="agy", auth="subscription")
        unavailable = MagicMock(side_effect=RuntimeError("429 RESOURCE_EXHAUSTED"))
        with patch.dict(profiles, {"deep_review": profile}), patched_llmx_chat(unavailable):
            result = model_review.dispatch(self.review_dir, self.ctx_files, ["arch"], "Review", False)
        unavailable.assert_called_once()
        self.assertNotEqual(result["arch"]["exit_code"], 0)
        self.assertNotIn("fallback_reason", result["arch"])

    def test_dispatch_falls_back_after_gemini_rate_limit(self) -> None:
        call_count = {"arch": 0}

        def mock_chat(**kwargs):
            model = kwargs.get("model", "")
            if model == model_review.GEMINI_PRIMARY_MODEL and call_count["arch"] == 0:
                call_count["arch"] += 1
                raise Exception("503 resource_exhausted")
            if model == model_review.GEMINI_FALLBACK_MODEL:
                resp = MagicMock()
                resp.content = "fallback output"
                resp.latency = 0.5
                return resp
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 1.0
            return resp

        with patched_llmx_chat(mock_chat):
            result = model_review.dispatch(
                self.review_dir,
                self.ctx_files,
                ["arch", "formal"],
                "Review this",
                has_governance=False,
            )

        # arch should have fallen back to the declared cross-provider profile.
        self.assertEqual(result["arch"]["model"], model_review.GEMINI_FALLBACK_MODEL)
        self.assertEqual(result["arch"]["fallback_reason"], "gemini_rate_limit")
        self.assertGreater(result["arch"]["size"], 0)
        # formal should succeed normally
        self.assertEqual(result["formal"]["exit_code"], 0)
        fallback_meta = json.loads((self.review_dir / "arch-output.meta.json").read_text())
        self.assertEqual(fallback_meta["requested_profile"], "gpt_general")
        self.assertEqual(fallback_meta["auth"], "subscription")
        self.assertEqual(fallback_meta["resolved_kwargs"]["reasoning_effort"], "medium")

    def test_dispatch_plain_429_stays_gemini_rate_limit_not_spend_cap(self) -> None:
        call_count = {"arch": 0}

        def mock_chat(**kwargs):
            model = kwargs.get("model", "")
            if model == model_review.GEMINI_PRIMARY_MODEL and call_count["arch"] == 0:
                call_count["arch"] += 1
                raise Exception("429 Too Many Requests")
            if model == model_review.GEMINI_FALLBACK_MODEL:
                resp = MagicMock()
                resp.content = "fallback output"
                resp.latency = 0.5
                return resp
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 1.0
            return resp

        # 2026-10-20 negative control: an ordinary 429 is not a spending-cap stop.
        stderr = io.StringIO()
        with patched_llmx_chat(mock_chat), contextlib.redirect_stderr(stderr):
            result = model_review.dispatch(
                self.review_dir,
                self.ctx_files,
                ["arch", "formal"],
                "Review this",
                has_governance=False,
            )

        # arch should have fallen back to the declared cross-provider profile.
        self.assertEqual(result["arch"]["model"], model_review.GEMINI_FALLBACK_MODEL)
        self.assertEqual(result["arch"]["fallback_reason"], "gemini_rate_limit")
        self.assertNotIn("[DEGRADED]", stderr.getvalue())
        self.assertIn("hit Gemini rate limits", stderr.getvalue())
        self.assertGreater(result["arch"]["size"], 0)
        # formal should succeed normally
        self.assertEqual(result["formal"]["exit_code"], 0)
        fallback_meta = json.loads((self.review_dir / "arch-output.meta.json").read_text())
        self.assertEqual(fallback_meta["requested_profile"], "gpt_general")
        self.assertEqual(fallback_meta["auth"], "subscription")
        self.assertEqual(fallback_meta["resolved_kwargs"]["reasoning_effort"], "medium")

    def test_dispatch_falls_back_after_gemini_spend_cap_degraded(self) -> None:
        # 2026-10-20 incident: Gemini monthly spending cap must be labelled, not rate_limit.
        call_count = {"arch": 0}

        def mock_chat(**kwargs):
            model = kwargs.get("model", "")
            if model == model_review.GEMINI_PRIMARY_MODEL and call_count["arch"] == 0:
                call_count["arch"] += 1
                raise Exception("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Your project has exceeded its monthly spending cap. Please go to AI Studio at https://ai.studio/spend to manage your project spend cap.', 'status': 'RESOURCE_EXHAUSTED'}}")
            if model == model_review.GEMINI_FALLBACK_MODEL:
                resp = MagicMock()
                resp.content = "fallback output"
                resp.latency = 0.5
                return resp
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 1.0
            return resp

        with patched_llmx_chat(mock_chat):
            result = model_review.dispatch(
                self.review_dir,
                self.ctx_files,
                ["arch", "formal"],
                "Review this",
                has_governance=False,
            )

        # arch should have fallen back to the declared cross-provider profile.
        self.assertEqual(result["arch"]["model"], model_review.GEMINI_FALLBACK_MODEL)
        self.assertEqual(result["arch"]["fallback_reason"], "gemini_spend_cap")
        self.assertGreater(result["arch"]["size"], 0)
        # formal should succeed normally
        self.assertEqual(result["formal"]["exit_code"], 0)
        fallback_meta = json.loads((self.review_dir / "arch-output.meta.json").read_text())
        self.assertEqual(fallback_meta["requested_profile"], "gpt_general")
        self.assertEqual(fallback_meta["auth"], "subscription")
        self.assertEqual(fallback_meta["resolved_kwargs"]["reasoning_effort"], "medium")

    def test_collect_dispatch_failures_flags_zero_byte_outputs(self) -> None:
        dispatch_result = {
            "review_dir": str(self.review_dir),
            "axes": ["formal"],
            "queries": 1,
            "elapsed_seconds": 1.0,
            "formal": {
                "label": "Formal",
                "model": "gpt-6.2-sol",
                "requested_model": "gpt-6.2-sol",
                "exit_code": 0,
                "size": 0,
                "output": str(self.review_dir / "formal-output.md"),
                "stderr": "[llmx:WARN] 0-byte output",
            },
        }
        failures = model_review.collect_dispatch_failures(dispatch_result, self.ctx_files)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["axis"], "formal")
        self.assertEqual(failures[0]["failure_reason"], "empty_output")

    def test_fingerprint_merge_detects_similar_findings(self) -> None:
        """The Jaccard keyword merge should detect findings about the same issue."""
        f1 = {
            "title": "Missing null check in parse_config",
            "file": "config.py",
            "description": "parse_config does not handle None input",
            "confidence": 0.8,
            "category": "bug",
            "severity": "high",
            "fix": "add guard",
            "line": 0,
        }
        f2 = {
            "title": "parse_config crashes on null input",
            "file": "config.py",
            "description": "Null input causes AttributeError in parse_config",
            "confidence": 0.7,
            "category": "bug",
            "severity": "high",
            "fix": "validate input",
            "line": 0,
        }
        # Simulate what extract_claims merge does
        import re

        def _fp(f):
            text = f"{f.get('title', '')} {f.get('file', '')} {f.get('description', '')[:200]}"
            words = set(re.findall(r"[a-z_]{4,}", text.lower()))
            words -= {
                "this",
                "that",
                "with",
                "from",
                "should",
                "could",
                "would",
                "does",
                "have",
                "will",
                "also",
                "been",
            }
            return words

        fp1, fp2 = _fp(f1), _fp(f2)
        jaccard = len(fp1 & fp2) / len(fp1 | fp2)
        threshold = model_review.CROSS_MODEL_JACCARD_THRESHOLD
        self.assertGreater(
            jaccard,
            threshold,
            f"Expected Jaccard > {threshold} (production merge threshold), got {jaccard:.2f}",
        )


class SchemaTransformTest(unittest.TestCase):
    def test_add_additional_properties_to_nested_objects(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {"type": "object", "properties": {"name": {"type": "string"}}},
                }
            },
        }
        result = model_review._add_additional_properties(schema)
        self.assertFalse(result["additionalProperties"])
        self.assertFalse(result["properties"]["items"]["items"]["additionalProperties"])
        # Original not mutated
        self.assertNotIn("additionalProperties", schema)

    def test_strip_additional_properties_from_nested_objects(self) -> None:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "items": {
                    "type": "array",
                    "items": {"type": "object", "additionalProperties": False, "properties": {}},
                }
            },
        }
        result = model_review._strip_additional_properties(schema)
        self.assertNotIn("additionalProperties", result)
        self.assertNotIn("additionalProperties", result["properties"]["items"]["items"])
        # Original not mutated
        self.assertIn("additionalProperties", schema)

    def test_finding_schema_roundtrips_both_providers(self) -> None:
        """The canonical FINDING_SCHEMA should be valid after both transforms."""
        oai = model_review._add_additional_properties(model_review.FINDING_SCHEMA)
        self.assertFalse(oai["additionalProperties"])
        self.assertFalse(oai["properties"]["findings"]["items"]["additionalProperties"])

        google = model_review._strip_additional_properties(model_review.FINDING_SCHEMA)
        self.assertNotIn("additionalProperties", google)


# What llmx says when a Claude safety classifier stops a call, by refusal category.
LLMX_REFUSALS = {
    "bio": "safety classifier stopped claude-opus-5-6 (category=bio); "
           "benign work can go to -m claude-opus-5 by exact id",
    "cryptanalysis": "safety classifier stopped claude-opus-5-6 (category=cryptanalysis); "
                     "benign work can go to -m claude-opus-5-5 by exact id",
    "cyber": "safety classifier stopped claude-opus-5-6 (category=cyber); "
             "llmx has no exact-id reroute for this category",
    None: "safety classifier stopped claude-opus-5-6 (category=not reported); "
          "llmx has no exact-id reroute for this category",
}


class StructuredDispatchFailureTest(unittest.TestCase):
    """Preserve helper failure evidence through the real axis/report boundaries."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.review_dir = Path(self.temporary.name)
        self.context = self.review_dir / "context.md"
        self.context.write_text("bounded offline review fixture")

    def reply(self, *, status, message=None, content="", retryable=False):
        def dispatch(**kwargs):
            profile = model_review.dispatch_core.PROFILES[kwargs["profile"]]
            output = Path(kwargs["output_path"])
            meta = output.with_suffix(".meta.json")
            error = output.with_suffix(".error.json") if message else None
            meta.write_text(json.dumps({"auth":profile.auth}))
            if error:
                error.write_text(json.dumps({"error_type":status,"error_message":message}))
            if content:
                output.write_text(content)
            return model_review.dispatch_core.DispatchResult(
                status=status,retryable=retryable,requested_profile=profile.name,
                profile_version=profile.version,profile_fingerprint=profile.fingerprint(),
                provider=profile.provider,model=profile.model,output_path=str(output),
                meta_path=str(meta),error_path=None if error is None else str(error),
                parsed_path=None,latency=0.01,llmx_version="offline-fixture",helper_version="fixture",
                error_type=status if message else None,error_message=message,
            )
        return dispatch

    def run_axis(self, **reply):
        with patch.object(model_review.dispatch_core,"dispatch",side_effect=self.reply(**reply)) as call:
            result = model_review.dispatch(self.review_dir,{"claude":self.context},["claude"],
                                           "Check the reporting boundary",False,claude_api=True)
        self.assertEqual(call.call_count,1)
        return result

    def test_transport_failure_survives_axis_collection_and_receipt(self):
        result = self.run_axis(status="rate_limit",message="Native Claude transport unavailable",retryable=True)
        entry = result["claude"]
        self.assertEqual(entry["dispatch_status"],"rate_limit")
        self.assertEqual(entry["error_type"],"rate_limit")
        self.assertTrue(entry["retryable"])
        self.assertEqual(entry["failure_reason"],"rate_limit")
        self.assertTrue(Path(entry["dispatch_error_path"]).is_file())
        failures = model_review.collect_dispatch_failures(result,{"claude":self.context})
        self.assertEqual(failures[0]["failure_reason"],"rate_limit")
        receipt = model_review.write_execution_receipt(self.review_dir,axis_names=["claude"],
                    dispatch_result=result,effective_policy={})
        axis = json.loads(receipt.read_text())["axes"]["claude"]
        self.assertEqual(axis["status"],"rate_limit")
        self.assertEqual(axis["dispatch_status"],"rate_limit")
        self.assertEqual(axis["error_message"],"Native Claude transport unavailable")
        self.assertTrue(axis["retryable"])
        self.assertNotIn("http_status",axis)
        self.assertNotIn("served_auth",axis)

    def test_claude_refusal_is_a_named_failure_with_its_reroute(self):
        for (category, message), (reason, step) in zip(LLMX_REFUSALS.items(), (
            ("bio", "--axes claude --model claude=claude-opus-5"),
            ("cryptanalysis", "--axes claude --model claude=claude-opus-5-5"),
            ("cyber", "no exact-id reroute"),
            ("not_reported", "no exact-id reroute"),
        ), strict=True):
            with self.subTest(category=category):
                result = self.run_axis(status="model_error", content="partial text before the stop",
                                       message=message)
                self.assertEqual(result["claude"]["failure_reason"], f"claude_refusal:{reason}")
                failure = model_review.collect_dispatch_failures(result, {"claude": self.context})[0]
                self.assertRegex(failure["reroute"], re.escape(step) + r"(?![\w-])")
                receipt = json.loads(model_review.write_execution_receipt(
                    self.review_dir, axis_names=["claude"], dispatch_result=result,
                    effective_policy={}).read_text())
                self.assertEqual(receipt["overall"], "failed")
                self.assertEqual(receipt["axes"]["claude"]["status"], f"claude_refusal:{reason}")
        api = self.run_axis(status="model_error",
                            message="Native Claude incomplete response: stop_reason='refusal'")
        self.assertEqual(api["claude"]["failure_reason"], "claude_refusal:not_reported")
        self.assertIsNone(model_review.claude_refusal("stop_reason='max_tokens'"))

    def test_refusal_wording_matches_installed_llmx(self):
        launcher = shutil.which("llmx")
        if not launcher:
            self.skipTest("llmx is not installed")
        python = Path(launcher).resolve().with_name("python")
        code = ("import json, sys; from llmx.cli_backends import _safety_failure as f; "
                "print(json.dumps([f(c, 'claude-opus-5-6').detail for c in json.loads(sys.argv[1])]))")
        run = subprocess.run([str(python), "-c", code, json.dumps(list(LLMX_REFUSALS))],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), list(LLMX_REFUSALS.values()))

    def test_nonempty_failed_artifact_keeps_structured_failure(self):
        result = self.run_axis(status="dependency_error",message="transport bootstrap unavailable",
                               content="partial diagnostic",retryable=False)
        self.assertGreater(result["claude"]["size"],0)
        self.assertEqual(result["claude"]["failure_reason"],"dependency_error")

    def test_zero_exit_empty_artifact_remains_empty_output(self):
        result = self.run_axis(status="ok")
        self.assertEqual(result["claude"]["exit_code"],0)
        self.assertEqual(result["claude"]["failure_reason"],"empty_output")
        self.assertEqual(model_review.collect_dispatch_failures(result,{"claude":self.context})[0]
                         ["failure_reason"],"empty_output")

    def test_unstructured_nonzero_empty_artifact_is_not_empty_output(self):
        with patch.object(model_review,"_call_llmx",return_value={
            "exit_code":1,"size":0,"latency":0,"error":"local adapter failure",
        }) as call:
            result = model_review.dispatch(self.review_dir,{"claude":self.context},["claude"],
                                           "Check unclassified failure",False)
        self.assertEqual(call.call_count,1)
        entry = result["claude"]
        self.assertEqual(entry["failure_reason"],"nonzero_exit")
        self.assertIsNone(entry["dispatch_status"])
        self.assertIsNone(entry["retryable"])

    def test_parse_error_with_content_keeps_existing_usable_output_behavior(self):
        result = self.run_axis(status="parse_error",message="schema parse failed",content="raw review")
        self.assertEqual(result["claude"]["dispatch_status"],"parse_error")
        self.assertEqual(result["claude"]["exit_code"],0)
        self.assertFalse(model_review.collect_dispatch_failures(result,{"claude":self.context}))
        self.assertEqual(model_review._axis_execution_status(result["claude"]),"completed")

    def test_budget_and_thread_reasons_survive_failure_collection(self):
        for reason in ("budget_exhausted","budget_insufficient_for_profile","thread_timeout"):
            with self.subTest(reason=reason):
                result = {"claude":{"exit_code":1,"size":0,"failure_reason":reason}}
                failure = model_review.collect_dispatch_failures(result,{"claude":self.context})[0]
                self.assertEqual(failure["failure_reason"],reason)
                expected = "thread_timeout" if reason=="thread_timeout" else "skipped_budget"
                self.assertEqual(model_review._axis_execution_status(failure),expected)

    def test_existing_fallback_retains_initial_and_final_structured_evidence(self):
        replies = [self.reply(status="rate_limit",message="rate limit",retryable=True),
                   self.reply(status="model_error",message="fallback transport failed")]
        def fake_dispatch(**kwargs):
            return replies.pop(0)(**kwargs)
        with patch.object(model_review.dispatch_core,"dispatch",side_effect=fake_dispatch) as call:
            result = model_review.dispatch(self.review_dir,{"arch":self.context},["arch"],
                                           "Check existing fallback evidence",False)
        self.assertEqual(call.call_count,2)
        self.assertEqual(result["arch"]["initial_dispatch"]["dispatch_status"],"rate_limit")
        self.assertTrue(result["arch"]["initial_dispatch"]["retryable"])
        self.assertEqual(result["arch"]["dispatch_status"],"model_error")
        self.assertEqual(result["arch"]["failure_reason"],"model_error")
        receipt = model_review.write_execution_receipt(self.review_dir,axis_names=["arch"],
                    dispatch_result=result,effective_policy={})
        axis = json.loads(receipt.read_text())["axes"]["arch"]
        self.assertEqual(axis["initial_dispatch"]["dispatch_status"],"rate_limit")
        self.assertEqual(axis["dispatch_status"],"model_error")
        self.assertFalse(axis["retryable"])

    def test_subscription_fallback_does_not_reuse_primary_helper_metadata(self):
        with (
            patch.object(model_review.dispatch_core,"dispatch",side_effect=self.reply(
                status="quota",message="insufficient_quota",retryable=False,
            )) as primary,
            patch.object(model_review,"rerun_gpt_axis_via_subscription",return_value={
                "exit_code":1,"size":0,"latency":0,"error":"subscription unavailable",
            }) as fallback,
        ):
            result = model_review.dispatch(self.review_dir,{"formal":self.context},["formal"],
                                           "Check existing subscription evidence",False)
        self.assertEqual(primary.call_count,1)
        self.assertEqual(fallback.call_count,1)
        entry = result["formal"]
        self.assertEqual(entry["initial_dispatch"]["dispatch_status"],"quota")
        self.assertEqual(entry["initial_dispatch"]["dispatch_config_auth"],"api")
        self.assertEqual(entry["failure_reason"],"nonzero_exit")
        self.assertEqual(entry["stderr"],"subscription unavailable")
        for field in ("dispatch_status","retryable","dispatch_config_auth","dispatch_meta"):
            self.assertIsNone(entry[field])

    def test_codex_plan_limit_on_both_subscription_routes_falls_back_to_metered_api(self):
        limit = "You've hit your usage limit. Try again at Nov 2nd, 2026 5:00 PM."
        replies = [self.reply(status="quota",message="SPENDING CAP REACHED ai.studio/spend"),
                   self.reply(status="model_error",message=limit)]
        api_calls = []
        def fake_run(cmd, **kwargs):
            api_calls.append(cmd)
            Path(cmd[cmd.index("-o") + 1]).write_text("metered review")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with (
            patch.object(model_review.dispatch_core,"dispatch",side_effect=lambda **kw: replies.pop(0)(**kw)),
            patch("subprocess.run", side_effect=fake_run),
        ):
            result = model_review.dispatch(self.review_dir,{"arch":self.context},["arch"],
                                           "Check metered fallback",False)
        self.assertEqual(len(api_calls),1)
        cmd = api_calls[0]
        self.assertEqual(cmd[cmd.index("--auth") + 1],"api")
        self.assertEqual(cmd[cmd.index("-m") + 1],"gpt-6.2-sol")
        entry = result["arch"]
        self.assertEqual(entry["fallback_reason"],"codex_plan_limit")
        self.assertEqual(entry["fallback_from"],model_review.GEMINI_FALLBACK_MODEL)
        self.assertEqual(entry["model"],"gpt-6.2-sol (metered api)")
        self.assertEqual(entry["exit_code"],0)
        self.assertNotIn("failure_reason",entry)

    def test_existing_fallback_retains_distinct_initial_artifact_bytes(self):
        for final_success in (True,False):
            with self.subTest(final_success=final_success):
                case_dir = self.review_dir / str(final_success)
                case_dir.mkdir()
                calls = []
                def fake_chat(**kwargs):
                    calls.append(kwargs["model"])
                    if kwargs["model"] == model_review.GEMINI_PRIMARY_MODEL:
                        raise RuntimeError("503 resource_exhausted")
                    if not final_success:
                        raise RuntimeError("fallback transport failed")
                    return type("Reply",(),{"content":"complete fallback review","latency":0.01})()
                with patched_llmx_chat(fake_chat):
                    result = model_review.dispatch(case_dir,{"arch":self.context},["arch"],
                                                   "Retain actual helper artifacts",False)
                self.assertEqual(calls,[model_review.GEMINI_PRIMARY_MODEL,model_review.GEMINI_FALLBACK_MODEL])
                final = result["arch"]
                initial = final["initial_dispatch"]
                self.assertNotEqual(initial["dispatch_meta"],final["dispatch_meta"])
                initial_meta = json.loads(Path(initial["dispatch_meta"]).read_bytes())
                final_meta = json.loads(Path(final["dispatch_meta"]).read_bytes())
                self.assertEqual(initial_meta["status"],initial["dispatch_status"])
                self.assertEqual(final_meta["status"],final["dispatch_status"])
                initial_error_path = Path(initial["dispatch_error_path"])
                initial_error = json.loads(initial_error_path.read_bytes())
                self.assertEqual(initial_error["error_type"],initial["error_type"])
                self.assertEqual(initial_error["error_message"],initial["stderr"])
                if final_success:
                    self.assertEqual(final["exit_code"],0)
                    self.assertIsNone(final["dispatch_error_path"])
                    self.assertFalse((case_dir / "arch-output.error.json").exists())
                else:
                    final_error_path = Path(final["dispatch_error_path"])
                    self.assertNotEqual(initial_error_path,final_error_path)
                    final_error = json.loads(final_error_path.read_bytes())
                    self.assertEqual(final_error["error_type"],final["error_type"])
                    self.assertEqual(final_error["error_message"],final["stderr"])
                    self.assertNotEqual(initial_error_path.read_bytes(),final_error_path.read_bytes())

    def test_existing_initial_artifact_refuses_overwrite_before_fallback(self):
        retained = self.review_dir / "arch-output.meta.initial.json"
        retained.write_bytes(b"previous initial evidence")
        with (
            patch.object(model_review.dispatch_core,"dispatch",side_effect=self.reply(
                status="rate_limit",message="rate limit",retryable=True,
            )) as primary,
            patch.object(model_review,"rerun_axis_with_fallback") as fallback,
        ):
            with self.assertRaises(FileExistsError):
                model_review.dispatch(self.review_dir,{"arch":self.context},["arch"],
                                      "Refuse evidence overwrite",False)
        self.assertEqual(primary.call_count,1)
        fallback.assert_not_called()
        self.assertEqual(retained.read_bytes(),b"previous initial evidence")


class CallLlmxTest(unittest.TestCase):
    def test_bootstrap_failure_auth_is_configuration_not_observation(self):
        with tempfile.TemporaryDirectory() as td:
            context = Path(td) / "context.md"
            context.write_text("context")
            output = Path(td) / "output.md"
            with patch.object(model_review.dispatch_core, "_bootstrap_llmx", side_effect=ImportError("missing dependency")):
                result = model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["claude_direct_review"],
                    context_path=context, prompt="test", output_path=output,
                )
            metadata = json.loads(output.with_suffix(".meta.json").read_text())
            self.assertEqual(metadata["status"], "dependency_error")
            self.assertEqual(metadata["llmx_version"], "unknown")
            self.assertEqual(result["exit_code"], 1)
            self.assertEqual(result["dispatch_config_auth"], "api")
            self.assertNotIn("resolved_auth", result)
            receipt = model_review.write_execution_receipt(
                Path(td), axis_names=["claude"], effective_policy={},
                dispatch_result={"claude": {**result, "status": "dependency_error"}},
            )
            axis = json.loads(receipt.read_text())["axes"]["claude"]
            self.assertEqual(axis["dispatch_config_auth"], "api")
            self.assertNotIn("resolved_auth", axis)

    def test_absent_dispatch_metadata_does_not_infer_auth(self):
        with tempfile.TemporaryDirectory() as td:
            context = Path(td) / "context.md"
            context.write_text("context")
            result_stub = MagicMock(status="dependency_error", latency=0, error_message="missing dependency",
                                    error_type="dependency_error",retryable=False,error_path=None)
            with patch.object(model_review.dispatch_core, "dispatch", return_value=result_stub):
                result = model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["claude_direct_review"],
                    context_path=context, prompt="test", output_path=Path(td) / "out.md",
                )
            self.assertEqual(result["exit_code"], 1)
            self.assertIsNone(result["dispatch_config_auth"])
            self.assertNotIn("resolved_auth", result)

    def test_call_llmx_rejects_profile_drift_before_transport(self) -> None:
        from dataclasses import replace

        selected = model_review.dispatch_core.PROFILES["gpt_general"]
        for change in ({"auth": "api"}, {"reasoning_effort": "high"}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as td:
                ctx = Path(td) / "ctx.md"
                ctx.write_text("context")
                out = Path(td) / "out.md"
                with (
                    patch.dict(model_review.dispatch_core.PROFILES, {selected.name: replace(selected, **change)}),
                    patch.object(model_review.dispatch_core, "dispatch") as transport,
                ):
                    result = model_review._call_llmx(
                        profile=selected, context_path=ctx, prompt="test", output_path=out,
                    )
                transport.assert_not_called()
                self.assertEqual(result["exit_code"], 1)
                self.assertIn("review profile mismatch", result["error"])
                self.assertFalse(out.exists())

    def test_call_llmx_returns_error_dict_on_exception(self) -> None:
        def exploding_chat(**kwargs):
            raise ConnectionError("network down")

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(exploding_chat):
                result = model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["deep_review"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    timeout=10,
                )
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["size"], 0)
        self.assertIn("network down", result["error"])

    def test_call_llmx_passes_schema_for_openai(self) -> None:
        captured = {}

        def capture_chat(**kwargs):
            captured.update(kwargs)
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 0.1
            return resp

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(capture_chat):
                model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["formal_review"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    schema=model_review.FINDING_SCHEMA,
                    timeout=10,
                )
        # Should have additionalProperties added for OpenAI
        fmt = captured.get("response_format", {})
        self.assertIn("additionalProperties", str(fmt))

    def test_call_llmx_strips_schema_for_google(self) -> None:
        captured = {}

        def capture_chat(**kwargs):
            captured.update(kwargs)
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 0.1
            return resp

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(capture_chat):
                model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["deep_review"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    schema={"type": "object", "additionalProperties": False, "properties": {}},
                    timeout=10,
                )
        fmt = captured.get("response_format", {})
        self.assertNotIn("additionalProperties", str(fmt))

    def test_call_llmx_honors_subscription_auth_from_profile(self) -> None:
        """CLI-transport profiles must keep auth=subscription from the profile."""
        captured = {}

        def capture_chat(**kwargs):
            captured.update(kwargs)
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 0.1
            return resp

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(capture_chat):
                model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["gpt_general"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    timeout=10,
                )
        self.assertEqual(captured.get("provider"), "openai")
        self.assertEqual(
            captured.get("auth"), "subscription", "profile auth=subscription must reach llmx"
        )
        self.assertEqual(captured.get("mode"), "chat")

    def test_call_llmx_keeps_api_auth_for_api_profiles(self) -> None:
        """API-backed profiles keep auth=api (skip CLI fallback latency)."""
        captured = {}

        def capture_chat(**kwargs):
            captured.update(kwargs)
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 0.1
            return resp

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(capture_chat):
                model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["formal_review"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    timeout=10,
                )
        self.assertEqual(captured.get("auth"), "api", "API profiles must keep auth=api")
        self.assertEqual(captured.get("mode"), "chat")

    def test_call_llmx_honors_cli_transport_for_claude(self) -> None:
        """claude_review must route via auth=subscription, not metered API."""
        captured = {}

        def capture_chat(**kwargs):
            captured.update(kwargs)
            resp = MagicMock()
            resp.content = "ok"
            resp.latency = 0.1
            return resp

        with tempfile.TemporaryDirectory() as td:
            ctx = Path(td) / "ctx.md"
            ctx.write_text("context")
            out = Path(td) / "out.md"
            with patched_llmx_chat(capture_chat):
                model_review._call_llmx(
                    profile=model_review.dispatch_core.PROFILES["claude_review"],
                    context_path=ctx,
                    prompt="test",
                    output_path=out,
                    timeout=10,
                )
        self.assertEqual(captured.get("provider"), "anthropic")
        self.assertEqual(
            captured.get("auth"), "subscription", "claude must use profile auth=subscription"
        )
        self.assertEqual(captured.get("mode"), "chat")


class AxisResolutionTest(unittest.TestCase):
    def test_standard_preset_is_gpt_inclusive(self) -> None:
        axes = model_review.resolve_axes("standard")
        self.assertEqual(axes, ["arch", "correctness", "contracts", "claude"])
        self.assertTrue(any(model_review.axis_uses_gpt(a) for a in axes))

    def test_preset_plus_axis_expansion(self) -> None:
        axes = model_review.resolve_axes("standard,formal")
        self.assertEqual(
            axes,
            ["arch", "correctness", "contracts", "claude", "formal"],
        )
        self.assertEqual(
            model_review.resolve_axes("cross2,formal"), ["arch", "correctness", "claude", "formal"]
        )

    def test_cross2_preset_diagonal(self) -> None:
        axes = model_review.resolve_axes("cross2")
        self.assertEqual(axes, ["arch", "correctness", "claude"])
        self.assertEqual(model_review.AXIS_CELLS["arch"]["cell"], "S_G")
        self.assertEqual(model_review.AXIS_CELLS["correctness"]["cell"], "M_P")

    def test_caller_overrides_an_axis_model_and_effort(self) -> None:
        core = model_review.dispatch_core
        saved_profiles = dict(core.PROFILES)
        saved_label = model_review.AXES["claude"]["label"]
        try:
            notes = model_review.apply_axis_overrides(
                {"claude": "claude-fable-5-2"}, {"claude": "high"},
                ["arch", "correctness", "claude"],
            )
            profile = core.PROFILES["claude_review"]
            self.assertEqual((profile.model, profile.reasoning_effort), ("claude-fable-5-2", "high"))
            self.assertEqual(profile.auth, "subscription")
            self.assertNotEqual(profile.fingerprint(), saved_profiles["claude_review"].fingerprint())
            self.assertIn("claude-fable-5-2", model_review.AXES["claude"]["label"])
            self.assertEqual(notes, ["axis claude: claude-opus-5-6/max -> claude-fable-5-2/high"])
            with self.assertRaisesRegex(ValueError, "does not request"):
                model_review.apply_axis_overrides({"formal": "gpt-6.2-sol"}, {}, ["arch", "claude"])
            with self.assertRaisesRegex(ValueError, "conflicting"):
                model_review.apply_axis_overrides(
                    {}, {"correctness": "high", "contracts": "low"},
                    ["arch", "correctness", "contracts"],
                )
        finally:
            core.PROFILES.clear()
            core.PROFILES.update(saved_profiles)
            model_review.AXES["claude"]["label"] = saved_label

    def test_every_preset_makes_one_gemini_call(self) -> None:
        # Operator cost cap, 2026-11-11: Gemini is metered API, one call per critique.
        for name, axes in model_review.PRESETS.items():
            gemini = [axis for axis in axes if model_review.axis_uses_gemini(axis)]
            self.assertEqual(gemini, ["arch"], name)

    def test_cross4_matches_standard_geometry(self) -> None:
        self.assertEqual(
            model_review.resolve_axes("cross4"),
            model_review.resolve_axes("standard"),
        )

    def test_lens2_alias_cross2(self) -> None:
        self.assertEqual(
            model_review.resolve_axes("lens2"),
            model_review.resolve_axes("cross2"),
        )

    def test_simple_preset_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "simple"):
            model_review.resolve_axes("simple")

    def test_non_gpt_axis_sets_are_rejected(self) -> None:
        # arch/domain/alternatives are the Gemini-backed axes (mechanical is now
        # GPT-backed, gpt-6.2-sol @ low effort).
        with self.assertRaisesRegex(ValueError, "--allow-non-gpt"):
            model_review.resolve_axes("arch,domain,alternatives")

    def test_internal_non_gpt_axis_sets_can_opt_in(self) -> None:
        self.assertEqual(
            model_review.resolve_axes("arch,domain,alternatives", allow_non_gpt=True),
            ["arch", "domain", "alternatives"],
        )

    def test_grok_axis_resolves_to_exact_repo_workspace_profile(self) -> None:
        axes = model_review.resolve_axes("standard,grok")
        self.assertIn("grok", axes)
        self.assertTrue(model_review.axis_needs_repo_workspace("grok"))
        self.assertFalse(model_review.axis_needs_repo_workspace("claude"))
        self.assertEqual(model_review.AXES["grok"]["profile"], "grok_review")
        profile = model_review.dispatch_core.PROFILES["grok_review"]
        self.assertEqual(profile.model, "grok-4.7-high")
        self.assertEqual(profile.provider, "cursor")
        self.assertEqual(model_review._resolved_axis_timeout("grok"), 1200)
        self.assertGreater(
            model_review._parallel_dispatch_wait_default(["grok"]),
            model_review._resolved_axis_timeout("grok"),
        )

    def test_claude_axis_has_long_review_timeout_and_executor_headroom(self) -> None:
        from shared.llm_dispatch import PROFILES

        self.assertEqual(model_review._resolved_axis_timeout("claude"), 3600)
        self.assertEqual(PROFILES["claude_review"].reasoning_effort, "max")
        self.assertGreater(
            model_review._parallel_dispatch_wait_default(["grok", "claude"]),
            model_review._resolved_axis_timeout("claude"),
        )

    def test_call_cursor_repo_agent_uses_exact_read_only_workspace_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            context_path = root / "context.md"
            context_path.write_text("# packet\nclaim: foo exists\n")
            output_path = root / "grok-output.md"
            completed = model_review.subprocess.CompletedProcess(
                [], 0, stdout="## Premises checked\nOK\n", stderr=""
            )
            with (
                patch.object(
                    model_review,
                    "_resolve_cursor_agent_bin",
                    return_value="/usr/bin/cursor-agent",
                ),
                patch.object(model_review, "_run_cursor_command", return_value=completed) as run,
            ):
                result = model_review._call_cursor_repo_agent(
                    model="grok-4.7-high",
                    project_dir=root,
                    context_path=context_path,
                    prompt="Review this.",
                    output_path=output_path,
                    timeout=30,
                )

            self.assertEqual(result["exit_code"], 0)
            command = run.call_args.args[0]
            self.assertIn("--mode", command)
            self.assertEqual(command[command.index("--mode") + 1], "ask")
            self.assertEqual(command[command.index("--model") + 1], "grok-4.7-high")
            self.assertEqual(command[command.index("--workspace") + 1], str(root.resolve()))
            self.assertEqual(run.call_args.kwargs["cwd"], root)
            self.assertIn("OK", output_path.read_text())

    def test_call_cursor_repo_agent_refuses_retired_alias(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            context_path = root / "context.md"
            context_path.write_text("packet")
            result = model_review._call_cursor_repo_agent(
                model="grok-4.5-xhigh",
                project_dir=root,
                context_path=context_path,
                prompt="Review this.",
                output_path=root / "output.md",
                timeout=30,
            )
        self.assertEqual(result["exit_code"], 1)
        self.assertIn("non-canonical", result["error"])

    def test_cursor_runner_uses_isolated_popen_not_subprocess_run(self) -> None:
        process = MagicMock()
        process.returncode = 0
        process.communicate.return_value = ("OK\n", "")
        with patch.object(model_review.subprocess, "Popen", return_value=process) as popen:
            completed = model_review._run_cursor_command(
                ["/usr/bin/cursor-agent", "models"],
                input_text="probe",
                timeout=30,
                cwd=Path("/tmp/workspace"),
            )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout, "OK\n")
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertEqual(popen.call_args.kwargs["cwd"], "/tmp/workspace")
        process.communicate.assert_called_once_with(input="probe", timeout=30)

    def test_dispatch_grok_requires_project_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_dir = root / "review"
            review_dir.mkdir()
            context_path = root / "context.md"
            context_path.write_text("packet")
            result = model_review.dispatch(
                review_dir,
                {"grok": context_path},
                ["grok"],
                "Review this",
                False,
                project_dir=None,
            )
        self.assertEqual(result["grok"]["exit_code"], 1)
        self.assertEqual(result["grok"]["failure_reason"], "repo_workspace_requires_project_dir")


class StructuralAssumptionsTest(unittest.TestCase):
    def test_parse_structural_assumptions_bullets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "arch-output.md"
            p.write_text(
                "### Structural assumptions:\n"
                "- Callers exist for every gateway entrypoint\n"
                "- Join keys match on both sides of the outbox\n"
                "\n## 9. Other\n"
            )
            got = model_review.parse_structural_assumptions(p)
            self.assertEqual(len(got), 2)
            self.assertIn("Callers exist", got[0])

    def test_collect_assumptions_empty_without_section(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rd = Path(td)
            (rd / "arch-output.md").write_text("## 1. No assumptions section\n")
            self.assertEqual(model_review.collect_structural_assumptions(rd, ["arch"]), [])

    def test_format_cross_talk_injection(self) -> None:
        inj = model_review.format_cross_talk_injection(["premise A", "premise B"])
        self.assertIn("premise A", inj)
        self.assertIn("STRUCTURAL ASSUMPTIONS", inj)

    def test_split_axes_by_lens(self) -> None:
        s, m, o = model_review.split_axes_by_lens(["arch", "correctness", "formal"])
        self.assertEqual(s, ["arch"])
        self.assertEqual(m, ["correctness"])
        self.assertEqual(o, ["formal"])


class UnderspecifiedPromptTest(unittest.TestCase):
    def test_bare_close_is_rewritten(self) -> None:
        out = model_review._rewrite_underspecified_prompt("close", "plan-X")
        self.assertIn("Adversarial review of: plan-X", out)
        self.assertIn("touched file", out)

    def test_empty_is_rewritten(self) -> None:
        out = model_review._rewrite_underspecified_prompt("", "topic")
        self.assertIn("Adversarial review", out)

    def test_single_verb_is_rewritten(self) -> None:
        for verb in ("review", "verify", "check", "full", "audit"):
            out = model_review._rewrite_underspecified_prompt(verb, "t")
            self.assertIn("Adversarial review", out, msg=f"verb={verb}")

    def test_real_question_passes_through(self) -> None:
        q = "Find bugs in the signal-merging logic introduced by commit abc123."
        self.assertEqual(model_review._rewrite_underspecified_prompt(q, "topic"), q)

    def test_multi_word_short_question_passes_through(self) -> None:
        q = "Review the PRS flow for edge cases."
        self.assertEqual(model_review._rewrite_underspecified_prompt(q, "topic"), q)


class ExtractionCoverageTest(unittest.TestCase):
    def test_subscription_extraction_omits_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            arch_output = review_dir / "arch-output.md"
            arch_output.write_text("arch output")
            captured: list[dict] = []

            def mock_call_llmx(**kwargs):
                captured.append(kwargs)
                output_path = Path(kwargs["output_path"])
                output_path.write_text('{"findings": []}')
                return {
                    "exit_code": 0,
                    "size": output_path.stat().st_size,
                    "latency": 0.1,
                    "error": None,
                }

            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["arch"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "arch": {
                    "model": "gemini-3.5-flash",
                    "exit_code": 0,
                    "size": arch_output.stat().st_size,
                    "output": str(arch_output),
                },
            }
            with patch.object(model_review, "_call_llmx", side_effect=mock_call_llmx):
                self.assertIsNone(model_review.extract_claims(review_dir, dispatch_result))

            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0]["profile"], model_review.dispatch_core.PROFILES["gpt_general"])
            self.assertIsNone(captured[0]["schema"])
            self.assertIn("Return ONLY a JSON object", captured[0]["prompt"])

    def test_extract_claims_writes_coverage_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            arch_output = review_dir / "arch-output.md"
            arch_output.write_text("arch output")
            formal_output = review_dir / "formal-output.md"
            formal_output.write_text("formal output")
            (review_dir / "shared-context.md").write_text("# shared context")
            (review_dir / "shared-context.manifest.json").write_text(
                json.dumps(
                    {
                        "builder_name": "model_review_context",
                        "builder_version": "2026-04-10-v1",
                        "payload_hash": "payload-hash",
                        "rendered_content_hash": "content-hash",
                        "rendered_bytes": 120,
                        "token_estimate": 30,
                        "estimate_method": "heuristic:chars_div_4",
                        "budget_metric": "tokens",
                        "budget_limit": 42,
                        "source_paths": ["context.md"],
                        "truncation_events": [],
                        "packet_metadata": {
                            "budget_enforcement": {
                                "dropped_blocks": [{"block_title": "context.md"}],
                            }
                        },
                    }
                )
            )

            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["arch", "formal"],
                "queries": 2,
                "elapsed_seconds": 1.0,
                "arch": {
                    "label": "Gemini (architecture/patterns)",
                    "model": "gemini-3.5-flash",
                    "requested_model": "gemini-3.5-flash",
                    "exit_code": 0,
                    "size": 12,
                    "output": str(arch_output),
                },
                "formal": {
                    "label": "GPT-5.5 (quantitative/formal)",
                    "model": "gpt-6.2-sol",
                    "requested_model": "gpt-6.2-sol",
                    "exit_code": 0,
                    "size": 12,
                    "output": str(formal_output),
                },
            }

            def mock_call_llmx(**kwargs):
                output_path = Path(kwargs["output_path"])
                if output_path.name == "arch-extraction.json":
                    payload = {
                        "findings": [
                            {
                                "category": "bug",
                                "severity": "high",
                                "title": "Missing guard",
                                "description": "arch bug",
                                "file": "review.py",
                                "line": 12,
                                "fix": "add guard",
                                "confidence": 0.9,
                            }
                        ]
                    }
                else:
                    payload = {
                        "findings": [
                            {
                                "category": "logic",
                                "severity": "medium",
                                "title": "Cost mismatch",
                                "description": "formal bug",
                                "file": "model.py",
                                "line": 8,
                                "fix": "adjust formula",
                                "confidence": 0.8,
                            }
                        ]
                    }
                output_path.write_text(json.dumps(payload))
                return {
                    "exit_code": 0,
                    "size": output_path.stat().st_size,
                    "latency": 0.1,
                    "error": None,
                }

            with patch.object(model_review, "_call_llmx", side_effect=mock_call_llmx):
                disposition_path = model_review.extract_claims(review_dir, dispatch_result)

            self.assertEqual(Path(disposition_path).name, "disposition.md")
            coverage_path = review_dir / "coverage.json"
            self.assertTrue(coverage_path.exists())
            coverage = json.loads(coverage_path.read_text())
            self.assertEqual(coverage["schema"], "review-coverage.v1")
            self.assertEqual(coverage["schema_version"], "review-coverage.v1")
            self.assertEqual(coverage["dispatch"]["requested_axis_count"], 2)
            self.assertIn("gpt-6", coverage["dispatch"]["axes"][1]["model"])
            self.assertEqual(coverage["context_packet"]["payload_hash"], "payload-hash")
            self.assertEqual(
                coverage["context_packet"]["dropped_blocks"][0]["block_title"], "context.md"
            )
            self.assertEqual(coverage["extraction"]["usable_axis_count"], 2)
            self.assertEqual(coverage["extraction"]["axes_with_findings_count"], 2)
            self.assertEqual(coverage["extraction"]["findings_before_dedup"], 2)
            self.assertEqual(coverage["extraction"]["findings_after_dedup"], 2)
            self.assertEqual(coverage["extraction"]["findings_by_axis"]["arch"], 1)
            self.assertEqual(coverage["extraction"]["findings_by_axis"]["formal"], 1)
            self.assertEqual(coverage["extraction"]["coverage_ratio"], 1.0)
            self.assertEqual(Path(coverage["artifacts"]["disposition"]).name, "disposition.md")
            self.assertFalse(coverage["verification"]["enabled"])

    def test_verify_claims_updates_coverage_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            project_dir = review_dir / "project"
            project_dir.mkdir()
            source_file = project_dir / "module.py"
            source_file.write_text("value = 1\n")
            (project_dir / "module.rs").write_text("fn rust_anchor() {}\n")
            disposition = review_dir / "disposition.md"
            disposition.write_text(
                "# Review Findings\n\n"
                "1. `module.py:1` defines `value` with the wrong value\n"
                "2. `missing.py:1` is referenced but absent\n"
                "3. `module.rs:1` defines `rust_anchor`\n"
            )
            coverage = {
                "schema_version": "review-coverage.v1",
                "review_dir": str(review_dir),
                "artifacts": {"disposition": str(disposition)},
                "context_packet": {},
                "dispatch": {},
                "extraction": {"enabled": True},
                "verification": {"enabled": False},
            }
            (review_dir / "coverage.json").write_text(json.dumps(coverage))

            verified_path = model_review.verify_claims(review_dir, str(disposition), project_dir)

            self.assertEqual(Path(verified_path).name, "verified-disposition.md")
            updated = json.loads((review_dir / "coverage.json").read_text())
            self.assertTrue(updated["verification"]["enabled"])
            self.assertEqual(updated["verification"]["claim_count"], 3)
            self.assertEqual(updated["verification"]["confirmed_count"], 2)
            self.assertEqual(updated["verification"]["corrected_count"], 0)
            self.assertEqual(updated["verification"]["hallucinated_count"], 1)
            self.assertEqual(updated["verification"]["inconclusive_count"], 0)
            self.assertEqual(updated["verification"]["unverifiable_count"], 0)
            self.assertEqual(updated["verification"]["hallucination_rate"], 0.333)
            self.assertEqual(
                Path(updated["artifacts"]["verified_disposition"]).name, "verified-disposition.md"
            )

    def test_verify_claims_parses_multiline_disposition_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            project_dir = review_dir / "project"
            (project_dir / "review" / "scripts").mkdir(parents=True)
            source_file = project_dir / "review" / "scripts" / "model-review.py"
            source_file.write_text("def verify_claims():\n    return 0\n")
            disposition = review_dir / "disposition.md"
            disposition.write_text(
                "# Review Findings\n\n"
                "1. **[HIGH]** verify_claims misses multiline file refs\n"
                "   Category: logic | Confidence: 0.9 | Source: formal\n"
                "   The verifier ignores file references on metadata lines.\n"
                "   File: review/scripts/model-review.py:1\n"
                "   Fix: parse full finding blocks\n\n"
                "---\n\n"
                "## Agent Response (fill before implementing)\n"
            )
            coverage = {
                "schema_version": "review-coverage.v1",
                "review_dir": str(review_dir),
                "artifacts": {"disposition": str(disposition)},
                "context_packet": {},
                "dispatch": {},
                "extraction": {"enabled": True},
                "verification": {"enabled": False},
            }
            (review_dir / "coverage.json").write_text(json.dumps(coverage))

            verified_path = model_review.verify_claims(review_dir, str(disposition), project_dir)

            self.assertEqual(Path(verified_path).name, "verified-disposition.md")
            verified_text = Path(verified_path).read_text()
            self.assertIn("| 1 | CONFIRMED |", verified_text)

    def test_verify_claims_prefers_structured_findings_and_can_correct_line_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            project_dir = review_dir / "project"
            (project_dir / "review" / "scripts").mkdir(parents=True)
            source_file = project_dir / "review" / "scripts" / "model-review.py"
            source_file.write_text("def verify_claims():\n    return 0\n")
            disposition = review_dir / "disposition.md"
            disposition.write_text("# Review Findings\n\n1. Placeholder finding\n")
            findings = {
                "findings": [
                    {
                        "id": 1,
                        "title": "verify_claims() line reference is stale",
                        "description": "The finding points at verify_claims() in review/scripts/model-review.py",
                        "file": "review/scripts/model-review.py",
                        "line": 99,
                        "fix": "update the stale line reference",
                        "category": "logic",
                        "severity": "medium",
                        "confidence": 0.8,
                    }
                ]
            }
            (review_dir / "findings.json").write_text(json.dumps(findings))
            coverage = {
                "schema_version": "review-coverage.v1",
                "review_dir": str(review_dir),
                "artifacts": {"disposition": str(disposition)},
                "context_packet": {},
                "dispatch": {},
                "extraction": {"enabled": True},
                "verification": {"enabled": False},
            }
            (review_dir / "coverage.json").write_text(json.dumps(coverage))

            verified_path = model_review.verify_claims(review_dir, str(disposition), project_dir)

            updated = json.loads((review_dir / "coverage.json").read_text())
            self.assertEqual(updated["verification"]["claim_count"], 1)
            self.assertEqual(updated["verification"]["corrected_count"], 1)
            self.assertEqual(updated["verification"]["confirmed_count"], 0)
            verified_text = Path(verified_path).read_text()
            self.assertIn("| 1 | CORRECTED |", verified_text)


class ModelReviewMainTest(unittest.TestCase):
    def setUp(self) -> None:
        selection = patch.object(model_review, "run_gemini_preflight", return_value={"ok": True})
        self.gemini_selection = selection.start()
        self.addCleanup(selection.stop)
        self._premise_scout_guard = patch.object(
            model_review,
            "run_premise_scout",
            side_effect=AssertionError(
                "ModelReviewMainTest must never launch a live premise scout"
            ),
        )
        self.mock_run_premise_scout = self._premise_scout_guard.start()
        self.addCleanup(self._premise_scout_guard.stop)

    def test_unavailable_default_neon_stops_before_scout_or_review(self) -> None:
        self.gemini_selection.return_value = {"ok": False, "error": "Gemini Neon high unavailable"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "packet.md").write_text("A review packet")
            with patch.object(model_review.sys, "argv", [
                "model-review.py", "--project", temp, "--context", "packet.md",
            ]), patch.object(model_review, "dispatch") as review:
                self.assertEqual(model_review.main(), 1)
            self.assertFalse((root / ".model-review").exists())
        self.gemini_selection.assert_called_once()
        self.mock_run_premise_scout.assert_not_called()
        review.assert_not_called()

    def test_explicit_metered_route_preserves_api_profile(self) -> None:
        for flags, expected in (([], ("agy", "subscription")), (["--gemini-api"], ("google", "api"))):
            seen = []
            def observe(*args, **kwargs):
                profile = model_review.dispatch_core.PROFILES["deep_review"]
                seen.append((profile.provider, profile.auth))
                return 0
            with patch.object(model_review, "run_preflight", side_effect=observe), patch.object(
                model_review.sys, "argv", ["model-review.py", "--preflight", "--axes", "standard", *flags],
            ):
                self.assertEqual(model_review.main(), 0)
            self.assertEqual(seen, [expected])

    def test_cli_uses_named_question_and_repeatable_context_files(self) -> None:
        with (
            patch.object(model_review, "run_preflight", return_value=0) as mock_preflight,
            patch.object(
                model_review.sys,
                "argv",
                [
                    "model-review.py",
                    "--preflight",
                    "--context-file",
                    "plan.md",
                    "--context-file",
                    "scripts/worker.py:10-20",
                    "--question",
                    "Review the worker boundary",
                ],
            ),
        ):
            self.assertEqual(model_review.main(), 0)
            mock_preflight.assert_called_once_with(
                Path.cwd().resolve(), include_grok=False, include_gemini=True
            )

    def test_cli_preflight_opts_into_grok_for_requested_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            with (
                patch.object(model_review, "run_preflight", return_value=0) as preflight,
                patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py",
                        "--preflight",
                        "--axes",
                        "grok",
                        "--project",
                        str(project_dir),
                    ],
                ),
            ):
                self.assertEqual(model_review.main(), 0)
            preflight.assert_called_once_with(
                project_dir.resolve(), include_grok=True, include_gemini=False
            )

    def test_cli_rejects_removed_greedy_context_files_flag(self) -> None:
        with (
            patch.object(
                model_review.sys,
                "argv",
                [
                    "model-review.py",
                    "--preflight",
                    "--context-files",
                    "plan.md",
                    "Review text that must not become a path",
                ],
            ),
            self.assertRaises(SystemExit) as raised,
        ):
            model_review.main()
        self.assertEqual(raised.exception.code, 2)

    def test_cli_preflight_can_select_the_actual_gpt_subscription(self) -> None:
        with (
            patch.object(model_review, "run_preflight", return_value=1) as preflight,
            patch.object(model_review.sys, "argv", [
                "model-review.py", "--preflight", "--axes", "arch,correctness",
                "--preflight-subscription-model", "gpt-6.3-astra",
            ]),
        ):
            self.assertEqual(model_review.main(), 1)
        preflight.assert_called_once_with(
            Path.cwd().resolve(), include_grok=False, include_gemini=True,
            subscription_model="gpt-6.3-astra",
        )

    def test_grok_preflight_failure_blocks_before_review_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("# review packet\n")
            with (
                patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py",
                        "--project",
                        str(project_dir),
                        "--context",
                        str(context_path),
                        "--axes",
                        "standard,grok",
                    ],
                ),
                patch.object(
                    model_review,
                    "run_grok_preflight",
                    return_value=(1, {"ok": False, "registry": {"ok": False}}),
                ),
                patch.object(model_review, "create_review_dir") as create_review_dir,
            ):
                self.assertEqual(model_review.main(), 1)
            create_review_dir.assert_not_called()

    def test_main_accepts_explicit_extract_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")
            review_dir = project_dir / ".model-review" / "auto"
            review_dir.mkdir(parents=True)
            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["formal"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "formal": {
                    "label": "Formal",
                    "model": "gpt-6.2-sol",
                    "requested_model": "gpt-6.2-sol",
                    "exit_code": 0,
                    "size": 10,
                    "output": str(review_dir / "formal-output.md"),
                },
            }
            (review_dir / "formal-output.md").write_text("output")
            coverage_path = review_dir / "coverage.json"
            coverage_path.write_text(
                json.dumps({"schema": "review-coverage.v1", "schema_version": 1})
            )

            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with (
                    patch.object(
                        model_review,
                        "build_context",
                        return_value={"formal": project_dir / "ctx.md"},
                    ),
                    patch.object(model_review, "dispatch", return_value=dispatch_result),
                    patch.object(model_review, "find_governance", return_value=None),
                    patch.object(
                        model_review,
                        "extract_claims",
                        return_value=str(review_dir / "disposition.md"),
                    ) as mock_extract,
                    patch.object(model_review.os, "urandom", return_value=b"\xab\xcd\x13"),
                    patch.object(
                        model_review.sys,
                        "argv",
                        [
                            "model-review.py",
                            "--context",
                            str(context_path),
                            "--topic",
                            "explicit-extract",
                            "--project",
                            str(project_dir),
                            "--axes",
                            "formal",
                            "--no-scout",
                            "--extract",
                        ],
                    ),
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 0)
            mock_extract.assert_called_once()
            self.mock_run_premise_scout.assert_not_called()

    def test_main_extracts_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")
            review_dir = project_dir / ".model-review" / "auto"
            review_dir.mkdir(parents=True)
            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["formal"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "formal": {
                    "label": "Formal",
                    "model": "gpt-6.2-sol",
                    "requested_model": "gpt-6.2-sol",
                    "exit_code": 0,
                    "size": 10,
                    "output": str(review_dir / "formal-output.md"),
                },
            }
            (review_dir / "formal-output.md").write_text("output")
            coverage_path = review_dir / "coverage.json"
            coverage_path.write_text(
                json.dumps({"schema": "review-coverage.v1", "schema_version": 1})
            )

            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with (
                    patch.object(
                        model_review,
                        "build_context",
                        return_value={"formal": project_dir / "ctx.md"},
                    ),
                    patch.object(model_review, "dispatch", return_value=dispatch_result),
                    patch.object(model_review, "find_governance", return_value=None),
                    patch.object(
                        model_review,
                        "extract_claims",
                        return_value=str(review_dir / "disposition.md"),
                    ) as mock_extract,
                    patch.object(model_review.os, "urandom", return_value=b"\xab\xcd\x12"),
                    patch.object(
                        model_review.sys,
                        "argv",
                        [
                            "model-review.py",
                            "--context",
                            str(context_path),
                            "--topic",
                            "default-extract",
                            "--project",
                            str(project_dir),
                            "--axes",
                            "formal",
                            "--no-scout",
                        ],
                    ),
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 0)
            mock_extract.assert_called_once()

    def test_main_returns_nonzero_when_axis_output_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")

            dispatch_result = {
                "review_dir": str(project_dir / ".model-review" / "test"),
                "axes": ["formal"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "formal": {
                    "label": "Formal",
                    "model": "gpt-6.2-sol",
                    "requested_model": "gpt-6.2-sol",
                    "exit_code": 0,
                    "size": 0,
                    "output": str(project_dir / "formal-output.md"),
                    "stderr": "0-byte output",
                },
            }

            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with (
                    patch.object(
                        model_review,
                        "build_context",
                        return_value={"formal": project_dir / "ctx.md"},
                    ),
                    patch.object(model_review, "dispatch", return_value=dispatch_result),
                    patch.object(model_review, "find_governance", return_value=None),
                    patch.object(model_review.os, "urandom", return_value=b"\xab\xcd\x12"),
                    patch.object(
                        model_review.sys,
                        "argv",
                        [
                            "model-review.py",
                            "--context",
                            str(context_path),
                            "--topic",
                            "empty-axis",
                            "--project",
                            str(project_dir),
                            "--axes",
                            "formal",
                            "--no-scout",
                        ],
                    ),
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 2)

    def test_main_rejects_verify_with_no_extract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")
            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py",
                        "--context",
                        str(context_path),
                        "--topic",
                        "invalid",
                        "--project",
                        str(project_dir),
                        "--no-scout",
                        "--verify",
                        "--no-extract",
                    ],
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 1)

    def test_main_rejects_non_gpt_axes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")

            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py",
                        "--context",
                        str(context_path),
                        "--topic",
                        "non-gpt",
                        "--project",
                        str(project_dir),
                        "--axes",
                        "arch,domain,alternatives",
                        "--no-scout",
                    ],
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 1)

    def test_main_rejects_invalid_questions_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            context_path = project_dir / "context.md"
            context_path.write_text("context")
            questions_path = project_dir / "questions.json"
            questions_path.write_text('{"arch": ')

            old_cwd = Path.cwd()
            os.chdir(project_dir)
            try:
                with patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py",
                        "--context",
                        str(context_path),
                        "--topic",
                        "bad-questions",
                        "--project",
                        str(project_dir),
                        "--questions",
                        str(questions_path),
                        "--no-scout",
                    ],
                ):
                    rc = model_review.main()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(rc, 1)


class ModelReviewContextBuildTest(unittest.TestCase):
    def test_relative_context_files_resolve_from_project_not_caller_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_dir = root / "review"
            review_dir.mkdir()
            project_dir = root / "project"
            project_dir.mkdir()
            (project_dir / "context.txt").write_text("project-owned context")
            foreign_cwd = root / "foreign"
            foreign_cwd.mkdir()

            old_cwd = Path.cwd()
            os.chdir(foreign_cwd)
            try:
                ctx_files = model_review.build_context(
                    review_dir,
                    project_dir,
                    context_file=None,
                    axis_names=["formal"],
                    context_file_specs=["context.txt"],
                )
            finally:
                os.chdir(old_cwd)

            packet = ctx_files["formal"].content_path.read_text()
            self.assertIn("project-owned context", packet)
            self.assertNotIn("read failed", packet)

    def test_declared_missing_context_file_fails_before_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_dir = root / "review"
            review_dir.mkdir()
            project_dir = root / "project"
            project_dir.mkdir()

            with self.assertRaisesRegex(ValueError, "could not be loaded: missing"):
                model_review.build_context(
                    review_dir,
                    project_dir,
                    context_file=None,
                    axis_names=["formal"],
                    context_file_specs=["missing.md"],
                )

    def test_review_directory_is_owned_by_target_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project_dir = root / "project"
            project_dir.mkdir()
            foreign_cwd = root / "foreign"
            foreign_cwd.mkdir()

            old_cwd = Path.cwd()
            os.chdir(foreign_cwd)
            try:
                with patch.object(model_review.os, "urandom", return_value=b"\x01\x02\x03"):
                    review_dir = model_review.create_review_dir(project_dir, "packet ownership")
            finally:
                os.chdir(old_cwd)

            self.assertEqual(review_dir.parent, project_dir / ".model-review")
            self.assertTrue(review_dir.name.endswith("-packet-ownership-010203"))

    def test_review_of_a_linked_worktree_lands_in_the_primary_checkout(self) -> None:
        """A lane worktree is deleted when it retires; its ignored .model-review went with it."""
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve()
            primary = root / "primary"
            lane = root / "lane"
            git = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run([*git, "init", "-q", str(primary)], check=True)
            subprocess.run([*git, "-C", str(primary), "commit", "-q", "--allow-empty", "-m", "seed"], check=True)
            subprocess.run([*git, "-C", str(primary), "worktree", "add", "-q", "--detach", str(lane)], check=True)
            (primary / "scripts").mkdir()

            from_lane = model_review.create_review_dir(lane, "lane review")
            from_primary_subdir = model_review.create_review_dir(primary / "scripts", "subdir review")

            self.assertEqual(from_lane.parent, primary / ".model-review")
            self.assertFalse((lane / ".model-review").exists())
            # The primary checkout keeps today's placement, subdirectory projects included.
            self.assertEqual(from_primary_subdir.parent, primary / "scripts" / ".model-review")

    def test_build_context_drops_file_specs_when_budget_is_tiny(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_dir = root / "review"
            review_dir.mkdir()
            project_dir = root / "project"
            project_dir.mkdir()
            context_file = project_dir / "context.txt"
            context_file.write_text("A" * 4000)

            ctx_files = model_review.build_context(
                review_dir,
                project_dir,
                context_file=None,
                axis_names=["formal"],
                context_file_specs=[str(context_file)],
                budget_limit_override=120,
            )

            shared_ctx = ctx_files["formal"]
            manifest = json.loads(shared_ctx.manifest_path.read_text())
            dropped = manifest["packet_metadata"]["budget_enforcement"]["dropped_blocks"]
            self.assertTrue(dropped)
            self.assertEqual(dropped[0]["block_title"], str(context_file))

    def test_build_context_keeps_explicit_context_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            review_dir = root / "review"
            review_dir.mkdir()
            project_dir = root / "project"
            project_dir.mkdir()
            context_file = project_dir / "assembled.md"
            context_file.write_text("B" * 4000)

            ctx_files = model_review.build_context(
                review_dir,
                project_dir,
                context_file=context_file,
                axis_names=["formal"],
                budget_limit_override=120,
            )

            shared_ctx = ctx_files["formal"]
            manifest = json.loads(shared_ctx.manifest_path.read_text())
            dropped = manifest["packet_metadata"]["budget_enforcement"]["dropped_blocks"]
            self.assertEqual(dropped, [])
            self.assertIn(str(context_file), shared_ctx.content_path.read_text())


class PremiseScoutTest(unittest.TestCase):
    def test_run_premise_scout_skips_without_binary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td) / "run"
            review_dir.mkdir()
            project = Path(td) / "proj"
            project.mkdir()
            ctx = project / "plan.md"
            ctx.write_text("# plan\nconvert foo() everywhere")
            with patch.object(model_review, "_resolve_codex_bin", return_value=None):
                result = model_review.run_premise_scout(
                    review_dir=review_dir,
                    project_dir=project,
                    context_path=ctx,
                    topic="foo conversion",
                    question="verify callers",
                )
            self.assertTrue(result.skipped)
            self.assertIsNone(result.conviction)
            self.assertTrue(result.json_path and result.json_path.exists())
            data = json.loads(result.json_path.read_text())
            self.assertTrue(data.get("skipped"))
            self.assertIsNone(data.get("conviction_after"))

    def _scout_fixture(self, td: str) -> tuple[Path, Path, Path]:
        review_dir = Path(td) / "run"
        review_dir.mkdir()
        project = Path(td) / "proj"
        project.mkdir()
        ctx = project / "plan.md"
        ctx.write_text("# plan\nconvert foo() everywhere")
        return review_dir, project, ctx

    @staticmethod
    def _fake_codex(outcomes: list[tuple[int, str, str]], calls: list[list[str]]):
        """Each outcome: (exit_code, final_message, jsonl_stdout). Writes -o like codex."""

        def run(cmd, **kwargs):
            calls.append(list(cmd))
            code, message, events = outcomes[len(calls) - 1]
            if message:
                Path(cmd[cmd.index("-o") + 1]).write_text(message)
            return subprocess.CompletedProcess(cmd, code, stdout=events, stderr="")

        return run

    def test_premise_scout_runs_codex_read_only_on_astra_low(self) -> None:
        usage = {"input_tokens": 900, "output_tokens": 40, "reasoning_output_tokens": 12}
        events = json.dumps({"type": "turn.completed", "usage": usage}) + "\n"
        message = '## Premises checked\n- ok\n```json\n{"conviction_after": "high"}\n```'
        calls: list[list[str]] = []
        with tempfile.TemporaryDirectory() as td:
            review_dir, project, ctx = self._scout_fixture(td)
            with (
                patch.object(model_review, "_resolve_codex_bin", return_value="/usr/bin/codex"),
                patch.object(
                    model_review.subprocess, "run", self._fake_codex([(0, message, events)], calls)
                ),
            ):
                result = model_review.run_premise_scout(
                    review_dir=review_dir,
                    project_dir=project,
                    context_path=ctx,
                    topic="foo conversion",
                    question="verify callers",
                )
            self.assertFalse(result.skipped)
            self.assertEqual(result.conviction, "high")
            cmd = calls[0]
            self.assertEqual(cmd[:2], ["/usr/bin/codex", "exec"])
            self.assertEqual(cmd[cmd.index("-s") + 1], "read-only")
            self.assertEqual(cmd[cmd.index("-C") + 1], str(project.resolve()))
            self.assertEqual(cmd[cmd.index("-m") + 1], "gpt-6.3-astra")
            self.assertIn("model_reasoning_effort=low", cmd)
            data = json.loads(result.json_path.read_text())
            self.assertEqual(data["served_model"], "gpt-6.3-astra")
            self.assertEqual(data["reasoning_effort"], "low")
            self.assertEqual(data["usage"], usage)
            self.assertIn("Premises checked", result.markdown_path.read_text())

    def test_premise_scout_falls_back_to_sol_high_on_plan_limit(self) -> None:
        limit = json.dumps(
            {"type": "error", "message": "You've hit your usage limit. Try again at 4:21 PM."}
        )
        message = '```json\n{"conviction_after": "medium"}\n```'
        calls: list[list[str]] = []
        with tempfile.TemporaryDirectory() as td:
            review_dir, project, ctx = self._scout_fixture(td)
            with (
                patch.object(model_review, "_resolve_codex_bin", return_value="/usr/bin/codex"),
                patch.object(
                    model_review.subprocess,
                    "run",
                    self._fake_codex([(1, "", limit + "\n"), (0, message, "")], calls),
                ),
            ):
                result = model_review.run_premise_scout(
                    review_dir=review_dir,
                    project_dir=project,
                    context_path=ctx,
                    topic="t",
                    question="q",
                )
            self.assertFalse(result.skipped)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[1][calls[1].index("-m") + 1], "gpt-6.2-sol")
            self.assertIn("model_reasoning_effort=high", calls[1])
            data = json.loads(result.json_path.read_text())
            self.assertEqual(data["served_model"], "gpt-6.2-sol")
            self.assertEqual([a["model"] for a in data["attempts"]], ["gpt-6.3-astra", "gpt-6.2-sol"])

    def test_premise_scout_does_not_fall_back_on_other_failures(self) -> None:
        calls: list[list[str]] = []
        failure = json.dumps({"type": "error", "message": "stream disconnected"}) + "\n"
        with tempfile.TemporaryDirectory() as td:
            review_dir, project, ctx = self._scout_fixture(td)
            with (
                patch.object(model_review, "_resolve_codex_bin", return_value="/usr/bin/codex"),
                patch.object(
                    model_review.subprocess, "run", self._fake_codex([(1, "", failure)], calls)
                ),
            ):
                result = model_review.run_premise_scout(
                    review_dir=review_dir,
                    project_dir=project,
                    context_path=ctx,
                    topic="t",
                    question="q",
                )
            self.assertTrue(result.skipped)
            self.assertEqual(len(calls), 1)
            self.assertIn("stream disconnected", result.skip_reason)

    def test_composer_axis_is_retired_with_pointer(self) -> None:
        with self.assertRaisesRegex(ValueError, "retired 2026-10-07"):
            model_review.resolve_axes("standard,composer")

    def test_check_scout_conviction_gate_blocks_low_irreversible(self) -> None:
        scout = model_review.PremiseScoutResult(
            skipped=False,
            skip_reason=None,
            markdown_path=Path("/tmp/x.md"),
            json_path=Path("/tmp/x.json"),
            conviction="low",
        )
        self.assertEqual(
            model_review.check_scout_conviction_gate(scout, irreversible=True, force=False),
            3,
        )
        self.assertIsNone(
            model_review.check_scout_conviction_gate(scout, irreversible=True, force=True)
        )
        self.assertIsNone(
            model_review.check_scout_conviction_gate(scout, irreversible=False, force=False)
        )

    def test_check_scout_gate_ignores_skipped(self) -> None:
        scout = model_review.PremiseScoutResult(
            skipped=True,
            skip_reason="no binary",
            markdown_path=None,
            json_path=Path("/tmp/x.json"),
            conviction=None,
        )
        self.assertIsNone(
            model_review.check_scout_conviction_gate(scout, irreversible=True, force=False)
        )

    def test_build_context_includes_premise_scout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td) / "run"
            review_dir.mkdir()
            project = Path(td) / "proj"
            project.mkdir()
            ctx = project / "plan.md"
            ctx.write_text("plan body")
            scout_md = review_dir / "premise-scout.md"
            scout_md.write_text("## Premises checked\n- foo has zero callers")
            ctx_files = model_review.build_context(
                review_dir,
                project,
                ctx,
                ["arch"],
                premise_scout_path=scout_md,
            )
            text = ctx_files["arch"].content_path.read_text()
            self.assertIn("Premise Scout", text)
            self.assertIn("zero callers", text)

    def test_should_run_premise_scout(self) -> None:
        self.assertTrue(
            model_review.should_run_premise_scout(
                scout=True, context_scope="repo", has_context=True
            )
        )
        self.assertFalse(
            model_review.should_run_premise_scout(
                scout=True, context_scope="packet", has_context=True
            )
        )
        self.assertFalse(
            model_review.should_run_premise_scout(
                scout=False, context_scope="repo", has_context=True
            )
        )

    def test_extract_json_block(self) -> None:
        text = 'intro\n```json\n{"fork": "x", "conviction_after": "high"}\n```\n'
        parsed = model_review._extract_json_block(text)
        self.assertEqual(parsed["conviction_after"], "high")


class DispatchBudgetTest(unittest.TestCase):
    def test_no_budget_allows_all(self) -> None:
        budget = model_review.DispatchBudget.from_seconds(None)
        self.assertFalse(budget.active)
        self.assertTrue(budget.can_start(600))

    def test_skip_when_remaining_less_than_profile(self) -> None:
        budget = model_review.DispatchBudget(
            deadline_mono=time.monotonic() + 90,
            total_seconds=480,
        )
        self.assertFalse(budget.can_start(600))

    def test_budget_insufficient_for_profile_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            budget = model_review.DispatchBudget(
                deadline_mono=time.monotonic() + 400,
                total_seconds=480,
            )
            entry = model_review._budget_skipped_axis("arch", rd, budget, profile_timeout=600)
            self.assertEqual(entry["failure_reason"], "budget_insufficient_for_profile")

    def test_axis_budget_restarts_after_scout_phase(self) -> None:
        """Scout wall time must not reduce the axis dispatch budget."""
        budget_before_scout = model_review.DispatchBudget.from_seconds(650)
        rem_before = budget_before_scout.remaining()
        time.sleep(0.05)
        rem_after_scout = budget_before_scout.remaining()
        self.assertLess(rem_after_scout, rem_before)
        budget_for_axes = model_review.DispatchBudget.from_seconds(650)
        self.assertGreater(budget_for_axes.remaining(), rem_after_scout)

    def test_start_when_remaining_fits_profile(self) -> None:
        budget = model_review.DispatchBudget(
            deadline_mono=time.monotonic() + 650,
        )
        self.assertTrue(budget.can_start(600))

    def test_budget_equal_to_profile_timeout_still_starts(self) -> None:
        """Regression: a budget sized EQUAL to the axis timeout (the review_gate triage
        default — 600s budget, deep_review/gpt_general resolve to 600s) must NOT skip.
        Before the start grace, sub-second setup elapsed since from_seconds() left
        remaining fractionally < timeout, so EVERY axis skipped as 'budget_exhausted'
        and the cross-model review produced zero output (genomics 2026-07-01)."""
        budget = model_review.DispatchBudget.from_seconds(600)
        time.sleep(0.02)  # simulate setup elapsed since budget creation
        self.assertLess(budget.remaining(), 600)  # remaining is now fractionally < timeout
        self.assertTrue(budget.can_start(600))  # ...but the start grace lets it dispatch

    def test_wait_timeout_uses_remaining(self) -> None:
        budget = model_review.DispatchBudget(
            deadline_mono=time.monotonic() + 100,
        )
        self.assertGreaterEqual(budget.wait_timeout(1230), 95)
        self.assertLessEqual(budget.wait_timeout(1230), 100)

    def test_apply_dispatch_manifest(self) -> None:
        import argparse

        manifest = {
            "dispatch_policy": {
                "premise_scout": False,
                "context_scope": "packet",
                "budget_seconds": 300,
            },
            "layers": {"design": {"axes": "cross2"}},
            "preset": "cross4",
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(manifest, f)
            path = Path(f.name)
        try:
            args = argparse.Namespace(
                scout=None,
                context_scope=None,
                budget_seconds=None,
                irreversible=False,
                cross_talk=False,
                axes=None,
                extract=None,
                verify=None,
            )
            model_review.apply_dispatch_manifest(args, path)
            self.assertFalse(args.scout)
            self.assertEqual(args.context_scope, "packet")
            self.assertEqual(args.budget_seconds, 300)
            self.assertEqual(args.axes, "cross2")
        finally:
            path.unlink()

    def test_dispatch_manifest_blockers(self) -> None:
        blockers = model_review.dispatch_manifest_blockers(
            {"blockers": ["dead refs in packet: foo.py"]}
        )
        self.assertEqual(len(blockers), 1)

    def test_apply_dispatch_manifest_extract_verify(self) -> None:
        import argparse

        manifest = {
            "dispatch_policy": {},
            "layers": {"design": {"extract": False, "verify": True, "axes": "standard"}},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(manifest, f)
            path = Path(f.name)
        try:
            args = argparse.Namespace(
                scout=None,
                context_scope=None,
                budget_seconds=None,
                irreversible=False,
                cross_talk=False,
                axes=None,
                extract=None,
                verify=None,
            )
            model_review.apply_dispatch_manifest(args, path)
            self.assertFalse(args.extract)
            self.assertTrue(args.verify)
        finally:
            path.unlink()

    def test_profile_resolved_timeout_high(self) -> None:
        t = model_review._profile_resolved_timeout("formal_review")
        self.assertGreaterEqual(t, 600)

    def test_dispatch_uses_resolved_timeout_for_arch(self) -> None:
        t = model_review._resolved_axis_timeout("arch")
        self.assertGreaterEqual(t, 600)

    def test_write_execution_receipt_partial(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            dispatch_result = {
                "arch": {"exit_code": 0, "size": 100, "model": "gemini"},
                "gaps": {
                    "exit_code": 1,
                    "size": 0,
                    "failure_reason": "budget_exhausted",
                    "budget_remaining_seconds": 30,
                    "profile_timeout": 600,
                },
                "elapsed_seconds": 12.3,
            }
            path = model_review.write_execution_receipt(
                rd,
                axis_names=["arch", "gaps"],
                dispatch_result=dispatch_result,
                effective_policy={"axes": "cross2"},
            )
            receipt = json.loads(path.read_text())
            self.assertEqual(
                receipt["schema_version"], model_review.EXECUTION_RECEIPT_SCHEMA_VERSION
            )
            self.assertEqual(receipt["overall"], "partial")
            self.assertEqual(receipt["axes"]["gaps"]["status"], "skipped_budget")


class PreflightTest(unittest.TestCase):
    def test_selected_gpt_route_is_probed_and_quota_failure_still_blocks(self) -> None:
        import subprocess

        for verdict, exit_code in [("available", 0), ("unavailable", 6)]:
            calls = []

            def fake_run(args, **_kwargs):
                calls.append(args)
                if args[1] == "probe":
                    return self._completed(args, exit_code=exit_code,
                                           stdout=json.dumps({"verdict": verdict}))
                return self._completed(args, exit_code=0, stdout="{}")

            with (
                tempfile.TemporaryDirectory() as temp_dir,
                patch("shutil.which", return_value="/usr/bin/llmx"),
                patch.object(subprocess, "run", side_effect=fake_run),
            ):
                rc = model_review.run_preflight(Path(temp_dir), subscription_model="gpt-6.3-astra")
            self.assertEqual(rc, 0 if exit_code == 0 else 1)
            dry = next(args for args in calls if args[1] == "chat")
            live = next(args for args in calls if args[1] == "probe")
            self.assertEqual(dry[dry.index("-m") + 1], "gpt-6.3-astra")
            self.assertEqual(live[live.index("--model") + 1], "gpt-6.3-astra")
            self.assertEqual(live[live.index("--provider") + 1], "openai")
            self.assertFalse([item for args in calls for item in args if str(item).startswith("claude-")])

    @staticmethod
    def _completed(args: list[str], *, exit_code: int, stdout: str, stderr: str = "") -> object:
        import subprocess

        return subprocess.CompletedProcess(args, exit_code, stdout=stdout, stderr=stderr)

    def _run_preflight(
        self, probe_payload: dict | None, *, probe_exit: int, probe_stderr: str = ""
    ) -> tuple[int, dict]:
        import subprocess

        def fake_run(args, **_kwargs):
            if args[1:3] == ["info", "--json"]:
                return self._completed(args, exit_code=0, stdout='{"cli_providers": {}}')
            if args[1:3] == ["chat", "--dry-run"]:
                return self._completed(
                    args,
                    exit_code=0,
                    stdout='{"auth": "subscription", "transport": "claude-cli"}',
                )
            if args[1] == "probe":
                return self._completed(
                    args,
                    exit_code=probe_exit,
                    stdout="" if probe_payload is None else json.dumps(probe_payload),
                    stderr=probe_stderr,
                )
            raise AssertionError(f"unexpected preflight subprocess: {args}")

        with tempfile.TemporaryDirectory() as temp_dir:
            old_cwd = Path.cwd()
            os.chdir(temp_dir)
            try:
                with (
                    patch("shutil.which", return_value="/usr/bin/llmx"),
                    patch.object(subprocess, "run", side_effect=fake_run),
                ):
                    return_code = model_review.run_preflight(Path(temp_dir))
                payload = json.loads(
                    (Path(temp_dir) / ".model-review/preflight-latest.json").read_text()
                )
            finally:
                os.chdir(old_cwd)
        return return_code, payload

    def test_dry_run_green_does_not_hide_live_quota_failure(self) -> None:
        return_code, payload = self._run_preflight(
            {
                "verdict": "unavailable",
                "cached": False,
                "error_type": "quota_exhausted",
                "status_code": 429,
            },
            probe_exit=6,
        )
        self.assertEqual(return_code, 1)
        self.assertTrue(payload["dry_run_subscription"]["ok"])
        self.assertFalse(payload["live_subscription_entitlement"]["ok"])
        self.assertEqual(payload["live_subscription_entitlement"]["exit_code"], 6)

    def test_live_probe_crash_keeps_the_traceback_cause(self) -> None:
        frames = "".join(
            f'  File "/llmx/probe.py", line {line}, in _write_cached_result\n    descriptor = ...\n'
            for line in range(40)
        )
        cause = "PermissionError: [Errno 1] Operation not permitted: '/cache/llmx/probes/.x.tmp'"
        return_code, payload = self._run_preflight(
            None, probe_exit=1, probe_stderr=f"Traceback (most recent call last):\n{frames}{cause}\n"
        )
        live = payload["live_subscription_entitlement"]
        self.assertEqual(return_code, 1)
        self.assertEqual(live["verdict"], "unparseable")
        self.assertIn(cause, live["stderr"])
        self.assertTrue(live["stderr"].startswith("Traceback"))
        self.assertLessEqual(len(live["stderr"]), 403)

    def test_live_available_is_required_for_green_preflight(self) -> None:
        return_code, payload = self._run_preflight(
            {
                "verdict": "available",
                "cached": True,
                "checked_at": "2026-07-10T17:36:35+00:00",
                "expires_at": "2026-07-10T17:51:35+00:00",
                "error_type": None,
                "status_code": 0,
            },
            probe_exit=0,
        )
        self.assertEqual(return_code, 0)
        self.assertTrue(payload["live_subscription_entitlement"]["ok"])
        self.assertTrue(payload["live_subscription_entitlement"]["cached"])
        self.assertNotIn("grok_preflight", payload)

    def test_grok_probe_is_opt_in_and_uses_requested_project(self) -> None:
        import subprocess

        def fake_run(args, **_kwargs):
            if args[1:3] == ["info", "--json"]:
                return self._completed(args, exit_code=0, stdout='{"cli_providers": {}}')
            if args[1:3] == ["chat", "--dry-run"]:
                return self._completed(
                    args,
                    exit_code=0,
                    stdout='{"auth": "subscription", "transport": "claude-cli"}',
                )
            if args[1] == "probe":
                return self._completed(
                    args,
                    exit_code=0,
                    stdout='{"verdict": "available", "status_code": 0}',
                )
            raise AssertionError(f"unexpected preflight subprocess: {args}")

        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            with (
                patch("shutil.which", return_value="/usr/bin/llmx"),
                patch.object(subprocess, "run", side_effect=fake_run),
                patch.object(
                    model_review,
                    "run_grok_preflight",
                    return_value=(0, {"ok": True, "model": "grok-4.7-high"}),
                ) as grok_preflight,
            ):
                return_code = model_review.run_preflight(project_dir, include_grok=True)
            payload = json.loads((project_dir / ".model-review/preflight-latest.json").read_text())

        self.assertEqual(return_code, 0)
        grok_preflight.assert_called_once_with(project_dir.resolve())
        self.assertTrue(payload["grok_preflight"]["ok"])


class GeminiPreflightTest(unittest.TestCase):
    """On 2026-10-11 an API_KEY_INVALID key passed preflight and failed the Gemini axes."""

    @staticmethod
    def _gemini_run(*, exit_code: int, reply: str | None, stderr: str = ""):
        def fake_run(args, **kwargs):
            assert args[1:4] == ["chat", "-m", model_review.GEMINI_PRIMARY_MODEL], args
            if reply is not None:
                Path(args[args.index("-o") + 1]).write_text(reply)
            return subprocess.CompletedProcess(args, exit_code, stdout="", stderr=stderr)

        return fake_run

    def _probe(self, **kwargs) -> dict:
        with (
            patch("shutil.which", return_value="/usr/bin/llmx"),
            patch.object(subprocess, "run", side_effect=self._gemini_run(**kwargs)),
        ):
            return model_review.run_gemini_preflight()

    def test_probe_uses_the_overridden_gemini_model(self) -> None:
        # 2026-11-20: `--model arch=gemini-4-neon` moved the axis, but the probe's default
        # argument, bound at definition, still sent Carbon.
        core = model_review.dispatch_core
        saved_profiles = dict(core.PROFILES)
        saved_label = model_review.AXES["arch"]["label"]
        saved_primary = model_review.GEMINI_PRIMARY_MODEL
        saved_fallback = model_review.GEMINI_FALLBACK_MODEL
        try:
            model_review.apply_axis_overrides({"arch": "gemini-4-neon"}, {}, ["arch", "correctness"])
            self.assertEqual(model_review.GEMINI_PRIMARY_MODEL, "gemini-4-neon")
            self.assertTrue(self._probe(exit_code=0, reply="OK")["ok"])
        finally:
            core.PROFILES.clear()
            core.PROFILES.update(saved_profiles)
            model_review.AXES["arch"]["label"] = saved_label
            model_review.GEMINI_PRIMARY_MODEL = saved_primary
            model_review.GEMINI_FALLBACK_MODEL = saved_fallback

    def test_invalid_key_fails_the_probe(self) -> None:
        check = self._probe(exit_code=1, reply=None, stderr="400 API_KEY_INVALID: key not valid")
        self.assertFalse(check["ok"])
        self.assertIn("API_KEY_INVALID", check["stderr"])

    def test_live_ok_reply_passes(self) -> None:
        self.assertTrue(self._probe(exit_code=0, reply="OK")["ok"])

    def test_exit_zero_without_a_reply_fails(self) -> None:
        self.assertFalse(self._probe(exit_code=0, reply="")["ok"])

    def test_rate_limit_is_degraded_not_failed(self) -> None:
        check = self._probe(exit_code=3, reply=None)
        self.assertTrue(check["ok"])
        self.assertIn("rate limited", check["degraded"])

    def test_failed_gemini_probe_fails_the_whole_preflight(self) -> None:
        gemini_run = self._gemini_run(exit_code=1, reply=None, stderr="API_KEY_INVALID")

        def fake_run(args, **kwargs):
            if args[1:3] == ["info", "--json"]:
                return subprocess.CompletedProcess(args, 0, stdout='{"cli_providers": {}}')
            if args[1:3] == ["chat", "--dry-run"]:
                return subprocess.CompletedProcess(args, 0, stdout='{"auth": "subscription"}')
            if args[1] == "probe":
                return subprocess.CompletedProcess(
                    args, 0, stdout='{"verdict": "available", "status_code": 0}'
                )
            return gemini_run(args, **kwargs)

        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            with (
                patch("shutil.which", return_value="/usr/bin/llmx"),
                patch.object(subprocess, "run", side_effect=fake_run),
            ):
                return_code = model_review.run_preflight(project_dir, include_gemini=True)
            payload = json.loads((project_dir / ".model-review/preflight-latest.json").read_text())

        self.assertEqual(return_code, 1)
        self.assertFalse(payload["gemini_preflight"]["ok"])

    def test_gemini_probe_follows_the_requested_axes(self) -> None:
        self.assertTrue(model_review.preflight_needs_gemini(set()))
        self.assertTrue(model_review.preflight_needs_gemini({"standard"}))
        self.assertTrue(model_review.preflight_needs_gemini({"correctness", "arch"}))
        self.assertFalse(model_review.preflight_needs_gemini({"correctness", "formal"}))
        self.assertFalse(model_review.preflight_needs_gemini({"grok"}))


class GrokPreflightTest(unittest.TestCase):
    @staticmethod
    def _completed(args: list[str], *, exit_code: int, stdout: str = "", stderr: str = ""):
        return model_review.subprocess.CompletedProcess(
            args, exit_code, stdout=stdout, stderr=stderr
        )

    def test_exact_registry_and_unrevealed_repo_canary_are_required(self) -> None:
        calls: list[tuple[list[str], dict]] = []

        def fake_cursor(args, **kwargs):
            calls.append((list(args), dict(kwargs)))
            if args[1:] == ["models"]:
                return self._completed(
                    args,
                    exit_code=0,
                    stdout="grok-4.7-high - Cursor Grok 4.7\n",
                )
            prompt = str(kwargs.get("input_text") or "")
            if "current git commit" in prompt:
                self.assertNotIn("abc123def456", prompt)
                return self._completed(args, exit_code=0, stdout="GROK45_REPO_OK abc123def456\n")
            raise AssertionError(f"unexpected preflight subprocess: {args}")

        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            with (
                patch.object(
                    model_review,
                    "_resolve_cursor_agent_bin",
                    return_value="/usr/bin/cursor-agent",
                ),
                patch.object(
                    model_review, "_run_cursor_command", side_effect=fake_cursor
                ) as cursor_run,
                patch.object(
                    model_review.subprocess,
                    "run",
                    return_value=self._completed(["git"], exit_code=0, stdout="abc123def456\n"),
                ),
            ):
                return_code, payload = model_review.run_grok_preflight(project_dir)

        self.assertEqual(return_code, 0)
        self.assertTrue(payload["registry"]["exact_slug_present"])
        self.assertTrue(payload["repo_canary"]["response_exact_ok"])
        cursor_dispatches = [args for args, _ in calls if "--model" in args]
        self.assertEqual(len(cursor_dispatches), 1)
        for command in cursor_dispatches:
            self.assertEqual(command[command.index("--mode") + 1], "ask")
            self.assertEqual(command[command.index("--model") + 1], "grok-4.7-high")
            self.assertEqual(command[command.index("--workspace") + 1], str(project_dir.resolve()))
        cursor_calls = [call for call in cursor_run.call_args_list if "--model" in call.args[0]]
        self.assertEqual(len(cursor_calls), 1)
        self.assertTrue(all(call.kwargs["cwd"] == project_dir.resolve() for call in cursor_calls))

    def test_missing_exact_registry_slug_stops_before_model_dispatch(self) -> None:
        completed = self._completed(
            ["cursor-agent", "models"],
            exit_code=0,
            stdout="grok-4.7-low - Grok 4.7 Low\n",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(
                    model_review,
                    "_resolve_cursor_agent_bin",
                    return_value="/usr/bin/cursor-agent",
                ),
                patch.object(model_review, "_run_cursor_command", return_value=completed) as run,
            ):
                return_code, payload = model_review.run_grok_preflight(Path(temp_dir))

        self.assertEqual(return_code, 1)
        self.assertFalse(payload["registry"]["exact_slug_present"])
        self.assertEqual(run.call_count, 1)

    def test_repo_canary_cannot_pass_by_echoing_a_prompted_hash(self) -> None:
        def fake_cursor(args, **kwargs):
            if args[1:] == ["models"]:
                return self._completed(
                    args,
                    exit_code=0,
                    stdout="grok-4.7-high - Cursor Grok 4.7\n",
                )
            prompt = str(kwargs.get("input_text") or "")
            self.assertNotIn("abc123def456", prompt)
            return self._completed(args, exit_code=0, stdout="GROK45_REPO_OK 000000000000\n")

        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(
                    model_review,
                    "_resolve_cursor_agent_bin",
                    return_value="/usr/bin/cursor-agent",
                ),
                patch.object(model_review, "_run_cursor_command", side_effect=fake_cursor),
                patch.object(
                    model_review.subprocess,
                    "run",
                    return_value=self._completed(["git"], exit_code=0, stdout="abc123def456\n"),
                ),
            ):
                return_code, payload = model_review.run_grok_preflight(Path(temp_dir))

        self.assertEqual(return_code, 1)
        self.assertFalse(payload["repo_canary"]["response_exact_ok"])

    def test_repo_canary_clears_receipts_and_uses_exact_first_twelve(self) -> None:
        full_head = "abc123def4567890abc123def4567890abc123de"

        def fake_cursor(args, **kwargs):
            if args[1:] == ["models"]:
                return self._completed(
                    args,
                    exit_code=0,
                    stdout="grok-4.7-high - Cursor Grok 4.7\n",
                )
            project_dir = Path(kwargs["cwd"])
            self.assertFalse((project_dir / ".model-review/grok-preflight-latest.json").exists())
            self.assertFalse((project_dir / ".model-review/preflight-latest.json").exists())
            return self._completed(args, exit_code=0, stdout="GROK45_REPO_OK abc123def456\n")

        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            receipt_dir = project_dir / ".model-review"
            receipt_dir.mkdir()
            for name in ("grok-preflight-latest.json", "preflight-latest.json"):
                (receipt_dir / name).write_text(
                    json.dumps({"expected": f"GROK45_REPO_OK {full_head[:12]}"})
                )
            with (
                patch.object(
                    model_review,
                    "_resolve_cursor_agent_bin",
                    return_value="/usr/bin/cursor-agent",
                ),
                patch.object(model_review, "_run_cursor_command", side_effect=fake_cursor),
                patch.object(
                    model_review.subprocess,
                    "run",
                    return_value=self._completed(["git"], exit_code=0, stdout=f"{full_head}\n"),
                ) as git_run,
            ):
                return_code, payload = model_review.run_grok_preflight(project_dir)

        self.assertEqual(return_code, 0)
        self.assertEqual(payload["workspace_hygiene"]["prior_receipts_removed"], 2)
        self.assertEqual(payload["repo_head"]["challenge_length"], 12)
        self.assertNotIn(full_head[:12], json.dumps(payload))
        self.assertEqual(git_run.call_args.args[0][-3:], ["rev-parse", "--verify", "HEAD"])


class VerifyClaimsAnchorResolutionTest(unittest.TestCase):
    """Regression: a finding citing a leading-slash / absolute path must not crash
    the --verify pass. Python 3.13's Path.rglob raises
    NotImplementedError("Non-relative patterns are unsupported") on a non-relative
    pattern; _filtered_rglob normalizes with lstrip('/'). The structured `file` field
    bypasses the body-regex (which requires a relative start), so it is the path that
    reaches the resolver with a leading slash. Bug: /critique close 2026-06-18 — a
    "/eval/SKILL.md" anchor aborted the whole verify pass after extraction.
    """

    def _verify_one(self, file_anchor: str, project_dir: str, sibling_roots=None) -> Path:
        review_dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(review_dir, ignore_errors=True))
        (review_dir / "findings.json").write_text(
            json.dumps(
                {
                    "findings": [
                        {
                            "id": 1,
                            "title": "leading-slash anchor",
                            "file": file_anchor,
                            "line": 0,
                            "description": "d",
                            "fix": "f",
                        }
                    ]
                }
            )
        )
        disp = review_dir / "disposition.md"
        disp.write_text("# Review Findings\n\n1. **[HIGH]** leading-slash anchor\n")
        out = model_review.verify_claims(
            review_dir, str(disp), Path(project_dir), sibling_roots=sibling_roots or []
        )
        return Path(out)

    def test_leading_slash_anchor_does_not_crash_verify(self) -> None:
        # Pre-fix this raised NotImplementedError and aborted the whole pass.
        with tempfile.TemporaryDirectory() as proj:
            out = self._verify_one("/eval/SKILL.md", proj)
            self.assertTrue(out.exists())
            self.assertEqual(out.name, "verified-disposition.md")

    def test_leading_slash_with_sibling_root_does_not_crash(self) -> None:
        # The original crash path was invoked with --sibling-roots; the sibling
        # basename search is also routed through _filtered_rglob.
        with tempfile.TemporaryDirectory() as proj, tempfile.TemporaryDirectory() as sib:
            out = self._verify_one("/eval/SKILL.md", proj, sibling_roots=[Path(sib)])
            self.assertTrue(out.exists())


class VerifyClaimsExistingFileTest(unittest.TestCase):
    """Regression: claims citing files that exist were labelled HALLUCINATED
    ("<file> not found"). 2026-10-14 immigration-research reviews, five rows:
    - builder.py (24 files), RESULT.md (254): "ambiguous" returns found_path=None,
      and the missing branch tested found_path before the ambiguous branch;
    - premise-scout.md: the review's own packet file, under the excluded .model-review/;
    - "model.json" in the text was captured as "model.js" (2 model.json files); the
      saved-review probe also found .cljc -> .clj, .tsv -> .ts, square.shift -> square.sh.
    A file that exists nowhere must still read HALLUCINATED.
    """

    def _verify(
        self, descriptions: list[str], files: list[str], packet: tuple[str, ...] = ()
    ) -> dict[int, tuple[str, str]]:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        project = Path(td.name) / "project"
        for rel in files:
            (project / rel).parent.mkdir(parents=True, exist_ok=True)
            (project / rel).write_text("placeholder\n")
        review_dir = project / ".model-review" / "2026-10-14-run"
        review_dir.mkdir(parents=True)
        sources = []
        for name in packet:
            (review_dir / name).write_text("scout totals\n")
            sources.append(str(review_dir / name))
        (review_dir / "shared-context.manifest.json").write_text(
            json.dumps({"source_paths": sources})
        )
        findings = [
            {"id": i, "title": f"finding {i}", "description": d, "file": "", "line": 0, "fix": ""}
            for i, d in enumerate(descriptions, 1)
        ]
        (review_dir / "findings.json").write_text(json.dumps({"findings": findings}))
        disposition = review_dir / "disposition.md"
        disposition.write_text("# Review Findings\n\n1. placeholder\n")
        out = Path(model_review.verify_claims(review_dir, str(disposition), project))
        rows = {}
        for line in out.read_text().splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) == 6 and cells[1].isdigit():
                rows[int(cells[1])] = (cells[2], cells[4])
        return rows

    def test_basename_with_several_matches_is_ambiguous_not_hallucinated(self) -> None:
        rows = self._verify(
            ["Trace builder.py before revising the low end.", "Fix nowhere.py first."],
            files=["lane_a/builder.py", "lane_b/builder.py"],
        )
        self.assertEqual(rows[1][0], "INCONCLUSIVE")
        self.assertIn("builder.py matched multiple files", rows[1][1])
        self.assertEqual(rows[2], ("HALLUCINATED", "nowhere.py not found"))

    def test_packet_file_under_model_review_is_grounded(self) -> None:
        rows = self._verify(
            ["Totals agree with premise-scout.md.", "Totals agree with ghost-scout.md."],
            files=[".model-review/2026-10-13-other/premise-scout.md"],
            packet=("premise-scout.md",),
        )
        self.assertNotEqual(rows[1][0], "HALLUCINATED")
        self.assertIn(".model-review/2026-10-14-run/premise-scout.md", rows[1][1])
        self.assertEqual(rows[2], ("HALLUCINATED", "ghost-scout.md not found"))

    def test_extension_must_end_the_name(self) -> None:
        rows = self._verify(
            [
                "The reviewer lacks model.json detail.",
                "See ghost.json.",
                "See Widget.tsx and editor.cljs.",
                "Calling square.shift([1, 0]) mutates the vertices.",
            ],
            files=["a/derived/model.json", "b/derived/model.json", "ui/Widget.tsx", "ui/editor.cljs"],
        )
        self.assertEqual(rows[1][0], "INCONCLUSIVE")
        self.assertIn("model.json matched multiple files", rows[1][1])
        self.assertEqual(rows[2], ("HALLUCINATED", "ghost.json not found"))
        self.assertIn("ui/Widget.tsx", rows[3][1])
        self.assertIn("ui/editor.cljs", rows[3][1])
        self.assertEqual(rows[4], ("INCONCLUSIVE", "no file references or structured file anchors"))


class FindingKeyDriftTest(unittest.TestCase):
    """Regression: CLI extraction cannot enforce FINDING_SCHEMA, and from 2026-07 the models
    wrote file_path/proposed_fix. Every findings.json reader used file/fix, so dispositions
    showed "File: N/A"/"Fix: N/A" and verify saw no structured anchors (54 of 57 rows "no
    file references" in a 2026-10-14 immigration-research review).
    """

    def test_aliases_map_onto_schema_keys(self) -> None:
        # shared.finding_keys holds the alias map; FINDING_SCHEMA holds the keys.
        from shared.finding_keys import FINDING_KEY_ALIASES

        self.assertLessEqual(set(FINDING_KEY_ALIASES.values()), set(model_review._FINDING_KEYS))
        self.assertFalse(set(FINDING_KEY_ALIASES) & set(model_review._FINDING_KEYS))

    def test_subscription_extraction_names_keys_and_maps_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            arch_output = review_dir / "arch-output.md"
            arch_output.write_text("arch output")
            captured: list[dict] = []
            finding = {
                "category": "bug",
                "severity": "high",
                "title": "Stale total",
                "description": "The total is stale.",
                "file_path": "lane/RESULT.md:12",
                "proposed_fix": "Recompute the total",
                "confidence": 0.9,
            }

            def mock_call_llmx(**kwargs):
                captured.append(kwargs)
                output_path = Path(kwargs["output_path"])
                output_path.write_text(json.dumps({"findings": [finding]}))
                return {"exit_code": 0, "size": output_path.stat().st_size, "latency": 0.1, "error": None}

            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["arch"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "arch": {
                    "model": "gemini-3.5-flash",
                    "exit_code": 0,
                    "size": arch_output.stat().st_size,
                    "output": str(arch_output),
                },
            }
            with patch.object(model_review, "_call_llmx", side_effect=mock_call_llmx):
                disposition = model_review.extract_claims(review_dir, dispatch_result)

            self.assertIn("file, line, fix", captured[0]["prompt"])
            saved = json.loads((review_dir / "findings.json").read_text())["findings"][0]
            self.assertEqual(saved["file"], "lane/RESULT.md:12")
            self.assertEqual(saved["fix"], "Recompute the total")
            self.assertNotIn("file_path", saved)
            text = Path(disposition).read_text()
            self.assertIn("File: lane/RESULT.md:12", text)
            self.assertIn("Fix: Recompute the total", text)

    def test_verify_reads_file_path_findings(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        project = Path(td.name) / "project"
        for rel, text in {
            "lane/RESULT.md": "# Lane\nThe total uses stale_rate.\n",
            "other/RESULT.md": "# Other\n",
            "decisions/2026-09-27-capital-return.md": "# Capital\n",
        }.items():
            (project / rel).parent.mkdir(parents=True, exist_ok=True)
            (project / rel).write_text(text)
        review_dir = project / ".model-review" / "2026-10-14-run"
        review_dir.mkdir(parents=True)
        cited = [
            ("lane/RESULT.md:2", "The total uses stale_rate."),
            ("FAQ 2", "FAQ 2 contradicts itself."),
            (str(project / "lane" / "RESULT.md"), "The lane total is stale."),
            ("2026-09-27-capital-return.md", "The capital record is stale."),
            ("lane/GHOST.md", "The ghost file is wrong."),
        ]
        findings = [
            {"id": i, "title": f"finding {i}", "description": d, "file_path": f, "proposed_fix": "x"}
            for i, (f, d) in enumerate(cited, 1)
        ]
        (review_dir / "findings.json").write_text(json.dumps({"findings": findings}))
        disposition = review_dir / "disposition.md"
        disposition.write_text("# Review Findings\n\n1. placeholder\n")
        out = Path(model_review.verify_claims(review_dir, str(disposition), project))
        rows = {}
        for line in out.read_text().splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) == 6 and cells[1].isdigit():
                rows[int(cells[1])] = (cells[2], cells[4])
        self.assertEqual(rows[1], ("CONFIRMED", "lane/RESULT.md:2 anchors stale_rate"))
        self.assertEqual(rows[2], ("INCONCLUSIVE", "no file references or structured file anchors"))
        self.assertEqual(rows[3][0], "INCONCLUSIVE")
        self.assertIn("lane/RESULT.md exists", rows[3][1])
        self.assertIn("decisions/2026-09-27-capital-return.md", rows[4][1])
        self.assertEqual(rows[5], ("HALLUCINATED", "lane/GHOST.md not found"))

    def test_unknown_finding_keys_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review_dir = Path(td)
            arch_output = review_dir / "arch-output.md"
            arch_output.write_text("arch output")
            finding = {
                "category": "bug",
                "severity": "high",
                "title": "Stale total",
                "description": "The total is stale.",
                "path": "lane/RESULT.md",
                "proposed_fix": "Recompute the total",
                "confidence": 0.9,
            }

            def mock_call_llmx(**kwargs):
                output_path = Path(kwargs["output_path"])
                output_path.write_text(json.dumps({"findings": [finding]}))
                return {"exit_code": 0, "size": output_path.stat().st_size, "latency": 0.1, "error": None}

            dispatch_result = {
                "review_dir": str(review_dir),
                "axes": ["arch"],
                "queries": 1,
                "elapsed_seconds": 1.0,
                "arch": {
                    "model": "gemini-3.5-flash",
                    "exit_code": 0,
                    "size": arch_output.stat().st_size,
                    "output": str(arch_output),
                },
            }
            with patch.object(model_review, "_call_llmx", side_effect=mock_call_llmx):
                disposition = model_review.extract_claims(review_dir, dispatch_result)

            coverage = json.loads((review_dir / "coverage.json").read_text())
            self.assertEqual(
                coverage["extraction"]["key_drift"],
                {"arch": {"unknown": ["path"], "missing": ["file", "line"]}},
            )
            self.assertIn("Extraction off the finding schema", Path(disposition).read_text())


class VerifyStructuredAnchorTest(unittest.TestCase):
    """Regression: with the structured file field read again (2026-10-14), a probe over 161
    saved reviews marked 92 rows HALLUCINATED and confirmed 100 on the cited path's own name.
    Module names, URLs, placeholders, files the reviewed plan proposes and dot-led paths
    are not invented files, and an anchor taken from the cited path proves nothing.
    """

    def _verify(
        self,
        findings: list[dict],
        files: dict[str, str],
        context: str = "",
        siblings: dict[str, str] | None = None,
        project_path: str = "project",
    ) -> dict[int, tuple[str, str]]:
        """files sit in the project, siblings next to it; "@PROJECT@" in a finding is its path."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name).resolve()
        project = root / project_path
        project.mkdir(parents=True)
        for base, tree in ((project, files), (root, siblings or {})):
            for rel, text in tree.items():
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_text(text)
        review_dir = project / ".model-review" / "2026-10-14-run"
        review_dir.mkdir(parents=True)
        if context:
            (review_dir / "shared-context.md").write_text(context)
        numbered = [
            {"id": i, "title": f"finding {i}", "line": 0, "fix": "", **finding}
            for i, finding in enumerate(findings, 1)
        ]
        payload = json.dumps({"findings": numbered}).replace("@PROJECT@", str(project))
        (review_dir / "findings.json").write_text(payload)
        disposition = review_dir / "disposition.md"
        disposition.write_text("# Review Findings\n\n1. placeholder\n")
        out = Path(model_review.verify_claims(review_dir, str(disposition), project))
        rows = {}
        for line in out.read_text().splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) == 6 and cells[1].isdigit():
                rows[int(cells[1])] = (cells[2], cells[4])
        return rows

    def test_module_names_resolve_to_py_files(self) -> None:
        rows = self._verify(
            [
                {"file": "modal_bam_cache", "description": "The cache never expires."},
                {"file": "infra_usage_check._count_x()", "description": "Callers are undercounted."},
                {"file": "no_such_module", "description": "The module is wrong."},
            ],
            files={"scripts/modal_bam_cache.py": "x = 1\n", "scripts/infra_usage_check.py": "y = 2\n"},
        )
        self.assertIn("scripts/modal_bam_cache.py", rows[1][1])
        self.assertIn("scripts/infra_usage_check.py", rows[2][1])
        self.assertEqual(rows[3], ("HALLUCINATED", "no_such_module not found"))

    def test_urls_and_placeholders_are_skipped(self) -> None:
        none = ("INCONCLUSIVE", "no file references or structured file anchors")
        rows = self._verify(
            [
                {"file": "https://github.com/latchbio/variantbench", "description": "Pin the tag."},
                {"file": "kernel/v1/paths/<hash>.json", "description": "One file per hash."},
                {"file": "", "description": "Moving $PIN/raw/gallery-dl-archive.sql orphans it."},
                {"file": "", "description": "run_fail_...json and https://x.io/a/b.py differ."},
            ],
            files={},
        )
        self.assertEqual([rows[i] for i in (1, 2, 3, 4)], [none] * 4)

    def test_ref_named_in_reviewed_context_is_unverifiable(self) -> None:
        context = (
            "# Model Review Context Packet\n\n## Preamble\n\nSee scripts/preamble_only.py.\n\n"
            "## Premise Scout (repo-grounded)\n\nscripts/scout_only.py is missing.\n\n"
            "## Provided Context\n\n### plan.md\n\nCreate `scripts/x_dosage_contract.py` next.\n"
        )
        rows = self._verify(
            [
                {"file": "scripts/x_dosage_contract.py", "description": "The contract is unspecified."},
                {"file": "x_dosage_contract.py", "description": "The contract is unspecified."},
                {"file": "scripts/never_named.py", "description": "It is wrong."},
                {"file": "scripts/preamble_only.py", "description": "It is wrong."},
                {"file": "scripts/scout_only.py", "description": "It is wrong."},
            ],
            files={},
            context=context,
        )
        named = ("INCONCLUSIVE", "named in the reviewed context, not on disk")
        self.assertEqual(rows[1], ("INCONCLUSIVE", f"scripts/x_dosage_contract.py {named[1]}"))
        self.assertEqual(rows[2], ("INCONCLUSIVE", f"x_dosage_contract.py {named[1]}"))
        self.assertEqual(rows[3], ("HALLUCINATED", "scripts/never_named.py not found"))
        self.assertEqual(rows[4][0], "HALLUCINATED")
        self.assertEqual(rows[5][0], "HALLUCINATED")

    def test_anchor_from_the_cited_path_does_not_confirm(self) -> None:
        rows = self._verify(
            [
                {"file": "lane/added_age_mix_2026_10_07/RESULT.md", "description": "The lane drops cohorts."},
                {"file": "lane/added_age_mix_2026_10_07/RESULT.md", "description": "It ignores stale_rate."},
            ],
            files={"lane/added_age_mix_2026_10_07/RESULT.md": "# RESULT\nadded_age_mix_2026_10_07 uses stale_rate\n"},
        )
        self.assertEqual(rows[1], ("INCONCLUSIVE", "lane/added_age_mix_2026_10_07/RESULT.md exists"))
        self.assertEqual(rows[2][0], "CONFIRMED")
        self.assertIn("anchors stale_rate", rows[2][1])

    def test_dot_led_paths_stay_whole(self) -> None:
        rows = self._verify(
            [
                {"file": ".claude/plans/p.md", "description": "The plan skips a phase."},
                {"file": "", "description": "Edit ./scripts/a.py and .github/ci.yml."},
            ],
            files={
                ".claude/plans/p.md": "# Plan\n",
                "scripts/a.py": "a = 1\n",
                ".github/ci.yml": "on: push\n",
                "docs/p.md": "# Decoy: a second p.md, so the basename fallback cannot rescue\n",
                "docs/ci.yml": "on: pull_request\n",
            },
        )
        self.assertNotEqual(rows[1][0], "HALLUCINATED")
        self.assertIn(".claude/plans/p.md", rows[1][1])
        self.assertNotEqual(rows[2][0], "HALLUCINATED")
        self.assertIn(".github/ci.yml", rows[2][1])

    def test_paths_named_only_in_the_fix_are_not_invented(self) -> None:
        # Second probe: 13 of 29 new HALLUCINATED rows named a file the fix proposes to create.
        rows = self._verify(
            [
                {"file": "", "description": "Readers lack restore.", "fix": "Add tests/test_reader_cov.py."},
                {"file": "", "description": "scripts/gone.py lacks restore.", "fix": "Add tests/test_reader_cov.py."},
                {"file": "", "description": "Readers lack restore.", "fix": "Change scripts/reader.py first."},
            ],
            files={"scripts/reader.py": "def read_file():\n    pass\n"},
        )
        self.assertEqual(rows[1], ("INCONCLUSIVE", "tests/test_reader_cov.py named only in the fix, not on disk"))
        self.assertEqual(rows[2][0], "HALLUCINATED")
        self.assertIn("scripts/gone.py not found", rows[2][1])
        self.assertEqual(rows[3], ("INCONCLUSIVE", "scripts/reader.py exists"))

    def test_repo_prefixed_paths_resolve_next_to_the_project(self) -> None:
        rows = self._verify(
            [
                {"file": "project/src/agent/service.ts:146–151", "description": "validate() reads the stored card."},
                {"file": "anki/scripts/run_astra.py:54", "description": "done() trusts parsed cards."},
                {"file": "anki/scripts/missing.py", "description": "It is wrong."},
            ],
            files={"src/agent/service.ts": "export function validate() {}\n", "src/gen/service.ts": "x\n"},
            siblings={"anki/scripts/run_astra.py": "def done():\n    return True\n"},
        )
        # The cited lines lie past these short files' ends: CORRECTED, with the right file.
        self.assertEqual(rows[1], ("CORRECTED", "src/agent/service.ts:146 beyond EOF (1 lines)"))
        self.assertEqual(rows[2][0], "CORRECTED")
        self.assertIn("anki/scripts/run_astra.py:54 beyond EOF", rows[2][1])
        self.assertEqual(rows[3], ("HALLUCINATED", "anki/scripts/missing.py not found"))

    def test_absolute_project_path_is_searched_as_a_project_path(self) -> None:
        context = "## Provided Context\n\n[SOURCE: scripts/retired_stage.py:24-26]\n"
        rows = self._verify(
            [
                {"file": "@PROJECT@/scripts/retired_stage.py:1", "description": "It cannot answer."},
                {"file": "@PROJECT@/scripts/never_was.py", "description": "It is wrong."},
            ],
            files={},
            context=context,
        )
        self.assertEqual(rows[1][0], "INCONCLUSIVE")
        self.assertIn("named in the reviewed context", rows[1][1])
        self.assertEqual(rows[2][0], "HALLUCINATED")

    def test_file_only_in_a_cache_copy_exists(self) -> None:
        rows = self._verify(
            [
                {"file": "remediation-markus.txt", "description": "Line 24 records a sealed SUCCESS."},
                {"file": "never-written.txt", "description": "It is wrong."},
            ],
            files={".claude/cache/postship/probes/remediation-markus.txt": "SUCCESS\n"},
        )
        self.assertEqual(rows[1][0], "INCONCLUSIVE")
        self.assertIn("remediation-markus.txt exists only under .claude/cache (not the live tree)", rows[1][1])
        self.assertEqual(rows[2], ("HALLUCINATED", "never-written.txt not found"))

    def test_review_run_inside_a_worktree_searches_it_as_live(self) -> None:
        rows = self._verify(
            [{"file": "tool.py", "description": "run_tool() drops errors."}],
            files={"scripts/deep/tool.py": "def run_tool():\n    pass\n"},
            project_path="repo/.claude/worktrees/wt",
        )
        self.assertEqual(rows[1][0], "CONFIRMED")
        self.assertIn("scripts/deep/tool.py anchors", rows[1][1])

    def test_globs_are_skipped_but_bold_paths_are_kept(self) -> None:
        rows = self._verify(
            [
                {"file": "", "description": "It walks /data/samples/*/results/*/*/receipt.json."},
                {"file": "", "description": "Access to pharmcat_core_outside/*.report.json stays open."},
                {"file": "src/*.py", "description": "Every module drifts."},
                {"file": "", "description": "**scripts/a.py** keeps the lock."},
            ],
            files={"scripts/a.py": "a = 1\n"},
        )
        none = ("INCONCLUSIVE", "no file references or structured file anchors")
        self.assertEqual([rows[i] for i in (1, 2, 3)], [none] * 3)
        self.assertEqual(rows[4], ("INCONCLUSIVE", "scripts/a.py exists"))

    def test_lowercase_dollar_alias_is_a_path(self) -> None:
        # SvelteKit's $lib alias: the probe lost a confirmed src/lib/images/index.ts ref.
        rows = self._verify(
            [
                {"file": "", "description": "`$lib/images/index.ts` globs only `import.meta.glob` jpg."},
                {"file": "$lib/images/index.ts", "description": "It globs only `import.meta.glob` jpg."},
                {"file": "$ROOT/images/index.ts", "description": "It is wrong."},
            ],
            files={"src/lib/images/index.ts": "const m = import.meta.glob('*.jpg')\n"},
        )
        self.assertEqual(rows[1][0], "CONFIRMED")
        self.assertIn("src/lib/images/index.ts anchors import.meta.glob", rows[1][1])
        self.assertEqual(rows[2][0], "CONFIRMED")
        self.assertEqual(rows[3], ("INCONCLUSIVE", "no file references or structured file anchors"))


class TreeIndexParityTest(unittest.TestCase):
    """The one-walk index must answer exactly as Path.rglob for every pattern verify sends:
    case-folded literal names on APFS, symlinked directories entered only by a literal
    segment, cruft dirs walked (the caller splits them), wildcard and dot patterns."""

    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name).resolve()
        self.root = base / "proj"
        for rel in (
            "scripts/a.py",
            "scripts/sub/a.py",
            "scripts/Mixed_Case.py",
            "docs/notes/a.md",
            "X.PY",
            "pkg/mod/__init__.py",
            "pkg/mod/core.ts",
            ".claude/cache/run/a.py",
            ".claude/worktrees/wt/scripts/a.py",
            "node_modules/dep/index.js",
            "dir.py/inner.txt",
            "proj/nested.py",
        ):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("x\\n")
        (base / "outside/lib").mkdir(parents=True)
        (base / "outside/lib/b.py").write_text("y\\n")
        os.symlink(base / "outside", self.root / "link")
        os.symlink(base / "outside/lib", self.root / "scripts/linked_lib")
        os.symlink(base / "missing-target", self.root / "scripts/broken.py")

    def test_rglob_matches_pathlib(self) -> None:
        index = model_review._TreeIndex(self.root)
        patterns = [
            "a.py", "scripts/a.py", "sub/a.py", "Scripts/A.py", "mixed_case.py", "a.md",
            "notes/a.md", "x.py", "X.PY", "core.ts", "mod/core.ts", "pkg/mod/__init__.py",
            "run/a.py", "wt/scripts/a.py", "index.js", "dir.py", "inner.txt",
            "proj/nested.py", "nested.py", "proj/scripts/a.py", "link/lib/b.py", "lib/b.py",
            "b.py", "linked_lib/b.py", "scripts/linked_lib/b.py", "broken.py", "nope.py",
            "*.py", "scripts/*.py", "./scripts/a.py", "scripts/", "sub/../a.py",
        ]
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                self.assertEqual(
                    sorted(map(str, index.rglob(pattern))), sorted(map(str, self.root.rglob(pattern)))
                )
        for suffix in ("*.py", "*.ts", "*.tsx", "*.js"):
            with self.subTest(suffix=suffix):
                self.assertEqual(
                    sorted(map(str, index.suffixed(suffix))), sorted(map(str, self.root.rglob(suffix)))
                )

    def test_verify_walks_each_tree_once(self) -> None:
        # 8c012a0 ran one rglob walk per reference and per code symbol: 529 s on one review.
        project = self.root
        review_dir = project / ".model-review" / "2026-10-14-run"
        review_dir.mkdir(parents=True)
        findings = [
            {"id": i, "title": f"finding {i}", "description": "It drifts.", "line": 0, "fix": "",
             "file": name}
            for i, name in enumerate(
                ["a.py", "Mixed_Case.py", "core.ts", "missing_one.py", "nope/missing_two.py",
                 "SomeClass.method()", "other_symbol", "mod.core", "b.py", "index.js"], 1
            )
        ]
        (review_dir / "findings.json").write_text(json.dumps({"findings": findings}))
        disposition = review_dir / "disposition.md"
        disposition.write_text("# Review Findings\n\n1. placeholder\n")
        builds: list[Path] = []
        real_init = model_review._TreeIndex.__init__

        def counting_init(index, root, *args, **kwargs):
            builds.append(root)
            real_init(index, root, *args, **kwargs)

        with (
            patch.object(model_review._TreeIndex, "__init__", counting_init),
            patch.object(Path, "rglob", side_effect=AssertionError("per-reference walk")),
        ):
            model_review.verify_claims(review_dir, str(disposition), project)
        self.assertLessEqual(len(builds), 2)  # the live tree, then its cruft dirs once


if __name__ == "__main__":
    unittest.main()


class ExtractionFailureFailLoudTest(unittest.TestCase):
    """2026-10-30: a quota-failed extraction printed "Findings: 0" and exited 0."""

    QUOTA: ClassVar[dict] = {
        "exit_code": 1,
        "size": 0,
        "latency": 0,
        "error": "You've hit your usage limit. Try again at Nov 5th",
        "error_type": "quota",
    }

    def _run_main(self, project_dir: Path, mock_call_llmx) -> tuple[int, str, Path]:
        context_path = project_dir / "context.md"
        context_path.write_text("context")
        review_dir = project_dir / ".model-review" / "auto"
        review_dir.mkdir(parents=True)
        output = review_dir / "claude-output.md"
        output.write_text("review prose with a real bug")
        dispatch_result = {
            "review_dir": str(review_dir),
            "axes": ["claude"],
            "queries": 1,
            "elapsed_seconds": 1.0,
            "claude": {
                "label": "Claude",
                "model": "claude-opus-5-5",
                "requested_model": "claude-opus-5-5",
                "exit_code": 0,
                "size": output.stat().st_size,
                "output": str(output),
            },
        }
        stdout = io.StringIO()
        old_cwd = Path.cwd()
        os.chdir(project_dir)
        try:
            with (
                patch.object(
                    model_review, "build_context", return_value={"claude": project_dir / "ctx.md"}
                ),
                patch.object(model_review, "dispatch", return_value=dispatch_result),
                patch.object(model_review, "find_governance", return_value=None),
                patch.object(model_review, "_call_llmx", side_effect=mock_call_llmx),
                patch.object(model_review.os, "urandom", return_value=b"\xab\xcd\x12"),
                patch.object(
                    model_review.sys,
                    "argv",
                    [
                        "model-review.py", "--context", str(context_path), "--topic", "x",
                        "--project", str(project_dir), "--axes", "claude", "--no-scout",
                        "--allow-non-gpt",
                    ],
                ),
                contextlib.redirect_stdout(stdout),
            ):
                rc = model_review.main()
        finally:
            os.chdir(old_cwd)
        coverage = next(project_dir.rglob("coverage.json"))
        return rc, stdout.getvalue(), coverage.parent

    def test_quota_extraction_and_failed_claude_retry_is_degraded(self) -> None:
        calls: list[str] = []

        def mock_call_llmx(**kwargs):
            calls.append(kwargs["profile"].name)
            return dict(self.QUOTA)

        with tempfile.TemporaryDirectory() as td:
            rc, out, review_dir = self._run_main(Path(td), mock_call_llmx)
            ext = json.loads((review_dir / "coverage.json").read_text())["extraction"]
        self.assertEqual(calls, ["fast_extract", "claude_review"])
        self.assertEqual(ext["status"], "degraded")
        self.assertEqual(ext["failed_axes"]["claude"]["error_type"], "quota")
        self.assertIn("[DEGRADED] extraction failed for claude (quota)", out)
        self.assertEqual(rc, 4)

    def test_codex_quota_falls_back_to_claude_subscription(self) -> None:
        def mock_call_llmx(**kwargs):
            if kwargs["profile"].name == "fast_extract":
                return dict(self.QUOTA)
            self.assertEqual(kwargs["profile"].auth, "subscription")
            output_path = Path(kwargs["output_path"])
            output_path.write_text(json.dumps({"findings": [{
                "category": "bug", "severity": "high", "title": "Real bug",
                "description": "d", "file": "a.py", "line": 1, "fix": "f", "confidence": 0.9,
            }]}))
            return {"exit_code": 0, "size": output_path.stat().st_size, "latency": 0, "error": None}

        with tempfile.TemporaryDirectory() as td:
            rc, out, review_dir = self._run_main(Path(td), mock_call_llmx)
            ext = json.loads((review_dir / "coverage.json").read_text())["extraction"]
            meta = json.loads((review_dir / "claude-extraction.meta.json").read_text())
        self.assertEqual(rc, 0)
        self.assertEqual(ext["findings_after_dedup"], 1)
        self.assertEqual(ext["status"], "ok")
        self.assertEqual(ext["fallbacks"]["claude"]["fallback_reason"], "codex_plan_limit")
        self.assertEqual(meta["fallback_from"], "fast_extract")
        self.assertNotIn("[DEGRADED]", out)

    def test_genuine_zero_findings_exits_zero(self) -> None:
        def mock_call_llmx(**kwargs):
            output_path = Path(kwargs["output_path"])
            output_path.write_text('{"findings": []}')
            return {"exit_code": 0, "size": output_path.stat().st_size, "latency": 0, "error": None}

        with tempfile.TemporaryDirectory() as td:
            rc, out, review_dir = self._run_main(Path(td), mock_call_llmx)
            ext = json.loads((review_dir / "coverage.json").read_text())["extraction"]
        self.assertEqual(rc, 0)
        self.assertIn("Findings:    0", out)
        self.assertNotIn("[DEGRADED]", out)
        self.assertEqual(ext["status"], "ok")
