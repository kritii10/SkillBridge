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

`POST /verify-skill` reviews a submitted GitHub-backed coding task against the acceptance criteria recorded in Notion. The same reviewer handles any skill label. It uses your configured Gemini model for one structured review when the commit comparison matches and citable evidence is available.

### Run a review

Fill in **Repository**, **Baseline Commit SHA**, **Submitted Commit SHA**, and **Acceptance Criteria** on the Notion task. Put one criterion per line. In **SkillBridge Proof of Skill**, select that page in **Select Notion assignment** and run the manual trigger. The **include_actions_evidence** field controls whether the workflow fetches GitHub Actions runs. Turn it off for a source-only review.

The workflow collects up to 24 relevant changed text files, prioritizing task-related paths. It keeps patches and requests full text at the exact submitted SHA where available. GitHub run records are additional evidence. A coding task can be verified with `workflow_runs: []`. n8n re-reads the original Notion page and checks the task ID, repository, and both SHAs before writing the result. [GitHub compare API](https://docs.github.com/en/rest/commits/commits#compare-two-commits) · [GitHub contents API](https://docs.github.com/en/rest/repos/contents#get-repository-content) · [GitHub workflow runs API](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository)

### Request and response

The [synthetic RouteWise rate-limiter request](data/sample_verification_request.json) is also available in Swagger. It contains two implementation criteria and no CI run evidence.

| Field | Format |
|---|---|
| `task_id`, `skill`, `repository` | Required strings. Use the original Task ID and a GitHub `owner/repo` identifier. |
| `task_title`, `task_description` | Optional strings or `null`. |
| `base_commit`, `head_commit` | Two distinct 40-character hexadecimal SHAs. |
| `comparison` | GitHub comparison summary. Include `repository`, `base_sha`, `merge_base_sha`, `head_sha`, `status`, `ahead_by`, and optionally `files_complete`. A missing or mismatched comparison produces `needs_review`. |
| `acceptance_criteria` | Required ordered array of 1–15 nonblank strings. |
| `changed_files` | Required array of up to 60 distinct paths. Each record has `filename` and can include `status`, full `content`, and GitHub `patch`. Content and patch are each limited to 50,000 characters. |
| `workflow_runs` | Optional array, default `[]`. Each record has a unique positive integer `id`, `repository`, `head_sha`, `path`, `event`, `status`, and a string or null `conclusion`. Only runs for the submitted repository and SHA are sent to the reviewer. |

The response retains `task_id`, `skill`, `repository`, `status`, `checks_passed`, `total_checks`, `check_results`, `ai_feedback`, `review_message`, and `evidence_urls`. Each criterion produces one `check_results` entry. Gemini gives each criterion a status, explanation, evidence IDs, and an execution-claim field. Python validates that Gemini reviewed every criterion exactly once and cited supplied evidence for each supported or unmet claim.

| Final status | Meaning |
|---|---|
| `verified` | Every criterion is supported. |
| `not_verified` | At least one criterion is unmet and cites supplied evidence. |
| `needs_review` | Evidence or review is missing, malformed, or inconclusive, and there is no validated unmet criterion. |

A test file can show what a test checks. Claiming that a test passed requires matching execution evidence. A workflow-level GitHub run reports the workflow's outcome. Proving a named test or job passed requires evidence at that level. The backend interprets evidence as data and never runs repository code. Provider errors and invalid citations return `needs_review` with a `review_message`. Structurally invalid API requests return HTTP 422.

n8n writes **Verification Status**, **Verification Feedback**, **Evidence URL**, **Checks Passed**, and **Total Checks** to the original Notion page.

### Local verification

```bash
python3 -m unittest discover -s tests -v
python3 -m uvicorn main:app --reload
```

The test suite mocks Gemini. To review the synthetic evidence with your configured live model, send the example from a second terminal. This uses Gemini quota.

```bash
curl -fsS http://127.0.0.1:8000/verify-skill \
  -H 'Content-Type: application/json' \
  --data-binary @data/sample_verification_request.json | python3 -m json.tool
```
