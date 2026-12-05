"""Normalize role labels and select distinct, usable job postings."""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def role_key(role: str) -> str:
    normalized = normalize_text(role)
    if normalized in {"sde-1", "backend developer", "sde-1 / backend developer"}:
        return "SDE-1 / Backend Developer"
    if normalized == "ai engineer":
        return "AI Engineer"
    return normalized


def _job_url_key(url: str) -> str:
    parts = urlsplit(url)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
    ]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(sorted(query)), ""))


def prepare_jobs(jobs: list[dict], *, role: str | None = None) -> list[dict]:
    selected_role = role_key(role) if role is not None else None
    selected = []
    urls = set()
    postings = set()
    for job in jobs:
        job_role = job.get("target_role")
        if selected_role is not None and job_role and role_key(job_role) != selected_role:
            continue
        description = normalize_text(job["description"])
        if not description:
            continue
        fingerprint = (
            normalize_text(job.get("company") or ""),
            normalize_text(job.get("title") or ""),
            description,
        )
        url = _job_url_key(job["url"]) if job.get("url") else None
        if fingerprint in postings or (url and url in urls):
            continue
        postings.add(fingerprint)
        if url:
            urls.add(url)
        selected.append(job)
    return selected
