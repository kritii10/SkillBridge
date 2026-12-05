"""Create task instructions from the caller's current task snapshot."""
from datetime import date, timedelta
from uuid import NAMESPACE_URL, uuid5

from jobs import normalize_text, role_key
from trends import week_start

FINISHED = {"done", "completed"}


def _finished(task: dict) -> bool:
    return normalize_text(task.get("status") or "") in FINISHED


def _existing_for_role(tasks: list[dict], role: str | None) -> tuple[list[dict], set[tuple[str, str]]]:
    eligible = [
        task for task in tasks
        if normalize_text(task.get("title", ""))
        and (not role or not task.get("target_role") or role_key(task["target_role"]) == role)
    ]
    # For duplicate records prefer completed status, then a usable page ID.
    ordered = sorted(eligible, key=lambda task: (not _finished(task), not bool(task.get("notion_page_id"))))
    unique = []
    seen = set()
    for task in ordered:
        keys = {("title", normalize_text(task["title"]))}
        keys.update((field, task[field]) for field in ("task_id", "notion_page_id") if task.get(field))
        if not seen.intersection(keys):
            unique.append(task)
        seen.update(keys)
    return unique, seen


def _task_id(role: str | None, kind: str, value: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"skillbridge:{role or ''}:{kind}:{value}"))


def _due_day(task: dict) -> str | None:
    # Notion can provide either a date or a timestamp. The leading day is its calendar date.
    due = task.get("due_date")
    return due[:10] if due else None


def plan_week(
    existing_tasks: list[dict],
    proposed_tasks: list[dict],
    *,
    monday: date | None = None,
    max_tasks: int = 5,
    role: str | None = None,
) -> dict:
    """Keep one task per weekday and prefer unfinished work to new tasks."""
    monday = monday or (week_start() + timedelta(days=1))
    role = role_key(role) if role else None
    weekdays = [(monday + timedelta(days=offset)).isoformat() for offset in range(max_tasks)]
    existing, known_keys = _existing_for_role(existing_tasks, role)
    known_titles = {value for field, value in known_keys if field == "title"}
    occupied = {_due_day(task) for task in existing if _finished(task)}
    available = [day for day in weekdays if day not in occupied]

    scheduled = []
    pending = []
    for task in existing:
        if _finished(task):
            continue
        due = _due_day(task)
        if due in available:
            available.remove(due)
            scheduled.append((due, task))
        else:
            pending.append(task)

    for task in pending[:len(available)]:
        scheduled.append((available.pop(0), task))

    to_update = [
        {
            **task,
            "target_role": role or task.get("target_role"),
            "task_id": task.get("task_id") or _task_id(role, "legacy", task["notion_page_id"]),
            "due_date": due,
        }
        for due, task in sorted(scheduled, key=lambda item: item[0])
        if task.get("notion_page_id")
    ]

    # A slot has the same creation ID on retries, even if Gemini revises the text.
    slots = [(day, _task_id(role, "slot", day)) for day in available]
    slots = [slot for slot in slots if ("task_id", slot[1]) not in known_keys]
    to_create = []
    for task in proposed_tasks:
        title = normalize_text(task.get("title", ""))
        if not title or title in known_titles:
            continue
        if not slots:
            break
        due, task_id = slots.pop(0)
        to_create.append({
            **task,
            "target_role": role,
            "status": "Not started",
            "task_id": task_id,
            "due_date": due,
        })
        known_titles.add(title)
    return {"to_update": to_update, "to_create": to_create}
