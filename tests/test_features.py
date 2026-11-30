import tempfile
import unittest
from datetime import date
from pathlib import Path
from reschedule import plan_week
from trends import rank_skills, save_week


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
            self.assertEqual(len(__import__("json").loads(file.read_text())), 2)

    def test_carry_forward_and_no_duplicate(self):
        existing = [{"title": "Learn Redis", "status": "Done"}, {"title": "Cache API", "status": "In progress", "notion_page_id": "42"}]
        proposed = [{"title": "Cache API"}, {"title": "Add TTL"}]
        result = plan_week(existing, proposed, monday=date(2026, 11, 23))
        self.assertEqual(len(result["to_update"]), 1)
        self.assertEqual([task["title"] for task in result["to_create"]], ["Add TTL"])
        self.assertEqual(result["to_update"][0]["due_date"], "2026-11-23")


if __name__ == "__main__":
    unittest.main()
