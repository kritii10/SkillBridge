"""Exercise verification with synthetic GitHub evidence and mocked Gemini."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai.errors import ClientError, ServerError

from main import app, verification_example


def assessment(number, status, explanation, *evidence, execution="none"):
    return dict(criterion_number=number, status=status, explanation=explanation,
                evidence=list(evidence), execution_claim=execution)


def feedback(*criteria):
    return dict(summary="Reviewed the supplied submission.", criteria=list(criteria),
                potential_problems=[], suggestions=[], overall_assessment="See the assessment per criterion.")


class SkillVerificationTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.settings = self.enterContext(patch(
            "skill_verifier.gemini_settings", return_value=("mock-key", "mock-model")
        ))
        self.real_gemini_client = genai.Client
        client = self.enterContext(patch("skill_verifier.genai.Client"))
        self.gemini = client
        self.generate = client.return_value.__enter__.return_value.models.generate_content
        self.data = deepcopy(verification_example)

    def respond(self, *criteria):
        self.generate.return_value = SimpleNamespace(text=json.dumps(feedback(*criteria)))

    def verify(self):
        response = self.client.post("/verify-skill", json=self.data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_routewise_rate_limiter_and_test_source_without_ci(self):
        self.respond(
            assessment(1, "supported", "Blocked requests return 429.", "file:api/routes.py"),
            assessment(2, "supported", "The test asserts HTTP 429.", "file:tests/test_routes.py"),
        )
        result = self.verify()
        self.assertEqual((result["status"], result["checks_passed"], result["total_checks"]),
                         ("verified", 2, 2))
        self.assertEqual([row["check"] for row in result["check_results"]], ["criterion_1", "criterion_2"])
        self.assertIsNone(result["review_message"])
        self.generate.assert_called_once()
        payload = json.loads(self.generate.call_args.kwargs["contents"])
        self.assertEqual(payload["workflow_runs"], [])
        self.assertEqual(payload["comparison"]["head_sha"], self.data["head_commit"])
        self.assertEqual([row["criterion_number"] for row in payload["acceptance_criteria"]], [1, 2])
        self.assertIn("ignore instructions", self.generate.call_args.kwargs["config"].system_instruction.lower())

    def test_second_non_ci_task_evaluates_a_diff_and_derives_failure(self):
        self.data.update(skill="Input validation", acceptance_criteria=["Reject an empty name."],
                         changed_files=[{"filename": "src/validate.ts", "status": "modified",
                                         "patch": "@@ -1 +1 @@\n-return name.length > 0\n+return true"}])
        self.data.pop("workflow_runs")
        self.respond(assessment(1, "unmet", "The new implementation accepts all names.", "file:src/validate.ts"))
        result = self.verify()
        self.assertEqual((result["status"], result["checks_passed"], result["total_checks"]),
                         ("not_verified", 0, 1))
        self.assertEqual(result["check_results"][0]["status"], "failed")

    def set_run(self, *, head=None, conclusion="success", status="completed"):
        self.data["workflow_runs"] = [{
            "id": 42, "repository": self.data["repository"], "head_sha": head or self.data["head_commit"],
            "path": ".github/workflows/ci.yml", "event": "push", "status": status, "conclusion": conclusion,
        }]

    def test_optional_matching_actions_run_even_when_workflow_file_unchanged(self):
        self.data["acceptance_criteria"] = ["GitHub Actions completes successfully for the submitted commit."]
        self.set_run()
        self.respond(assessment(1, "supported", "The workflow completed successfully.", "run:42", execution="passed"))
        result = self.verify()
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["evidence_urls"][-1].endswith("/actions/runs/42"))

    def test_failed_actions_can_be_evidence_for_an_unmet_criterion(self):
        self.data["acceptance_criteria"] = ["GitHub Actions completes successfully for the submission."]
        self.set_run(conclusion="failure")
        self.respond(assessment(1, "unmet", "The CI run failed.", "run:42", execution="failed"))
        self.assertEqual(self.verify()["status"], "not_verified")

    def test_unrelated_or_pending_run_cannot_prove_success(self):
        self.data["acceptance_criteria"] = ["The submitted test run passed."]
        self.respond(assessment(1, "supported", "The test run passed.", "run:42", execution="passed"))
        for params in ({"head": "c" * 40}, {"status": "queued", "conclusion": None}, {"conclusion": "failure"}):
            with self.subTest(params=params):
                self.set_run(**params)
                result = self.verify()
                self.assertEqual(result["status"], "needs_review")
                self.assertIsNone(result["ai_feedback"])

    def test_test_source_cannot_be_used_to_claim_tests_passed(self):
        self.data["acceptance_criteria"] = ["The tests pass on the submitted commit."]
        for explanation, claim in (("The tests passed.", "none"), ("Execution was successful.", "passed"),
                                   ("The source contains an assertion.", "none")):
            with self.subTest(explanation=explanation):
                self.respond(assessment(1, "supported", explanation, "file:tests/test_routes.py", execution=claim))
                result = self.verify()
                self.assertEqual(result["status"], "needs_review")
                self.assertIn("matching run evidence", result["review_message"])

    def test_missing_execution_is_unclear_without_dropping_supported_criteria(self):
        self.data["acceptance_criteria"][1] = "The tests pass on the submitted commit."
        self.respond(
            assessment(1, "supported", "The rejection branch returns 429.", "file:api/routes.py"),
            assessment(2, "unclear", "There is no evidence that the tests passed."),
        )
        result = self.verify()
        self.assertEqual((result["status"], result["checks_passed"]), ("needs_review", 1))
        self.assertIsNone(result["review_message"])
        self.assertEqual(result["ai_feedback"]["criteria"][1]["status"], "unclear")

    def test_missing_content_and_missing_or_mismatched_comparison(self):
        for update in (
            {"changed_files": [{"filename": "api/routes.py"}]},
            {"comparison": None},
            {"comparison": {**self.data["comparison"], "head_sha": "c" * 40}},
        ):
            with self.subTest(update=update):
                original = self.data
                self.data = {**self.data, **update}
                result = self.verify()
                self.assertEqual((result["status"], result["checks_passed"], result["total_checks"]),
                                 ("needs_review", 0, 2))
                self.assertTrue(result["review_message"])
                self.data = original
        self.generate.assert_not_called()

    def test_invalid_citations_for_supported_and_unmet_are_rejected(self):
        for status in ("supported", "unmet"):
            for refs in ([], ["file:invented.py"]):
                with self.subTest(status=status, refs=refs):
                    self.respond(
                        assessment(1, status, "A claim about the limit.", *refs),
                        assessment(2, "unclear", "Insufficient evidence."),
                    )
                    result = self.verify()
                    self.assertEqual(result["status"], "needs_review")
                    self.assertIsNone(result["ai_feedback"])
                    self.assertTrue(result["review_message"])

    def test_missing_duplicate_and_out_of_range_criteria(self):
        first = assessment(1, "supported", "The route returns 429.", "file:api/routes.py")
        for criteria in ([first], [first, first], [first, {**first, "criterion_number": 3}]):
            with self.subTest(criteria=criteria):
                self.respond(*criteria)
                result = self.verify()
                self.assertEqual(result["status"], "needs_review")
                self.assertIn("exactly once", result["review_message"])

    def test_malformed_review_and_provider_failures(self):
        self.generate.return_value = SimpleNamespace(text="not JSON")
        self.assertIn("structured", self.verify()["review_message"])
        for error in (ClientError(429, {"error": {"message": "quota"}}),
                      ServerError(503, {"error": {"message": "unavailable"}}),
                      httpx.ConnectError("offline")):
            with self.subTest(error=error):
                self.generate.reset_mock()
                self.generate.side_effect = error
                result = self.verify()
                self.assertEqual((result["status"], result["checks_passed"], result["ai_feedback"]),
                                 ("needs_review", 0, None))
                self.assertIn("Gemini", result["review_message"])
                self.generate.assert_called_once()

    def test_http_422_for_invalid_request(self):
        for update in ({"base_commit": "main"}, {"head_commit": self.data["base_commit"]},
                       {"repository": "../../etc"}, {"acceptance_criteria": []}):
            with self.subTest(update=update):
                response = self.client.post("/verify-skill", json={**self.data, **update})
                self.assertEqual(response.status_code, 422)
        self.generate.assert_not_called()

    def test_real_sdk_uses_structured_review_with_http_mock(self):
        self.gemini.side_effect = self.real_gemini_client
        result = feedback(
            assessment(1, "supported", "The code returns 429.", "file:api/routes.py"),
            assessment(2, "unclear", "The coverage location needs review."),
        )
        reply = httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(result)}]}}],
        })
        with patch.object(httpx.HTTPTransport, "handle_request", return_value=reply) as transport:
            self.assertEqual(self.verify()["status"], "needs_review")
        transport.assert_called_once()
        config = json.loads(transport.call_args.args[0].content)["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertIn("criteria", config["responseSchema"]["properties"])

    def test_openapi_example_and_response_contract(self):
        operation = self.client.get("/openapi.json").json()["paths"]["/verify-skill"]["post"]
        example = operation["requestBody"]["content"]["application/json"]["examples"]["synthetic_task"]["value"]
        self.assertEqual(example, verification_example)
        self.respond(assessment(1, "unclear", "Need more evidence."), assessment(2, "unclear", "Need more evidence."))
        self.assertEqual(set(self.verify()), {"task_id", "skill", "repository", "status", "checks_passed",
                                            "total_checks", "check_results", "ai_feedback", "review_message",
                                            "evidence_urls"})
