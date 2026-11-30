import json
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException
from google.genai.errors import APIError
from httpx import TimeoutException

from agents import GeminiConfigurationError
from crew_pipeline import InvalidPlanError, run_analysis
from models import AnalysisRequest
from reschedule import plan_week
from trends import rank_skills, save_week

app = FastAPI(title="Personalized Upskilling Agent")
sample_path = Path(__file__).resolve().parent / "data" / "sample_request.json"
sample_request = json.loads(sample_path.read_text(encoding="utf-8"))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze-gap")
def analyze_gap(
    payload: Annotated[
        AnalysisRequest,
        Body(openapi_examples={"backend": {"value": sample_request}}),
    ],
):
    data = payload.model_dump(mode="json")

    try:
        plan = run_analysis(data)
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except InvalidPlanError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Gemini did not respond in time.") from exc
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

    counts = rank_skills(data["jobs"])

    changes = save_week(
        "data/trend_history.json",
        data["target_role"],
        counts
    )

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
        proposed_tasks
    )

    return {
        "role": data["target_role"],
        "plan": plan,
        "trends": changes,
        "task_updates": updates
    }
