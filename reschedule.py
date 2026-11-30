"""Keep unfinished Notion tasks instead of creating duplicates."""
from datetime import date, timedelta

FINISHED = {"done", "completed"}


def plan_week(existing_tasks: list[dict], proposed_tasks: list[dict], *, monday: date | None = None, max_tasks: int = 5) -> dict:
    monday = monday or (date.today() + timedelta(days=(7 - date.today().weekday()) % 7))
    unfinished = [task.copy() for task in existing_tasks if task.get("status", "").strip().lower() not in FINISHED]
    # Keep only one copy of each existing task based on its page ID if available, else title.
    carried = []
    seen = set()
    for task in unfinished:
        key = task.get("notion_page_id") or task.get("title", "").strip().lower()
        if key not in seen:
            seen.add(key)
            carried.append(task)
    carried = carried[:max_tasks]
    slots = max_tasks - len(carried)
    existing_titles = {task.get("title", "").strip().lower() for task in carried}
    new_tasks = []
    for task in proposed_tasks:
        title = task.get("title", "").strip().lower()
        if title and title not in existing_titles and len(new_tasks) < slots:
            new_tasks.append({**task, "status": "Not started"})
            existing_titles.add(title)
    # Reassign due dates to the five weekdays; n8n should update carried pages rather than recreate them.
    for index, task in enumerate(carried + new_tasks):
        task["due_date"] = (monday + timedelta(days=index)).isoformat()
    return {"to_update": carried, "to_create": new_tasks}
