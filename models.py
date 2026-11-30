from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl, JsonValue, StringConstraints


NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class JobPost(BaseModel):
    title: str
    description: str


class RepoFile(BaseModel):
    path: NonBlankText
    content: str


class Repo(BaseModel):
    name: str
    readme: str = ""
    files: list[str] = Field(default_factory=list, description="Repository paths without file contents.")
    url: HttpUrl | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    dependency_files: list[RepoFile] = Field(default_factory=list)
    project_files: list[RepoFile] = Field(default_factory=list)


class WeeklyTask(BaseModel):
    title: str
    skill: str
    status: str = "Not started"
    due_date: str | None = None
    notion_page_id: str | None = None


class AnalysisRequest(BaseModel):
    target_role: str
    resume_text: str
    jobs: list[JobPost]
    repos: list[Repo] = Field(default_factory=list, max_length=10)
    existing_tasks: list[WeeklyTask] = Field(default_factory=list)


class PlanTask(BaseModel):
    title: NonBlankText
    description: NonBlankText


class LearningPlan(BaseModel):
    skill: NonBlankText
    project: NonBlankText
    reason: str | None = None
    tasks: list[PlanTask] = Field(min_length=5, max_length=5)
