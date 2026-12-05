"""Exercise FastAPI, CrewAI and SDK retries with Gemini HTTP calls mocked."""
import copy
import json
import tempfile
import unittest
from datetime import date
from itertools import chain, repeat
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from main import app, sample_request
from models import AnalysisRequest
from trends import save_week

PLAN = {
    "skill": "Redis",
    "project": "Cache the task list endpoint",
    "reason": "Redis appears in all three listings, but the repository does not demonstrate caching.",
    "tasks": [
        {"title": "Configure a Redis client", "description": "Verify the cache connection from FastAPI."},
        {"title": "Cache task lists", "description": "Cache GET /tasks results by filter."},
        {"title": "Configure expiration", "description": "Set a TTL for each cached list."},
        {"title": "Invalidate on writes", "description": "Delete cached lists when tasks change."},
        {"title": "Test cache behavior", "description": "Cover hits, misses, and mutation invalidation."},
    ],
}
MARKET = "Redis appears in three job descriptions."
AUDIT = "The portfolio shows a Python REST API without evidence of Redis caching."
PORTFOLIO = [
    {
        "name": "catalog-api",
        "url": "https://github.com/example/catalog-api",
        "metadata": {"language": "Python", "topics": ["api"], "archived": False},
        "readme": "FastAPI service for managing product catalogs.",
        "files": ["app.py", "requirements.txt"],
        "dependency_files": [{"path": "requirements.txt", "content": "fastapi\n"}],
        "project_files": [{
            "path": "app.py",
            "content": "from fastapi import FastAPI\n\napp = FastAPI()\n",
        }],
    },
    {"name": "job-worker", "readme": "Redis is planned for a future release."},
    {
        "name": "price-tracker",
        "dependency_files": [{"path": "requirements.txt", "content": "redis==6.4.0\n"}],
    },
    {"name": "order-api", "files": ["docker-compose.yml"]},
    {
        "name": "order-data",
        "project_files": [{
            "path": "compose.yml",
            "content": "services:\n  db:\n    image: postgres:17\n",
        }],
    },
]


def gemini_text(text):
    return httpx.Response(
        200,
        json={"candidates": [{"content": {"role": "model", "parts": [{"text": f"Final Answer: {text}"}]}}]},
    )


def gemini_error(code, status):
    return httpx.Response(code, json={"error": {"code": code, "status": status, "message": "Mock error"}})


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict("os.environ", {
            "GEMINI_API_KEY": "mock-gemini-key",
            "GEMINI_MODEL": "gemini/mock-model",
        }))
        self.transport = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        history = Path(self.enterContext(tempfile.TemporaryDirectory())) / "history.json"
        self.save_week = self.enterContext(
            patch("main.save_week", side_effect=lambda _, role, counts, **kwargs: save_week(history, role, counts, **kwargs))
        )

    def mock_responses(self, *responses):
        self.transport.side_effect = chain(responses, repeat(AssertionError("Unexpected Gemini request")))

    def test_health_and_swagger_sample(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        schema = self.client.get("/openapi.json").json()
        content = schema["paths"]["/analyze-gap"]["post"]["requestBody"]["content"]
        self.assertEqual(content["application/json"]["examples"]["backend"]["value"], sample_request)
        self.transport.assert_not_called()

    def test_success_and_retry_keep_three_sequential_tasks(self):
        self.mock_responses(
            gemini_text(MARKET), gemini_error(503, "UNAVAILABLE"),
            gemini_text(AUDIT), gemini_text(json.dumps(PLAN)),
        )
        response = self.client.post("/analyze-gap", json=sample_request)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(set(body), {"role", "plan", "trends", "task_updates"})
        self.assertEqual(body["role"], sample_request["target_role"])
        self.assertEqual(body["plan"], PLAN)
        self.assertIn({"skill": "redis", "this_week": 3, "last_week": 0, "change": 3}, body["trends"])
        self.assertEqual(body["task_updates"]["to_update"][0]["notion_page_id"], "example-inprogress-id")
        self.assertEqual(len(body["task_updates"]["to_create"]), 4)

        requests = [call.args[0] for call in self.transport.call_args_list]
        self.assertEqual(len(requests), 4)
        self.assertTrue(all(request.url.path.endswith("/models/mock-model:generateContent") for request in requests))
        self.assertIn("Job Market Analyst", requests[0].content.decode())
        self.assertIn(MARKET, requests[1].content.decode())
        self.assertEqual(requests[1].content, requests[2].content)
        self.assertIn(AUDIT, requests[3].content.decode())

    def test_portfolio_evidence_reaches_the_auditor(self):
        audit = "FastAPI is demonstrated in catalog-api/app.py. Redis is declared in price-tracker/requirements.txt."
        repos_to_submit = PORTFOLIO + [
            {"name": name}
            for name in ("portfolio-site", "report-cli", "events-api", "data-loader", "notes-app")
        ]
        self.mock_responses(gemini_text(MARKET), gemini_text(audit), gemini_text(json.dumps(PLAN)))
        response = self.client.post("/analyze-gap", json={**sample_request, "repos": repos_to_submit})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["plan"], PLAN)
        requests = [call.args[0] for call in self.transport.call_args_list]
        self.assertEqual(len(requests), 3)
        audit_request = json.loads(requests[1].content)
        prompt = "\n".join(
            part["text"] for message in audit_request["contents"] for part in message["parts"]
        )
        evidence_json = prompt.split("GitHub evidence: ", 1)[1]
        repos, _ = json.JSONDecoder().raw_decode(evidence_json)
        self.assertEqual([repo["name"] for repo in repos], [repo["name"] for repo in repos_to_submit])
        for received, submitted in zip(repos, repos_to_submit, strict=True):
            self.assertEqual({key: received[key] for key in submitted}, submitted)
        for label in ("Demonstrated:", "Dependency declared:", "Documentation only:"):
            self.assertIn(label, prompt)
        self.assertNotIn("catalog-api", requests[0].content.decode())
        self.assertIn(audit, requests[2].content.decode())

    def test_planner_prompt_allows_extension_when_all_skills_are_demonstrated(self):
        audit = "All audited skills are Demonstrated. Redis is used in catalog-api/cache.py."
        extension_plan = {
            **PLAN,
            "project": "Extend Redis caching with request coalescing",
            "reason": "Builds on the Redis cache implemented in catalog-api/cache.py.",
        }
        self.mock_responses(gemini_text(MARKET), gemini_text(audit), gemini_text(json.dumps(extension_plan)))
        response = self.client.post("/analyze-gap", json=sample_request)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["plan"], extension_plan)
        planner_prompt = self.transport.call_args_list[2].args[0].content.decode()
        self.assertIn(audit, planner_prompt)
        self.assertIn("If every audited skill is Demonstrated", planner_prompt)
        self.assertIn("Never describe a Demonstrated skill as missing", planner_prompt)

    def test_portfolio_is_optional_and_accepts_five_repos(self):
        without_repos = {key: value for key, value in sample_request.items() if key != "repos"}
        self.assertEqual(AnalysisRequest.model_validate(without_repos).repos, [])
        self.assertEqual(len(AnalysisRequest.model_validate({**without_repos, "repos": PORTFOLIO}).repos), 5)

    def test_rejects_more_than_ten_repos_before_calling_gemini(self):
        repos = [{"name": f"portfolio-project-{index}"} for index in range(11)]
        response = self.client.post("/analyze-gap", json={**sample_request, "repos": repos})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["loc"], ["body", "repos"])
        self.transport.assert_not_called()
        self.save_week.assert_not_called()

    def test_429_and_503_exhaust_retries_without_writing_trends(self):
        for code, status in [(429, "RESOURCE_EXHAUSTED"), (503, "UNAVAILABLE")]:
            with self.subTest(code=code):
                self.transport.reset_mock()
                self.transport.return_value = gemini_error(code, status)
                response = self.client.post("/analyze-gap", json=sample_request)
                self.assertEqual(response.status_code, code, response.text)
                self.assertEqual(self.transport.call_count, 3)
                self.assertNotIn("plan", response.json())
        self.save_week.assert_not_called()

    def test_inaccessible_model_is_not_retried(self):
        self.transport.return_value = gemini_error(404, "NOT_FOUND")
        response = self.client.post("/analyze-gap", json=sample_request)
        self.assertEqual(response.status_code, 502, response.text)
        self.assertIn("model access", response.json()["detail"])
        self.transport.assert_called_once()
        self.save_week.assert_not_called()

    def test_timeout(self):
        self.transport.side_effect = httpx.ReadTimeout("Mock timeout")
        response = self.client.post("/analyze-gap", json=sample_request)
        self.assertEqual(response.status_code, 504, response.text)
        self.transport.assert_called_once()
        self.save_week.assert_not_called()

    def test_gemini_connection_failure_returns_503(self):
        self.transport.side_effect = httpx.ConnectError("Mock network failure")
        response = self.client.post("/analyze-gap", json=sample_request)
        self.assertEqual(response.status_code, 503, response.text)
        self.save_week.assert_not_called()

    def test_role_scoped_jobs_and_tasks_across_repeated_requests(self):
        backend_job = {
            "title": "Backend Engineer", "description": "FastAPI and Python", "target_role": "Backend Developer",
            "company": "Example", "url": "https://example.com/backend", "published_date": "2026-12-04",
        }
        ai_job = {"title": "AI Engineer", "description": "RAG and PyTorch", "target_role": "AI Engineer"}
        payload = {
            **sample_request,
            "target_role": "SDE-1",
            "job_source": "live",
            "jobs": [backend_job, {**backend_job, "url": "https://example.com/backend?utm_source=feed"}, ai_job],
            "existing_tasks": [],
        }
        with patch("main.run_analysis", return_value=PLAN) as analyze, patch(
            "main.week_start", return_value=date(2026, 12, 6)
        ):
            first = self.client.post("/analyze-gap", json=payload)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.headers["X-SkillBridge-Week-Start"], "2026-12-06")
            self.assertEqual(first.headers["X-SkillBridge-Job-Source"], "live")
            submitted = analyze.call_args.args[0]["jobs"]
            self.assertEqual(len(submitted), 1)
            self.assertEqual({key: submitted[0][key] for key in backend_job}, backend_job)
            tasks = [{**task, "notion_page_id": str(index)} for index, task in enumerate(
                first.json()["task_updates"]["to_create"]
            )]
            self.assertEqual(len(tasks), 5)
            tasks[0]["status"] = "Done"
            retry = self.client.post("/analyze-gap", json={**payload, "existing_tasks": tasks})
            self.assertEqual(retry.status_code, 200, retry.text)
            self.assertEqual(retry.json()["trends"], first.json()["trends"])
            self.assertEqual(retry.json()["task_updates"]["to_create"], [])
            self.assertEqual(len(retry.json()["task_updates"]["to_update"]), 4)
            ai = self.client.post("/analyze-gap", json={**payload, "target_role": "AI Engineer", "existing_tasks": tasks})
            self.assertEqual(ai.status_code, 200, ai.text)
            self.assertEqual([job["title"] for job in analyze.call_args.args[0]["jobs"]], ["AI Engineer"])
            self.assertEqual({trend["skill"] for trend in ai.json()["trends"]}, {"rag", "pytorch"})
            self.assertEqual(ai.json()["task_updates"]["to_update"], [])
            self.assertEqual(len(ai.json()["task_updates"]["to_create"]), 5)
        self.transport.assert_not_called()

    def test_blank_jobs_and_empty_repositories_do_not_write_trends(self):
        self.mock_responses(gemini_text("No market evidence."), gemini_text("No portfolio evidence."), gemini_text(json.dumps(PLAN)))
        payload = {**sample_request, "jobs": [{"title": "Empty listing", "description": "  "}], "repos": []}
        response = self.client.post("/analyze-gap", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["trends"], [])
        market_prompt = self.transport.call_args_list[0].args[0].content.decode()
        self.assertIn("Job descriptions: []", market_prompt)
        self.save_week.assert_not_called()

    def test_invalid_job_metadata_or_role_returns_422_before_gemini(self):
        valid_job = {"title": "Backend Engineer", "description": "FastAPI"}
        for changes in (
            {"target_role": "  "},
            {"job_source": "unknown"},
            {"jobs": [{**valid_job, "url": "not a url"}]},
            {"jobs": [{**valid_job, "published_date": "yesterday"}]},
        ):
            with self.subTest(changes=changes):
                response = self.client.post("/analyze-gap", json={**sample_request, **changes})
                self.assertEqual(response.status_code, 422, response.text)
        self.transport.assert_not_called()
        self.save_week.assert_not_called()

    def test_missing_configuration(self):
        for setting in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            with self.subTest(setting=setting), patch.dict("os.environ", {setting: ""}):
                response = self.client.post("/analyze-gap", json=sample_request)
                self.assertEqual(response.status_code, 503, response.text)
                self.assertIn(setting, response.json()["detail"])
        self.transport.assert_not_called()
        self.save_week.assert_not_called()

    def test_invalid_plans(self):
        blank_description = copy.deepcopy(PLAN)
        blank_description["tasks"][0]["description"] = " "
        for output in (
            "I could not make a plan.",
            json.dumps({**PLAN, "tasks": PLAN["tasks"][:4]}),
            json.dumps({**PLAN, "skill": ""}),
            json.dumps(blank_description),
        ):
            with self.subTest(output=output):
                self.mock_responses(gemini_text(MARKET), gemini_text(AUDIT), gemini_text(output))
                response = self.client.post("/analyze-gap", json=sample_request)
                self.assertEqual(response.status_code, 502, response.text)
        self.save_week.assert_not_called()


if __name__ == "__main__":
    unittest.main()
