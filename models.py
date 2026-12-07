from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, HttpUrl, JsonValue, StringConstraints, computed_field, model_validator


NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class JobPost(BaseModel):
    title: str
    description: str
    company: str | None = None
    url: HttpUrl | None = None
    location: str | None = None
    published_date: date | None = None
    target_role: NonBlankText | None = None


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
    task_id: NonBlankText | None = None
    target_role: NonBlankText | None = None
    description: str | None = None


class AnalysisRequest(BaseModel):
    target_role: NonBlankText
    resume_text: str
    jobs: list[JobPost]
    repos: list[Repo] = Field(default_factory=list, max_length=10)
    existing_tasks: list[WeeklyTask] = Field(default_factory=list)
    job_source: Literal["sample", "live"] = "sample"


class PlanTask(BaseModel):
    title: NonBlankText
    description: NonBlankText


class LearningPlan(BaseModel):
    skill: NonBlankText
    project: NonBlankText
    reason: str | None = None
    tasks: list[PlanTask] = Field(min_length=5, max_length=5)


CommitSHA = Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{40}$", to_lower=True)]
RepositoryName = Annotated[str, StringConstraints(
    pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]*[A-Za-z0-9_][A-Za-z0-9_.-]*$", max_length=140
)]
Criterion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ChangedFile(BaseModel):
    filename: NonBlankText = Field(max_length=500)
    status: Literal["added", "modified", "renamed", "removed", "changed", "copied", "unchanged"] = "modified"
    content: str | None = Field(default=None, max_length=50_000, description="Complete UTF-8 file text at head_commit.")
    patch: str | None = Field(default=None, max_length=50_000, description="GitHub unified diff for this file.")


class WorkflowRun(BaseModel):
    id: int = Field(gt=0, strict=True)
    repository: RepositoryName
    head_sha: CommitSHA
    path: NonBlankText = Field(max_length=500)
    event: NonBlankText = Field(max_length=100)
    status: NonBlankText = Field(max_length=100)
    conclusion: str | None = Field(max_length=100)


class CommitComparison(BaseModel):
    repository: RepositoryName
    base_sha: CommitSHA
    merge_base_sha: CommitSHA
    head_sha: CommitSHA
    status: Literal["ahead", "behind", "diverged", "identical"]
    ahead_by: int = Field(ge=0, strict=True)
    files_complete: bool = Field(default=False, strict=True)


class VerificationRequest(BaseModel):
    task_id: NonBlankText = Field(max_length=200)
    task_title: NonBlankText | None = Field(default=None, max_length=300)
    task_description: NonBlankText | None = Field(default=None, max_length=2_000)
    skill: NonBlankText = Field(max_length=100)
    repository: RepositoryName
    base_commit: CommitSHA
    head_commit: CommitSHA
    comparison: CommitComparison | None = None
    acceptance_criteria: list[Criterion] = Field(min_length=1, max_length=15)
    changed_files: list[ChangedFile] = Field(max_length=60)
    workflow_runs: list[WorkflowRun] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_comparison(self):
        if self.base_commit == self.head_commit:
            raise ValueError("base_commit and head_commit must differ")
        if len({file.filename for file in self.changed_files}) != len(self.changed_files):
            raise ValueError("changed_files must contain distinct filenames")
        if len({run.id for run in self.workflow_runs}) != len(self.workflow_runs):
            raise ValueError("workflow_runs must contain distinct run IDs")
        return self


class VerificationCheck(BaseModel):
    check: str
    status: Literal["passed", "failed", "unknown"]
    detail: str


class CriterionReview(BaseModel):
    criterion_number: int = Field(ge=1, le=15)
    status: Literal["supported", "unmet", "unclear"]
    explanation: NonBlankText
    evidence: list[NonBlankText]
    execution_claim: Literal["none", "passed", "failed"]


class ReviewFeedback(BaseModel):
    summary: NonBlankText
    criteria: list[CriterionReview] = Field(min_length=1, max_length=15)
    potential_problems: list[NonBlankText]
    suggestions: list[NonBlankText]
    overall_assessment: NonBlankText

    @computed_field
    @property
    def requirements_satisfied(self) -> list[str]:
        return [item.explanation for item in self.criteria if item.status == "supported"]

    @computed_field
    @property
    def missing_requirements(self) -> list[str]:
        return [item.explanation for item in self.criteria if item.status != "supported"]


class VerificationResponse(BaseModel):
    task_id: str
    skill: str
    repository: str
    status: Literal["verified", "needs_review", "not_verified"]
    checks_passed: int
    total_checks: int
    check_results: list[VerificationCheck]
    ai_feedback: ReviewFeedback | None
    review_message: str | None
    evidence_urls: list[HttpUrl]
