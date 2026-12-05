import os
from pathlib import Path

from crewai import Agent
from crewai.llms.providers.gemini.completion import GeminiCompletion
from dotenv import load_dotenv
from google.genai.types import HttpOptions, HttpRetryOptions


class GeminiConfigurationError(ValueError):
    pass


def gemini_settings() -> tuple[str, str]:
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key in {"YOUR_API_KEY", "your_actual_gemini_api_key"}:
        raise GeminiConfigurationError("Set GEMINI_API_KEY in .env or the environment.")

    model = os.getenv("GEMINI_MODEL", "").strip().removeprefix("gemini/").removeprefix("models/")
    if not model:
        raise GeminiConfigurationError("Set GEMINI_MODEL to a model enabled for your Gemini API project.")

    return api_key, model


def build_gemini_llm() -> GeminiCompletion:
    api_key, model = gemini_settings()
    return GeminiCompletion(
        model=model,
        api_key=api_key,
        use_vertexai=False,
        client_params={
            "http_options": HttpOptions(
                timeout=30_000,
                retry_options=HttpRetryOptions(
                    attempts=3,
                    initial_delay=1,
                    max_delay=4,
                    # CrewAI already retries 429; keep SDK retries for 503 only.
                    http_status_codes=[503],
                ),
            ),
        },
    )


def build_agents():
    gemini_llm = build_gemini_llm()

    market_analyst = Agent(
        role="Job Market Analyst",
        goal="Identify the most demanded technical skills from job descriptions.",
        backstory=(
            "You are a technical recruitment analyst who examines "
            "software engineering and AI engineering job postings "
            "to identify frequently required skills."
        ),
        llm=gemini_llm,
        max_retry_limit=0,
        allow_delegation=False
    )

    portfolio_auditor = Agent(
        role="Portfolio Skill Auditor",
        goal="Assess job requirements against the user's resume and evidence across all supplied repositories.",
        backstory=(
            "You are a technical portfolio reviewer who cites the repository and file "
            "behind each finding and distinguishes implementation from claims."
        ),
        llm=gemini_llm,
        max_retry_limit=0,
        allow_delegation=False
    )

    project_planner = Agent(
        role="Weekly Micro-Project Planner",
        goal="Recommend one practical micro-project and five learning tasks based on the user's missing skills.",
        backstory=(
            "You are a software engineering mentor who creates "
            "small, practical coding projects. "
            "Each project should take approximately 4 to 6 hours "
            "and help the user improve a missing technical skill."
        ),
        llm=gemini_llm,
        max_retry_limit=0,
        allow_delegation=False
    )

    return market_analyst, portfolio_auditor, project_planner
