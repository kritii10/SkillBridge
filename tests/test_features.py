import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from jobs import prepare_jobs
from reschedule import plan_week
from trends import TrendHistoryError, rank_skills, save_week, week_start


class FeatureTests(unittest.TestCase):
    def test_skill_count_once_per_job(self):
        jobs = [{"description": "Redis, redis and Docker"}, {"description": "Docker"}]
        self.assertEqual(rank_skills(jobs), {"docker": 2, "redis": 1})

    def test_weekly_trends_and_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "history.json"
            save_week(file, "Backend", {"redis": 1}, week="2026-11-08")
            result = save_week(file, "Backend", {"redis": 3}, week="2026-11-15")
            self.assertEqual(result[0]["change"], 2)
            save_week(file, "Backend", {"redis": 4}, week="2026-11-15")
            self.assertEqual(len(json.loads(file.read_text())), 2)

    def test_carry_forward_and_no_duplicate(self):
        existing = [{"title": "Learn Redis", "status": "Done"}, {"title": "Cache API", "status": "In progress", "notion_page_id": "42"}]
        proposed = [{"title": "Cache API"}, {"title": "Add TTL"}]
        result = plan_week(existing, proposed, monday=date(2026, 11, 23))
        self.assertEqual(len(result["to_update"]), 1)
        self.assertEqual([task["title"] for task in result["to_create"]], ["Add TTL"])
        self.assertEqual(result["to_update"][0]["due_date"], "2026-11-23")

    def test_job_role_filter_and_deduplication(self):
        posting = {
            "title": "Backend Engineer",
            "company": "Example",
            "description": "FastAPI, FastAPI and Python.",
            "url": "https://example.com/jobs?id=3&utm_source=feed",
            "target_role": "SDE-1",
        }
        jobs = [
            posting,
            {**posting, "url": "https://example.com/jobs?id=3", "description": "Updated FastAPI listing"},
            {**posting, "url": None, "title": " backend  engineer ", "description": "fastapi, fastapi and python."},
            {**posting, "description": "RAG", "target_role": "AI Engineer"},
            {"title": "Blank", "description": "  "},
            {"title": "Other", "description": "PostgreSQL"},
        ]
        selected = prepare_jobs(jobs, role="Backend Developer")
        self.assertEqual(selected, [posting, jobs[-1]])
        self.assertEqual(rank_skills(selected), {"fastapi": 1, "postgresql": 1, "python": 1})

    def test_week_boundaries_role_source_isolation_and_comparison(self):
        self.assertEqual(week_start(date(2026, 12, 5)), date(2026, 11, 29))
        self.assertEqual(week_start(date(2026, 12, 6)), date(2026, 12, 6))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "history.json"
            earlier = {"python": 2, "redis": 1, "fastapi": 1}
            current = {"python": 2, "fastapi": 3}
            save_week(file, "Backend Developer", earlier, week="2026-11-30", source="live")
            save_week(file, "SDE-1", earlier, week="2026-12-05", source="live")
            save_week(file, "AI Engineer", {"rag": 3}, week="2026-11-29", source="live")
            save_week(file, "SDE-1", {"python": 10}, week="2026-11-29", source="sample")
            result = save_week(file, "SDE-1 / Backend Developer", current, week="2026-12-06", source="live")
            self.assertEqual({item["skill"]: item["change"] for item in result}, {
                "fastapi": 2, "python": 0, "redis": -1,
            })
            self.assertEqual(result[-1], {"skill": "redis", "this_week": 0, "last_week": 1, "change": -1})
            ai_result = save_week(file, "ai engineer", {"rag": 1}, week="2026-12-06", source="live")
            self.assertEqual(ai_result, [{"skill": "rag", "this_week": 1, "last_week": 3, "change": -2}])
            self.assertEqual(len(json.loads(file.read_text())), 5)

    def test_legacy_daily_snapshots_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "history.json"
            file.write_text(json.dumps([
                {"week": "2026-11-30", "role": "Backend Developer", "counts": {"redis": 1}},
                {"week": "2026-12-02", "role": "backend developer", "counts": {"redis": 2}},
            ]))
            changes = save_week(file, "SDE-1", {"redis": 3}, week="2026-12-06")
            self.assertEqual(changes[0]["last_week"], 2)
            self.assertEqual(len(json.loads(file.read_text())), 2)
            file.write_text('{"unfinished":')
            with self.assertRaises(TrendHistoryError):
                save_week(file, "AI Engineer", {"rag": 1}, week="2026-12-06")
            self.assertEqual(file.read_text(), '{"unfinished":')

    def test_concurrent_trend_writes_keep_distinct_roles(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "history.json"
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [
                    pool.submit(save_week, file, f"role {index}", {"python": 1}, week="2026-12-06")
                    for index in range(12)
                ]
                for future in futures:
                    future.result()
            self.assertEqual(len(json.loads(file.read_text())), 12)

    def test_completed_slot_missing_page_and_role_scoped_updates(self):
        monday = date(2026, 12, 7)
        existing = [
            {"title": "Read docs", "status": " Done ", "due_date": "2026-12-07"},
            {"title": "Write tests", "status": "In progress", "task_id": "stable-1",
             "target_role": "SDE-1"},
            {"title": "Updated tests", "status": "In progress", "task_id": "stable-1",
             "notion_page_id": "backend-page", "target_role": "Backend Developer"},
            {"title": "Existing draft", "status": "Not started"},
            {"title": "Inspect traces", "status": "In progress", "notion_page_id": "ai-page",
             "target_role": "AI Engineer"},
        ]
        proposed = [{"title": title, "skill": "Testing"} for title in (
            "Read docs", "Existing draft", "Inspect traces", " inspect  traces ", "Review output",
        )]
        result = plan_week(existing, proposed, monday=monday, role="SDE-1")
        updated = result["to_update"]
        self.assertEqual([(task["notion_page_id"], task["task_id"], task["status"]) for task in updated], [
            ("backend-page", "stable-1", "In progress"),
        ])
        self.assertEqual(updated[0]["due_date"], "2026-12-08")
        self.assertEqual([(task["title"], task["due_date"]) for task in result["to_create"]], [
            ("Inspect traces", "2026-12-10"), ("Review output", "2026-12-11"),
        ])

    def test_retry_keys_and_round_trip(self):
        monday = date(2026, 12, 7)
        role = "SDE-1"
        proposed = [{"title": f"Task {index}", "skill": "Testing"} for index in range(5)]
        first = plan_week([], proposed, monday=monday, role=role)["to_create"]
        self.assertEqual(len(first), 5)
        revised = [{**task, "title": f"Revised {task['title']}"} for task in proposed]
        retry = plan_week([], revised, monday=monday, role="Backend Developer")["to_create"]
        self.assertEqual([task["task_id"] for task in first], [task["task_id"] for task in retry])
        records = [{**task, "notion_page_id": str(index)} for index, task in enumerate(first)]
        records[0]["status"] = "Completed"
        partial_retry = plan_week(records[:2], revised, monday=monday, role=role)["to_create"]
        self.assertEqual([task["task_id"] for task in partial_retry], [task["task_id"] for task in first[2:]])
        rerun = plan_week(records, revised, monday=monday, role=role)
        self.assertEqual(rerun["to_create"], [])
        self.assertEqual([task["notion_page_id"] for task in rerun["to_update"]], ["1", "2", "3", "4"])
        self.assertEqual([task["due_date"] for task in rerun["to_update"]], [task["due_date"] for task in first[1:]])
        separate = plan_week(records, revised, monday=monday, role="AI Engineer")
        self.assertEqual(separate["to_update"], [])
        self.assertEqual(len(separate["to_create"]), 5)
        self.assertNotEqual(first[0]["task_id"], separate["to_create"][0]["task_id"])


if __name__ == "__main__":
    unittest.main()
