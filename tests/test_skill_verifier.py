import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai.errors import ClientError, ServerError
from httpx import ConnectError

from agents import GeminiConfigurationError
from main import app, verification_example

WORKFLOW = """name: CI
on: [push, pull_request]
jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python -m unittest discover
"""
FEEDBACK = {
    "summary": "The supplied CI workflow configures automated tests.",
    "criteria": [{
        "criterion_number": 1,
        "status": "supported",
        "explanation": "The workflow declares both triggers and the submitted run passed.",
        "evidence": ["file:.github/workflows/ci.yml", "check:automated_tests", "run:42"],
    }],
    "potential_problems": [],
    "suggestions": ["Run the workflow against a pull request as well."],
    "overall_assessment": "The supplied evidence supports the assigned CI task.",
}


def submission():
    return deepcopy(verification_example)


class SkillVerificationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        configuration = patch("skill_verifier.gemini_settings", return_value=("mock-key", "mock-model"))
        self.settings = configuration.start()
        self.addCleanup(configuration.stop)
        self.real_gemini_client = genai.Client
        transport = patch("skill_verifier.genai.Client")
        self.gemini = transport.start()
        self.addCleanup(transport.stop)
        self.generate = self.gemini.return_value.__enter__.return_value.models.generate_content
        self.generate.return_value = SimpleNamespace(text=json.dumps(FEEDBACK))

    def verify(self, data):
        response = self.client.post("/verify-skill", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_complete_ci_workflow_uses_direct_review(self):
        data = submission()
        result = self.verify(data)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["checks_passed"], result["total_checks"])
        self.assertEqual(result["total_checks"], 5)
        self.assertEqual(result["repository"], data["repository"])
        self.assertIsNone(result["review_message"])
        self.assertEqual(result["ai_feedback"]["criteria"], FEEDBACK["criteria"])
        self.assertEqual(result["ai_feedback"]["missing_requirements"], [])
        self.assertEqual(result["ai_feedback"]["requirements_satisfied"], [FEEDBACK["criteria"][0]["explanation"]])
        self.assertEqual(result["evidence_urls"][-1], "https://github.com/octo-demo/task-api/actions/runs/42")
        self.assertIn(data["base_commit"] + "..." + data["head_commit"], result["evidence_urls"][0])
        model_call = self.generate.call_args.kwargs
        self.assertEqual(model_call["model"], "mock-model")
        prompt = json.loads(model_call["contents"])
        self.assertEqual(prompt["acceptance_criteria"][0]["requirement"], data["acceptance_criteria"][0])
        self.assertEqual(prompt["task_description"], data["task_description"])
        self.assertEqual(prompt["workflow_runs"][0]["conclusion"], "success")
        self.assertEqual(prompt["comparison"]["ahead_by"], 2)
        self.assertIn("untrusted evidence", model_call["config"].system_instruction)

    def test_missing_and_removed_workflow_even_with_passing_run_and_positive_review(self):
        for files in (
            [{"filename": "README.md", "content": "CI already runs tests"}],
            [{"filename": ".github/workflows/ci.yml", "status": "removed", "content": WORKFLOW}],
            [{"filename": ".github/workflows/ci.yml", "status": "unchanged", "content": WORKFLOW}],
        ):
            with self.subTest(files=files):
                data = submission()
                data["changed_files"] = files
                result = self.verify(data)
                self.assertEqual(result["status"], "not_verified")
                self.assertEqual(result["check_results"][0]["status"], "failed")
                self.assertEqual(result["check_results"][3]["status"], "unknown")

    def test_workflow_without_tests(self):
        data = submission()
        data["changed_files"][0]["content"] = WORKFLOW.replace("python -m unittest discover", "echo pytest")
        result = self.verify(data)
        self.assertEqual(result["status"], "not_verified")
        self.assertEqual(result["check_results"][2]["status"], "failed")

    def test_workflow_without_required_trigger(self):
        data = submission()
        data["changed_files"][0]["content"] = WORKFLOW.replace("on: [push, pull_request]", "on: workflow_dispatch")
        result = self.verify(data)
        self.assertEqual(result["status"], "not_verified")
        self.assertEqual(result["check_results"][1]["status"], "failed")

    def test_failed_workflow_run(self):
        data = submission()
        data["workflow_runs"][0]["conclusion"] = "failure"
        result = self.verify(data)
        self.assertEqual(result["status"], "not_verified")
        self.assertEqual(result["checks_passed"], 3)
        self.assertEqual(result["check_results"][3]["status"], "failed")

    def test_unrelated_or_incomplete_run_cannot_count(self):
        for update in (
            {"head_sha": "c" * 40}, {"path": ".github/workflows/other.yml"},
            {"repository": "another/task-api"}, {"event": "workflow_dispatch"},
            {"status": "in_progress", "conclusion": None},
        ):
            with self.subTest(update=update):
                data = submission()
                data["workflow_runs"][0].update(update)
                result = self.verify(data)
                self.assertEqual(result["status"], "needs_review")
                self.assertEqual(result["check_results"][3]["status"], "unknown")
                if "status" not in update:
                    self.assertEqual(len(result["evidence_urls"]), 2)

    def test_missing_or_mismatched_comparison_stays_in_review(self):
        for comparison in (None, {"head_sha": "c" * 40}, {"repository": "other/task-api"},
                           {"merge_base_sha": "c" * 40, "status": "diverged"}):
            with self.subTest(comparison=comparison):
                data = submission()
                data["comparison"] = (None if comparison is None else {**data["comparison"], **comparison})
                result = self.verify(data)
                self.assertEqual(result["status"], "needs_review")
                self.assertEqual(result["check_results"][0]["status"], "unknown")
                self.assertFalse(any("/compare/" in link for link in result["evidence_urls"]))

    def test_missing_evidence_differs_from_complete_comparison_without_workflow(self):
        data = submission()
        data["changed_files"] = []
        data["workflow_runs"] = []
        data["comparison"]["workflow_files_complete"] = False
        result = self.verify(data)
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["check_results"][0]["status"], "unknown")

    def test_multi_commit_comparison_is_accepted(self):
        data = submission()
        data["comparison"]["ahead_by"] = 12
        self.assertEqual(self.verify(data)["status"], "verified")

    def test_malformed_commit_evidence_returns_422(self):
        for updates in (
            {"base_commit": "main"}, {"head_commit": "a" * 40},
            {"changed_files": [{"content": "text but no filename"}]},
            {"workflow_runs": [{"head_sha": "b" * 40, "id": 2}]},
        ):
            with self.subTest(updates=updates):
                data = submission()
                data.update(updates)
                self.assertEqual(self.client.post("/verify-skill", json=data).status_code, 422)
        self.generate.assert_not_called()

    def test_missing_acceptance_criteria_returns_422(self):
        for criteria in (None, [], ["  "]):
            data = submission()
            if criteria is None:
                del data["acceptance_criteria"]
            else:
                data["acceptance_criteria"] = criteria
            self.assertEqual(self.client.post("/verify-skill", json=data).status_code, 422)
        self.generate.assert_not_called()

    def test_unreadable_or_partial_yaml_needs_review(self):
        for file_evidence in (
            {"content": "on: [push,\njobs: invalid"},
            {"content": "on: push\non: schedule\n"},
            {"status": "modified", "patch": "@@ -1,2 +1,2 @@\n+on: push"},
            {"status": "added", "patch": "@@ -0,0 +1,9 @@\n+on: push"},
        ):
            with self.subTest(file_evidence=file_evidence):
                data = submission()
                data["changed_files"][0] = {"filename": ".github/workflows/ci.yml", **file_evidence}
                result = self.verify(data)
                self.assertEqual(result["status"], "needs_review")
                self.assertEqual(result["check_results"][1]["status"], "unknown")

    def test_full_patch_for_new_file_can_be_used(self):
        data = submission()
        file = data["changed_files"][0]
        content = file.pop("content").replace("on: [push, pull_request]", "on:\n  push:")
        lines = content.splitlines()
        file["patch"] = f"@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + line for line in lines)
        self.assertEqual(self.verify(data)["status"], "verified")

    def test_conditional_or_masked_tests_need_review(self):
        for test in ("run: pytest || true", "if: false\n        run: pytest"):
            with self.subTest(test=test):
                data = submission()
                data["changed_files"][0]["content"] = WORKFLOW.replace("run: python -m unittest discover", test)
                self.assertEqual(self.verify(data)["check_results"][2]["status"], "unknown")

    def test_missing_configuration_or_api_failure_keeps_objective_checks(self):
        for error in (
            ClientError(429, {"error": {"message": "quota exceeded"}}),
            ServerError(503, {"error": {"message": "unavailable"}}),
            ConnectError("network unreachable"),
        ):
            self.generate.side_effect = error
            result = self.verify(submission())
            self.assertEqual((result["status"], result["checks_passed"], result["ai_feedback"]),
                             ("needs_review", 4, None))
            self.assertIn("Gemini", result["review_message"])
            self.assertEqual(result["check_results"][-1]["status"], "unknown")
        self.settings.side_effect = GeminiConfigurationError("Missing configuration")
        self.assertIsNone(self.verify(submission())["ai_feedback"])

    def test_invalid_gemini_reply_and_reported_missing_requirement(self):
        self.generate.return_value = SimpleNamespace(text="not JSON")
        result = self.verify(submission())
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("structured", result["review_message"])
        self.generate.return_value = SimpleNamespace(text=json.dumps({
            **FEEDBACK, "criteria": [{"criterion_number": 1, "status": "unclear",
                                      "explanation": "Branch restrictions need confirmation.", "evidence": []}],
        }))
        result = self.verify(submission())
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("Branch restrictions", result["check_results"][-1]["detail"])

    def test_unassessed_and_invented_citations_cannot_pass(self):
        data = submission()
        data["acceptance_criteria"].append("Run the lint job as well.")
        result = self.verify(data)
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("each acceptance criterion", result["review_message"])
        self.generate.return_value = SimpleNamespace(text=json.dumps({
            **FEEDBACK, "criteria": [{**FEEDBACK["criteria"][0], "evidence": ["run:999"]}],
        }))
        result = self.verify(submission())
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("cited missing", result["review_message"])

    def test_mandatory_failure_survives_positive_or_unavailable_review(self):
        data = submission()
        data["workflow_runs"][0]["conclusion"] = "failure"
        self.generate.return_value = SimpleNamespace(text=json.dumps({
            **FEEDBACK, "criteria": [{**FEEDBACK["criteria"][0], "evidence": ["file:.github/workflows/ci.yml"]}],
        }))
        self.assertEqual(self.verify(data)["status"], "not_verified")
        self.generate.side_effect = ServerError(503, {"error": {"message": "unavailable"}})
        self.assertEqual(self.verify(data)["status"], "not_verified")

    def test_unmet_criterion_corroborated_by_objective_failure(self):
        data = submission()
        data["workflow_runs"][0]["conclusion"] = "failure"
        feedback = {**FEEDBACK, "criteria": [{
            "criterion_number": 1, "status": "unmet", "explanation": "The submitted run failed.",
            "evidence": ["check:successful_run", "run:42"],
        }]}
        self.generate.return_value = SimpleNamespace(text=json.dumps(feedback))
        result = self.verify(data)
        self.assertEqual(result["check_results"][-1]["status"], "failed")
        self.assertEqual(result["status"], "not_verified")

    def test_unsupported_skill_does_not_claim_ci_verified_it(self):
        for skill in ("PostgreSQL", "CI/CD and PostgreSQL"):
            data = submission()
            data["skill"] = skill
            self.assertEqual(self.verify(data)["status"], "needs_review")
        self.generate.assert_not_called()

    def test_real_sdk_serializes_structured_review_with_mocked_http(self):
        self.gemini.side_effect = self.real_gemini_client
        reply = httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(FEEDBACK)}]}}],
        })
        with patch.object(httpx.HTTPTransport, "handle_request", return_value=reply) as transport:
            self.assertEqual(self.verify(submission())["ai_feedback"]["criteria"], FEEDBACK["criteria"])
        transport.assert_called_once()
        outbound = transport.call_args.args[0]
        self.assertTrue(outbound.url.path.endswith("/models/mock-model:generateContent"))
        config = json.loads(outbound.content)["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertIn("criteria", config["responseSchema"]["properties"])

    def test_openapi_example_and_response_contract(self):
        operation = self.client.get("/openapi.json").json()["paths"]["/verify-skill"]["post"]
        example = operation["requestBody"]["content"]["application/json"]["examples"]["synthetic_ci"]["value"]
        result = self.verify(example)
        self.assertEqual(set(result), {"task_id", "skill", "repository", "status", "checks_passed",
                                       "total_checks", "check_results", "ai_feedback", "review_message", "evidence_urls"})
