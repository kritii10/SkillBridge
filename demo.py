"""Run both extra features without CrewAI credentials, FastAPI or n8n."""
import json
from datetime import date
from pathlib import Path
from reschedule import plan_week
from trends import rank_skills, save_week

root = Path(__file__).parent
sample = json.loads((root / "data" / "sample_request.json").read_text(encoding="utf-8"))
counts = rank_skills(sample["jobs"])
changes = save_week(root / "data" / "trend_history.json", sample["target_role"], counts, week=date.today().isoformat())
example_project_tasks = [{"title": title, "skill": "Redis"} for title in ["Review Redis docs", "Connect Redis", "Cache API response", "Add TTL", "Test cache"]]
schedule = plan_week(sample["existing_tasks"], example_project_tasks)
print(json.dumps({"market_counts": counts, "trends": changes, "task_updates": schedule}, indent=2))
