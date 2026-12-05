# Personalized Upskilling & Job-Gap Bridge Agent

`POST /analyze-gap` takes a target role, resume, job descriptions, repository evidence, and any existing learning tasks. It returns `role`, `plan`, `trends`, and `task_updates`. The sample request uses fictional backend job listings and portfolio evidence.

## Multi-repository API contract

Send one JSON object to `POST /analyze-gap` with `Content-Type: application/json`. The generated request schema is under `components.schemas.AnalysisRequest` in `GET /openapi.json` and is also available in Swagger UI at `/docs`.

| Field | Required | JSON type and default |
| --- | --- | --- |
| `target_role` | Yes | Nonblank string. Use `SDE-1 / Backend Developer` or `AI Engineer` for the weekly analyses. |
| `resume_text` | Yes | String |
| `jobs` | Yes | Array of job objects, described below. |
| `repos` | No | Array of up to 10 repository objects. Defaults to `[]`. |
| `existing_tasks` | No | Array of task objects, described below. Defaults to `[]`. |
| `job_source` | No | `"live"` for collected postings or `"sample"` for examples. Defaults to `"sample"`. |

**Job object.** Required `title` and `description` are strings. Optional fields default to `null`. They are `company` and `location` (strings), `url` (HTTP(S) URL), `published_date` (a YYYY-MM-DD calendar date), and `target_role` (nonblank string). Jobs with an explicit different role or a blank description are dropped. Untagged jobs belong to the request role. The first matching posting wins when a normalized URL or normalized company, title, and description match. The URL comparison removes fragments and `utm_*` query parameters and preserves other query parameters.

**Existing task object.** Required `title` and `skill` are strings. Optional `status` is a string and defaults to `"Not started"`. Optional `description`, `due_date`, `notion_page_id`, `task_id`, and `target_role` accept strings or `null` and default to `null`. Send a YYYY-MM-DD due date and the actual Notion page ID when available. Send the existing stable task ID if it was already assigned. Untagged legacy tasks belong to the request role, so scope the task query before supplying them. `SDE-1` and `Backend Developer` both resolve to `SDE-1 / Backend Developer` for storage and task matching. The response's top-level `role` echoes the submitted label.

Each repository uses these fields.

| Field | Required | JSON type and default |
| --- | --- | --- |
| `name` | Yes | String |
| `url` | No | HTTP(S) URL string up to 2,083 characters or `null`. Defaults to `null`. |
| `metadata` | No | Object with any JSON values, such as `language`, `topics`, and `archived`. Defaults to `{}`. |
| `readme` | No | String with the README text. Defaults to `""`. |
| `files` | No | Array of path strings. Defaults to `[]`. |
| `dependency_files` | No | Array of objects with a required nonblank string `path` and required string `content`. Defaults to `[]`. |
| `project_files` | No | Same object format as `dependency_files`. Defaults to `[]`. |

Combine metadata, README text, manifests, and source excerpts into one record per repository. Use the repository's full name or URL to match evidence to the correct record during aggregation. Collect the records into one `repos` array and send **one POST per analysis**. URLs identify the source of the evidence. FastAPI uses the text in the request and does not fetch the URL. Send relevant plain-text excerpts to keep the combined evidence within the model's context window.

### Example request with five repositories

```json
{
  "target_role": "Backend Developer",
  "resume_text": "Built Python REST APIs and wrote integration tests.",
  "jobs": [
    {"title": "Backend Engineer", "description": "Build Python APIs with FastAPI, PostgreSQL, and Redis."},
    {"title": "Platform Engineer", "description": "Maintain Docker services and CI/CD with GitHub Actions."}
  ],
  "repos": [
    {
      "name": "task-api",
      "url": "https://github.com/example/task-api",
      "metadata": {"language": "Python", "topics": ["rest-api"]},
      "readme": "An API for managing tasks.",
      "files": ["main.py", "requirements.txt"],
      "dependency_files": [{"path": "requirements.txt", "content": "fastapi\n"}],
      "project_files": [
        {"path": "main.py", "content": "from fastapi import FastAPI\n\napp = FastAPI()\n"}
      ]
    },
    {
      "name": "job-worker",
      "readme": "Redis support is planned for a future release."
    },
    {
      "name": "price-tracker",
      "dependency_files": [{"path": "requirements.txt", "content": "redis\n"}]
    },
    {
      "name": "order-service",
      "project_files": [
        {"path": "compose.yml", "content": "services:\n  db:\n    image: postgres:17\n"}
      ]
    },
    {
      "name": "report-cli",
      "files": ["report.py", "tests/test_report.py"]
    }
  ],
  "existing_tasks": []
}
```

### Weekly request with job metadata and an existing task

```json
{
  "target_role": "AI Engineer",
  "resume_text": "Built Python APIs and a document retrieval prototype.",
  "job_source": "sample",
  "jobs": [
    {
      "title": "AI Engineer",
      "company": "Example Labs",
      "description": "Build and evaluate RAG applications using Python and PyTorch.",
      "url": "https://example.com/jobs/ai-engineer",
      "location": "Bengaluru",
      "published_date": "2026-12-04",
      "target_role": "AI Engineer"
    }
  ],
  "repos": [],
  "existing_tasks": [
    {
      "title": "Build a retrieval benchmark",
      "skill": "RAG",
      "description": "Measure retrieval quality on ten known questions.",
      "status": "In progress",
      "due_date": "2026-12-01",
      "notion_page_id": "example-page-id",
      "task_id": "example-task-id",
      "target_role": "AI Engineer"
    }
  ]
}
```

### Successful response

| Field | Contents |
| --- | --- |
| `role` | The submitted `target_role`. |
| `plan` | A recommended `skill` and `project`, an optional `reason`, and exactly five `tasks` with a `title` and `description` each. |
| `trends` | A list of `{skill, this_week, last_week, change}` entries covering recognized skills in either snapshot. Counts come from distinct postings. `last_week` comes from the latest earlier snapshot for the same role and source and is zero when the skill has no previous count. A skill can drop to zero, and a zero `change` means unchanged. |
| `task_updates.to_update` | Existing tasks with `title`, `skill`, `description` (nullable), `status`, `due_date`, `notion_page_id`, `target_role`, and `task_id`. Use the page ID for the update. |
| `task_updates.to_create` | New tasks with `title`, `description`, `skill`, `status`, `due_date`, `target_role`, and `task_id`. Use the role and task ID to check whether the page already exists. |

Example HTTP 200 body for the weekly request above (mocked plan and an empty prior trend history).

```json
{
  "role": "AI Engineer",
  "plan": {
    "skill": "RAG evaluation",
    "project": "Compare retrieval strategies on a small question set",
    "reason": "Evaluate retrieval quality against known answers.",
    "tasks": [
      {
        "title": "Build a retrieval benchmark",
        "description": "Collect ten questions with known answers."
      },
      {
        "title": "Add a keyword baseline",
        "description": "Rank chunks by keyword matches."
      },
      {
        "title": "Add vector retrieval",
        "description": "Compare embedding-based results with the baseline."
      },
      {
        "title": "Score the results",
        "description": "Measure recall at five."
      },
      {
        "title": "Document the tradeoffs",
        "description": "Summarize accuracy and latency."
      }
    ]
  },
  "trends": [
    {
      "skill": "python",
      "this_week": 1,
      "last_week": 0,
      "change": 1
    },
    {
      "skill": "pytorch",
      "this_week": 1,
      "last_week": 0,
      "change": 1
    },
    {
      "skill": "rag",
      "this_week": 1,
      "last_week": 0,
      "change": 1
    }
  ],
  "task_updates": {
    "to_update": [
      {
        "title": "Build a retrieval benchmark",
        "skill": "RAG",
        "status": "In progress",
        "due_date": "2026-12-07",
        "notion_page_id": "example-page-id",
        "task_id": "example-task-id",
        "target_role": "AI Engineer",
        "description": "Measure retrieval quality on ten known questions."
      }
    ],
    "to_create": [
      {
        "title": "Add a keyword baseline",
        "description": "Rank chunks by keyword matches.",
        "skill": "RAG evaluation",
        "target_role": "AI Engineer",
        "status": "Not started",
        "task_id": "8cd3f23d-d54d-56fd-82ac-066df9370401",
        "due_date": "2026-12-08"
      },
      {
        "title": "Add vector retrieval",
        "description": "Compare embedding-based results with the baseline.",
        "skill": "RAG evaluation",
        "target_role": "AI Engineer",
        "status": "Not started",
        "task_id": "7625be64-6d8d-5ba9-86c4-fcaaa4f450ec",
        "due_date": "2026-12-09"
      },
      {
        "title": "Score the results",
        "description": "Measure recall at five.",
        "skill": "RAG evaluation",
        "target_role": "AI Engineer",
        "status": "Not started",
        "task_id": "d11f7fcd-0fda-589c-b00e-c435e9689670",
        "due_date": "2026-12-10"
      },
      {
        "title": "Document the tradeoffs",
        "description": "Summarize accuracy and latency.",
        "skill": "RAG evaluation",
        "target_role": "AI Engineer",
        "status": "Not started",
        "task_id": "2a11f40b-9021-5a43-9a29-bb8ac6f9b6f9",
        "due_date": "2026-12-11"
      }
    ]
  }
}
```

Dates in the task instructions are YYYY-MM-DD. The response headers `X-SkillBridge-Week-Start` and `X-SkillBridge-Job-Source` identify the snapshot. The week starts on Sunday in `Asia/Kolkata`. A rerun replaces the one snapshot for the same week, role, and source. Legacy snapshots without a source are treated as `sample`. History writes first take a file lock and then atomically replace the JSON. When no usable jobs remain, `trends` is empty and the current history stays intact. The planner can still use portfolio evidence and the requested role.

The scheduler uses up to five Monday–Friday slots for the same week. It keeps valid due dates for already scheduled unfinished tasks and fills open slots with the remaining unfinished tasks before making new suggestions. Completed tasks keep their status and dates, and a completed task already scheduled this week still occupies its slot. An unfinished record with no page ID can reserve a slot, but it generates no update or replacement page. A creation slot has the same `task_id` across retries. FastAPI does not record Notion write outcomes, so n8n must read fresh existing tasks and look up each creation ID before writing.

Invalid input, including an eleventh repository, returns HTTP 422 before Gemini is called. The Portfolio Auditor receives the full `repos` array as JSON together with the resume and the market analyst's output. Its findings feed the planner as task context. A source file, executable configuration, or test can demonstrate use. A manifest establishes a declared dependency, and a README or descriptive metadata supplies a documentation claim. The API returns the resulting plan.

## Install and run the automated tests

Use Python 3.12 and run these commands from the project directory.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
CREWAI_DISABLE_TELEMETRY=true CREWAI_TRACING_ENABLED=false python -m unittest -v test_crew
python -m unittest discover -s tests -v
```

The first suite runs the real FastAPI route, CrewAI tasks, and Gemini SDK with mocked HTTP responses. The second tests trend tracking and rescheduling. Both run without Gemini credentials or quota.

## Configure Gemini and verify manually

1. Open [Google AI Studio](https://aistudio.google.com/apikey) and use an API key from your project. In your local `.env`, set `GEMINI_API_KEY` to that key and `GEMINI_MODEL` to the exact model ID your project can use for text generation. Use [.env.example](.env.example) as a template. `.env` is gitignored and existing environment variables take precedence. Check availability and tier for your project before choosing a model. [Gemini model catalog](https://ai.google.dev/gemini-api/docs/models)
2. Optionally run `python test_gemini.py`. It sends a short live prompt through the same native CrewAI Gemini provider and prints any returned text. This uses Gemini quota.
3. Start FastAPI and send the bundled sample. The POST uses live Gemini and sends the sample text to Google.

```bash
python -m uvicorn main:app --reload
```

In another terminal:

```bash
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/analyze-gap \
  -H 'Content-Type: application/json' \
  --data-binary @data/sample_request.json
```

Swagger UI at `http://127.0.0.1:8000/docs` also includes the sample request. The health check reports that FastAPI is running. CrewAI retries Gemini 429s and the Google SDK retries 503s at the individual generation call. A persistent limit or outage returns HTTP 429 or 503. Missing local configuration returns 503 with the setting to check. Other Gemini API failures or invalid plans return 502, and an upstream HTTP timeout returns 504. Trend history is written after plan validation succeeds. [CrewAI LLM configuration](https://docs.crewai.com/en/concepts/llms), [Gemini troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting)

## Manual integration steps

1. **n8n**. Create a workflow with Manual Trigger and an HTTP Request node that POSTs the sample JSON to `/analyze-gap`. Use the FastAPI URL reachable from the n8n runtime. The loopback address works when both run on the same host. Allow time for the three Gemini calls and any retries. Check the four response fields and send a failed POST down an error path before enabling a Schedule Trigger. [n8n HTTP Request node](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/)
2. **GitHub**. Collect the selected repositories and combine their evidence into one `repos` array using the API contract above. Reuse that array in each role's request. Store any token needed for private repositories in n8n credentials. [GitHub repository contents API](https://docs.github.com/en/rest/repos/contents)
3. **Jobs**. Choose public employer feeds. For a Greenhouse-hosted board, `GET https://boards-api.greenhouse.io/v1/boards/<board_token>/jobs?content=true` returns published postings and job content. Filter the jobs to the two roles and produce one `jobs` array per role. Map `title` to `title`, convert HTML `content` to plain-text `description`, and map `absolute_url` to `url`. Use the board's employer name for `company` and `location.name` for `location`. Set `published_date` only when the feed supplies the original publication date. Treat `updated_at` as an edit timestamp. Set each job's `target_role` and send `job_source: "live"` in the enclosing request. If a live feed yields no usable descriptions, skip the live analysis and keep the prior snapshot. [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html#list-jobs)
4. **Read Notion tasks**. Use **Database Page → Get Many** on **Learning Tasks#**. Add a **Target Role** property and a text **Task ID** property to distinguish the roles and store stable IDs. Assign older pages to their actual role before filtering. Fetch all pages for that role, including completed ones, and pass the results as one `existing_tasks` array. Map Name → `title`, Description → `description`, Skill → `skill`, Status → `status`, Due Date → `due_date`, Target Role → `target_role`, Task ID → `task_id`, and Notion page ID → `notion_page_id`. Use `[]` when the role has no pages. [n8n Notion node](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.notion/)
5. **Analyze and apply task instructions**. Send one `POST /analyze-gap` per role with its jobs and existing tasks. After HTTP 200, split `to_update` and use **Database Page → Update** with `notion_page_id`. Set the Due Date and, if missing, store the returned Task ID and Target Role. Split `to_create` and look up the pair of Target Role and Task ID before each create. When absent, use **Database Page → Create** and map Name, Description, Skill, Status, Due Date, Target Role, and Task ID from the item. When present, skip creation. Process each role's writes sequentially and let them finish before retrying. Test twice manually with a refreshed task read to verify that the second run uses existing pages. [n8n Notion node](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.notion/)
6. **Record trends**. Enable **Include Response Headers and Status** in the analysis HTTP node if you are recording week keys. Read the trend entries from `body.trends` and the two context headers from `headers`. Store one row per Week Start, Target Role, Job Source, and Skill in a separate Notion trends table. Use that tuple as the lookup key on reruns and set This Week, Last Week, and Change from each trend object. Filter views by role and source. Use the canonical role label consistently in that table. [n8n HTTP Request node](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/)
7. **Schedule**. After you verify the two manual runs, set the workflow timezone to `Asia/Kolkata`. Configure the Schedule Trigger to run every week on Sunday at 08:00. Make each run submit one analysis for each role. Publish the workflow when ready. [n8n Schedule Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/)

## Proof-of-Skill Verification

`POST /verify-skill` evaluates one assigned GitHub Actions CI/CD task. It consumes GitHub evidence collected by the caller. FastAPI validates the request, Python evaluates the CI evidence, and a separate Gemini SDK call reviews the task criteria. The existing three-agent learning planner stays on `/analyze-gap`.

### Synthetic example request

The example uses a fictional repository, commit range, and Actions run. It is also the sample in Swagger and in [data/sample_verification_request.json](data/sample_verification_request.json).

```json
{
  "task_id": "ci-task-01",
  "task_title": "Set up CI for the API",
  "task_description": "Add a workflow that runs the API unit tests on push or pull request.",
  "skill": "CI/CD",
  "repository": "octo-demo/task-api",
  "base_commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "head_commit": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "comparison": {
    "repository": "octo-demo/task-api",
    "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "merge_base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "head_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "status": "ahead",
    "ahead_by": 2,
    "workflow_files_complete": true
  },
  "acceptance_criteria": ["Run the API unit tests on push or pull request."],
  "changed_files": [
    {
      "filename": ".github/workflows/ci.yml",
      "status": "added",
      "content": "name: CI\non: [push, pull_request]\njobs:\n  tests:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - run: python -m unittest discover\n"
    }
  ],
  "workflow_runs": [
    {
      "id": 42,
      "repository": "octo-demo/task-api",
      "head_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "path": ".github/workflows/ci.yml@main",
      "event": "push",
      "status": "completed",
      "conclusion": "success"
    }
  ]
}
```

### Request fields

| Field | Format |
|---|---|
| `task_id` | Required nonblank string. Retain the Notion task's existing ID. |
| `task_title`, `task_description` | Optional nonblank strings or `null`. Send the assigned task's title and description when available. |
| `skill`, `repository` | Required nonblank skill string and an `owner/repo` identifier. |
| `base_commit`, `head_commit` | Required distinct 40-character hexadecimal SHAs. |
| `comparison` | Optional object or `null`. Required for a verified outcome. Contains `repository`, three 40-character SHAs (`base_sha`, `merge_base_sha`, `head_sha`), GitHub's `status` (`ahead`, `behind`, `diverged`, or `identical`), integer `ahead_by`, and optional boolean `workflow_files_complete` (default `false`). |
| `acceptance_criteria` | Required array of 1–15 nonblank strings. Send the original criteria in order. |
| `changed_files` | Required array of up to 60 distinct file paths. Each object requires `filename`. Optional `status` defaults to `modified`. Optional `content` and `patch` are strings or `null`, each limited to 50,000 characters. Use full text from the submitted revision for `content`. |
| `workflow_runs` | Required array of up to 100 records. Each has a unique positive integer `id`, `repository` as `owner/repo`, a 40-character `head_sha`, strings `path`, `event`, and `status`, and a string or `null` `conclusion`. Use an empty array when no run has been collected. |

FastAPI returns HTTP 422 for structurally invalid requests. Missing or mismatched comparison metadata is a valid request with insufficient evidence.

### Synthetic example response

The example below was reproduced locally using the fixture above and a mocked Gemini review.

```json
{
  "task_id": "ci-task-01",
  "skill": "CI/CD",
  "repository": "octo-demo/task-api",
  "status": "verified",
  "checks_passed": 5,
  "total_checks": 5,
  "check_results": [
    {
      "check": "workflow_file",
      "status": "passed",
      "detail": "The matching comparison lists a changed workflow file at the submitted revision."
    },
    {
      "check": "push_or_pull_request",
      "status": "passed",
      "detail": "A workflow declares push or pull_request."
    },
    {
      "check": "automated_tests",
      "status": "passed",
      "detail": "A workflow with the required trigger has a recognized test command."
    },
    {
      "check": "successful_run",
      "status": "passed",
      "detail": "The workflow that configures tests succeeded for the submitted commit."
    },
    {
      "check": "acceptance_criteria",
      "status": "passed",
      "detail": "Every acceptance criterion has a supported assessment with supplied evidence."
    }
  ],
  "ai_feedback": {
    "summary": "The supplied workflow configures API unit tests on push and pull request.",
    "criteria": [
      {
        "criterion_number": 1,
        "status": "supported",
        "explanation": "The YAML declares both events and runs unittest. Run 42 succeeded for the submitted commit.",
        "evidence": [
          "file:.github/workflows/ci.yml",
          "check:automated_tests",
          "run:42"
        ]
      }
    ],
    "potential_problems": [],
    "suggestions": [
      "Collect job-level results if proof of a specific test step is required."
    ],
    "overall_assessment": "The supplied evidence supports the assigned CI task.",
    "requirements_satisfied": [
      "The YAML declares both events and runs unittest. Run 42 succeeded for the submitted commit."
    ],
    "missing_requirements": []
  },
  "review_message": null,
  "evidence_urls": [
    "https://github.com/octo-demo/task-api/compare/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "https://github.com/octo-demo/task-api/blob/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/.github/workflows/ci.yml",
    "https://github.com/octo-demo/task-api/actions/runs/42"
  ]
}
```

### How verification works

1. **Workflow file and commit range.** Match the supplied comparison to the task's repo, baseline, and head. Require the baseline to equal the merge base and the head to be ahead by at least one commit. Then check for a changed `.yml` or `.yaml` file under `.github/workflows/`. A complete comparison that shows no such file fails the check. If the range or file coverage is uncertain, the check stays unknown. A comparison URL is emitted only when the range matches.
2. **Triggers and automated tests.** Parse the workflow YAML and look for `push` or `pull_request`, then a recognizable test command such as `pytest` or `python -m unittest` in that workflow. A complete addition patch can supply a new workflow's text. A partial modified patch generally needs the full file at the head SHA. Conditional, indirect, and reusable test configurations may require review. README prose and commit messages do not establish implementation.
3. **Run evidence.** Match GitHub's run record by repository, workflow path, event, and exact head SHA. A completed success for the workflow that configures tests passes the run check. A matching terminal failure such as `failure` or `timed_out` fails it when there is no matching success or unresolved attempt. Pending, unrelated, or absent runs are inconclusive. The run record establishes workflow-level success. A specific job or step outcome requires job-level evidence.
4. **Acceptance criteria.** Send the assigned description, numbered criteria, file list, limited code and patch excerpts, objective results, and applicable Actions records to Gemini. Gemini returns one assessment per criterion with an explanation and evidence IDs. Python checks coverage and citations, rejecting unsupported references and citations to failed checks used as positive proof. An unresolved criterion stays unknown unless an objective failure confirms an unmet condition. The review also reports implementation problems and suggestions.
5. **Return the decision.** All five checks must pass for `verified`. A conclusive mandatory failure yields `not_verified`. Incomplete evidence or an unavailable or invalid Gemini review yields `needs_review` when no mandatory check has failed. The response keeps the objective checks and includes a safe `review_message` with `ai_feedback: null` when Gemini is unavailable. The direct call makes one attempt. Other skills return `needs_review` without asking Gemini to verify them.

Python treats the caller's GitHub evidence as its input and checks its internal consistency. It makes no GitHub or Notion requests and executes no repository code. Free-text criteria use an evidence-backed Gemini assessment. The verifier checks the completeness and references of that assessment.

### Run locally

```bash
python3 -m pip install -r requirements.txt
CREWAI_DISABLE_TELEMETRY=true CREWAI_TRACING_ENABLED=false python3 -m unittest test_crew
python3 -m unittest discover -s tests -v
python3 -m uvicorn main:app --reload
```

In another terminal:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/verify-skill \
  -H 'Content-Type: application/json' \
  --data-binary @data/sample_verification_request.json | python3 -m json.tool
```

The tests mock Gemini, including an SDK HTTP-transport test. The example POST uses live Gemini if your existing local configuration is valid, even though the GitHub evidence is synthetic. For a quota-free demo, run `python3 -m unittest discover -s tests -p 'test_skill_verifier.py' -v`. In Swagger at `http://127.0.0.1:8000/docs`, expand **POST /verify-skill** and select the synthetic example.

### Manual n8n setup

Use a manual run with one existing Notion task page first. Create these nodes yourself in the order below.

| Node | Settings and data mapping |
|---|---|
| **1. Manual Trigger** | Start a one-task verification on demand. |
| **2. Edit Fields — Select assignment** | Set `notion_page_id` to the existing Notion task page ID. |
| **3. Notion — Read assignment** | **Database Page → Get** by page ID. Read **Task ID**, **Name**, **Description**, **Skill**, **Repository**, **Baseline Commit SHA**, **Submitted Commit SHA**, and **Acceptance Criteria**. Keep the original Notion page ID separately. |
| **4. Code — Normalize assignment** | Map the fields to `task_id`, `task_title`, `task_description`, `skill`, `repository`, `base_commit`, `head_commit`, and `acceptance_criteria`. Split the criteria on line breaks, trim, and remove blank lines. Split `owner/repo` for the GitHub requests. Stop if required task data is missing. |
| **5. HTTP Request — Compare commits** | `GET https://api.github.com/repos/{owner}/{repo}/compare/{base}...{head}` with `Accept: application/vnd.github+json`. Map the repository from the successful request path, `base_commit.sha` to `comparison.base_sha`, `merge_base_commit.sha` to `comparison.merge_base_sha`, and the final `commits[].sha` in the full comparison to `comparison.head_sha`. Copy `status` and `ahead_by`. Keep `files[].filename`, `status`, and `patch`. If there is no successful comparison, leave `comparison` null. |
| **6. Code — Select evidence files** | Keep all changed workflow records and relevant test or project files within the 60-file limit. Preserve removed workflow paths with status `removed`. Set `workflow_files_complete` only when the comparison file list is complete and all workflow entries were retained. GitHub returns changed files on the first comparison page, capped at 300. If the list hits that cap or coverage is uncertain, use `false`. Use the last commit page for the final SHA when paginating commits. |
| **7. IF → Split Out → HTTP Request — Read files at head** | If there are files to fetch, split nonremoved relevant files into items. For each path use `GET https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={head}`. Keep the path, change status, and patch. With `Accept: application/vnd.github.raw+json`, store the raw text as `content`. With JSON, decode base64 `content`. If a file fetch fails, leave `content` absent and retain the available patch. Bypass the fetch branch when there are no eligible files. |
| **8. Code — Collect file evidence** | Recombine the file responses by repository-relative path with the original file records, including removed files. Output one task item with one `changed_files` array. Connect the bypass from step 7 to step 9 with the original file list. |
| **9. HTTP Request — Read Actions runs** | `GET https://api.github.com/repos/{owner}/{repo}/actions/runs?head_sha={head}`. Read `workflow_runs[]`, follow pagination when needed, and keep matching workflow paths. Map `repository.full_name` to `repository`. Copy `id`, `head_sha`, `path`, `event`, `status`, and `conclusion` from each run record. Preserve the record's own SHA. Use `[]` if no runs were returned. |
| **10. Code — Build verification request** | Assemble the task fields from step 4, comparison from step 5, files from steps 6–8, and runs from step 9 into one JSON item. Keep `notion_page_id` in workflow context. |
| **11. HTTP Request — Verify skill** | Set **POST**, URL `http://127.0.0.1:8000/verify-skill` for local n8n, **Send Body → JSON → Using JSON**, and use the item as the JSON body. Treat HTTP 422 as a mapping error. For HTTP 200 read the response's `status`, `check_results`, and review fields. |
| **12. Notion — Re-read task → IF — Confirm submission** | Read the original page ID again. Continue only if its **Task ID** matches the response and its **Submitted Commit SHA** still matches the request. This prevents writing an old result after a new submission. |
| **13. Notion — Update task** | **Database Page → Update** the original page ID with the result mapping below. |

[GitHub comparison](https://docs.github.com/en/rest/commits/commits#compare-two-commits) · [GitHub file contents](https://docs.github.com/en/rest/repos/contents#get-repository-content) · [GitHub Actions runs](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository) · [n8n HTTP Request](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/) · [n8n Notion](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.notion/)

### Notion result mapping

| Notion property | Type | Value from FastAPI |
|---|---|---|
| **Verification Status** | Select | `status` with options `verified`, `needs_review`, and `not_verified`. |
| **Verification Feedback** | Text | Combine the lines from `check_results`, the Gemini summary and unresolved criteria when present, and `review_message` when present. |
| **Evidence URL** | URL | Choose a matching Actions run URL from `evidence_urls` when present, otherwise the comparison or workflow link. Put additional URLs in the feedback. |
| **Checks Passed** | Number | `checks_passed`. |
| **Total Checks** | Number | `total_checks`. |

Test a successful submission, a pending or unrelated run, and an invalid request before automating the trigger. Confirm the result updates the original task, and a changed submitted SHA prevents the old result from writing.

### Interview questions and answers

- **What is the end-to-end flow?** GitHub supplies comparison, file contents, and run evidence. n8n reads the assigned task from Notion and assembles one request. FastAPI validates it, Python evaluates objective evidence, and Gemini reviews the original criteria. n8n writes the decision to the same Notion task.
- **Why two SHAs?** The base freezes the task's starting state and the head freezes the submission. A range can include several commits. Using the exact head for file contents and CI run matching avoids accidentally reviewing a newer branch version.
- **Why three GitHub API calls?** The compare call gives the changed paths and range. The contents call gives full text when a patch is partial. The runs call gives execution results. Each answers a different question.
- **Why parse YAML and check a run as separate steps?** YAML shows how CI is configured. The Actions result shows what happened for that commit. The verifier matches both to the same workflow.
- **Why involve Gemini?** Python handles reproducible checks. Gemini interprets the task's free-text criteria and explains which evidence supports them. Python validates the review schema and citations and prevents a positive review from overriding an objective failure.
- **How does it handle failures?** Pydantic returns HTTP 422 for malformed requests. Missing or ambiguous evidence yields `needs_review`. A confirmed mandatory failure yields `not_verified`. A Gemini error leaves the objective results intact and returns a review message.
