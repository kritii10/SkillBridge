"""Simple, explainable keyword-frequency trends (not an LLM guess)."""
import json
from datetime import date
from pathlib import Path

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
}


def rank_skills(jobs: list[dict]) -> dict[str, int]:
    import re
    counts = {}
    for skill, synonyms in SKILLS.items():
        count = sum(any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", job["description"], re.I) for term in synonyms) for job in jobs)
        if count:
            counts[skill] = count
    return dict(sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])))


def compare_weeks(current: dict[str, int], previous: dict[str, int]) -> list[dict]:
    return [
        {"skill": skill, "this_week": count, "last_week": previous.get(skill, 0), "change": count - previous.get(skill, 0)}
        for skill, count in current.items()
    ]


def save_week(data_path: str | Path, role: str, counts: dict[str, int], *, week: str | None = None) -> list[dict]:
    """Save counts and compare with latest *earlier* record for this role.

    Re-running the same week replaces that week's entry instead of duplicating it.
    """
    path = Path(data_path)
    history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    week = week or date.today().isoformat()
    earlier = [record for record in history if record["role"] == role and record["week"] < week]
    previous = max(earlier, key=lambda item: item["week"])["counts"] if earlier else {}
    history = [record for record in history if not (record["role"] == role and record["week"] == week)]
    history.append({"week": week, "role": role, "counts": counts})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(history, key=lambda item: (item["week"], item["role"])), indent=2), encoding="utf-8")
    return compare_weeks(counts, previous)
