"""Run both extra features without CrewAI credentials, FastAPI or n8n."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from reschedule import plan_week
from trends import rank_skills, save_week

root = Path(__file__).parent
sample = json.loads((root / "data" / "sample_request.json").read_text(encoding="utf-8"))
counts = rank_skills(sample["jobs"])
with TemporaryDirectory() as folder:
    changes = save_week(Path(folder) / "trend_history.json", sample["target_role"], counts)
example_project_tasks = [{"title": title, "skill": "Redis"} for title in ["Review Redis docs", "Connect Redis", "Cache API response", "Add TTL", "Test cache"]]
schedule = plan_week(sample["existing_tasks"], example_project_tasks, role=sample["target_role"])
print(json.dumps({"market_counts": counts, "trends": changes, "task_updates": schedule}, indent=2))
