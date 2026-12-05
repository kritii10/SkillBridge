"""Count skill mentions and store weekly job-market snapshots in local JSON."""
import fcntl
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from jobs import prepare_jobs, role_key

MARKET_TIMEZONE = ZoneInfo("Asia/Kolkata")
SKILLS = {
    "python": ["python"],
    "fastapi": ["fastapi"],
    "docker": ["docker"],
    "redis": ["redis"],
    "postgresql": ["postgresql", "postgres"],
    "kubernetes": ["kubernetes", "k8s"],
    "ci/cd": ["ci/cd", "github actions", "jenkins"],
    "aws": ["aws", "amazon web services"],
    "rest api": ["rest api", "restful"],
    "llm": ["llm", "llms", "large language model", "large language models"],
    "rag": ["rag", "retrieval-augmented generation", "retrieval augmented generation"],
    "langgraph": ["langgraph"],
    "machine learning": ["machine learning"],
    "pytorch": ["pytorch"],
    "scikit-learn": ["scikit-learn", "sklearn"],
}
SKILL_PATTERNS = {
    skill: re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, synonyms)) + r")(?!\w)", re.I)
    for skill, synonyms in SKILLS.items()
}


class TrendHistoryError(ValueError):
    """Stored trend history is not valid."""


def week_start(day: date | None = None) -> date:
    """Use a Sunday-to-Saturday market week in Asia/Kolkata."""
    day = day or datetime.now(MARKET_TIMEZONE).date()
    return day - timedelta(days=(day.weekday() + 1) % 7)


def rank_skills(jobs: list[dict]) -> dict[str, int]:
    postings = prepare_jobs(jobs)
    counts = {
        skill: sum(bool(pattern.search(job["description"])) for job in postings)
        for skill, pattern in SKILL_PATTERNS.items()
    }
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return {skill: count for skill, count in ranked if count}


def compare_weeks(current: dict[str, int], previous: dict[str, int]) -> list[dict]:
    skills = sorted(current.keys() | previous.keys(), key=lambda skill: (-current.get(skill, 0), skill))
    return [
        {
            "skill": skill,
            "this_week": current.get(skill, 0),
            "last_week": previous.get(skill, 0),
            "change": current.get(skill, 0) - previous.get(skill, 0),
        }
        for skill in skills
    ]


def _load_history(path: Path) -> dict:
    """Collapse legacy daily snapshots to the latest date in each weekly bucket."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise TrendHistoryError("Trend history is not valid JSON.") from exc

    snapshots = {}
    if not isinstance(records, list):
        raise TrendHistoryError("Trend history must contain a list of snapshots.")
    for record in records:
        try:
            day = date.fromisoformat(record["week"])
            role = role_key(record["role"])
            source = record.get("source", "sample")
            counts = record["counts"]
            if source not in {"sample", "live"} or not isinstance(counts, dict) or any(
                type(count) is not int or count < 0 for count in counts.values()
            ):
                raise ValueError("Invalid snapshot")
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise TrendHistoryError("Trend history contains an invalid snapshot.") from exc
        key = (week_start(day).isoformat(), role, source)
        if key not in snapshots or day >= snapshots[key][0]:
            snapshots[key] = (day, counts)
    return snapshots


def _write_history(path: Path, records: list[dict]) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            json.dump(records, temp, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)


def save_week(
    data_path: str | Path,
    role: str,
    counts: dict[str, int],
    *,
    week: str | None = None,
    source: str = "sample",
) -> list[dict]:
    """Replace this week's snapshot and compare with the latest earlier one."""
    path = Path(data_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bucket = week_start(date.fromisoformat(week) if week else None).isoformat()
    role = role_key(role)

    # Lock a separate file so replacement of the JSON doesn't release the lock.
    with path.with_suffix(path.suffix + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        history = _load_history(path)
        previous_keys = [
            key for key in history if key[1:] == (role, source) and key[0] < bucket
        ]
        previous = history[max(previous_keys)][1] if previous_keys else {}
        history[bucket, role, source] = (date.fromisoformat(bucket), counts)
        _write_history(path, [
            {"week": week_id, "role": role_id, "source": source_id, "counts": snapshot[1]}
            for (week_id, role_id, source_id), snapshot in sorted(history.items())
        ])
    return compare_weeks(counts, previous)
