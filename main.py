import json
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Response
from google.genai.errors import APIError
from httpx import RequestError, TimeoutException

from agents import GeminiConfigurationError
from crew_pipeline import InvalidPlanError, run_analysis
from jobs import prepare_jobs
from models import AnalysisRequest, VerificationRequest, VerificationResponse
from reschedule import plan_week
from skill_verifier import verify_skill
from trends import TrendHistoryError, rank_skills, save_week, week_start

app = FastAPI(title="Personalized Upskilling Agent")
sample_path = Path(__file__).resolve().parent / "data" / "sample_request.json"
sample_request = json.loads(sample_path.read_text(encoding="utf-8"))
verification_example = json.loads(sample_path.with_name("sample_verification_request.json").read_text(encoding="utf-8"))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/verify-skill", response_model=VerificationResponse)
def verify_skill_endpoint(
    payload: Annotated[
        VerificationRequest,
        Body(openapi_examples={"synthetic_task": {"summary": "Synthetic coding task evidence", "value": verification_example}}),
    ],
):
    return verify_skill(payload)


@app.post("/analyze-gap")
def analyze_gap(
    payload: Annotated[
        AnalysisRequest,
        Body(openapi_examples={"backend": {"value": sample_request}}),
    ],
    response: Response,
):
    data = payload.model_dump(mode="json")
    data["jobs"] = prepare_jobs(data["jobs"], role=data["target_role"])
    week = week_start()

    try:
        plan = run_analysis(data)
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except InvalidPlanError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Gemini did not respond in time.") from exc
    except RequestError as exc:
        raise HTTPException(status_code=503, detail="Could not reach Gemini. Try again later.") from exc
    except APIError as exc:
        if exc.code == 429:
            raise HTTPException(
                status_code=429, detail="Gemini quota or rate limit reached. Check your project quota."
            ) from exc
        if exc.code == 503:
            raise HTTPException(
                status_code=503, detail="Gemini is temporarily unavailable. Try again later."
            ) from exc
        if exc.code in {400, 401, 403, 404}:
            raise HTTPException(
                status_code=502, detail="Gemini rejected the request. Check the API key and model access."
            ) from exc
        raise HTTPException(status_code=502, detail="Gemini returned an upstream error.") from exc

    changes = []
    if data["jobs"]:
        try:
            changes = save_week(
                "data/trend_history.json",
                data["target_role"],
                rank_skills(data["jobs"]),
                week=week.isoformat(),
                source=data["job_source"],
            )
        except (TrendHistoryError, OSError) as exc:
            raise HTTPException(status_code=500, detail="Could not update local trend history.") from exc

    proposed_tasks = [
        {
            "title": task["title"],
            "description": task["description"],
            "skill": plan["skill"]
        }
        for task in plan["tasks"]
    ]

    updates = plan_week(
        data["existing_tasks"],
        proposed_tasks,
        monday=week + timedelta(days=1),
        role=data["target_role"],
    )

    response.headers["X-SkillBridge-Week-Start"] = week.isoformat()
    response.headers["X-SkillBridge-Job-Source"] = data["job_source"]
    return {
        "role": data["target_role"],
        "plan": plan,
        "trends": changes,
        "task_updates": updates
    }
