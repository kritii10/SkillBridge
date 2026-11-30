# Personalized Upskilling & Job-Gap Bridge Agent

`POST /analyze-gap` takes a target role, resume, job descriptions, repository evidence, and any existing learning tasks. It returns `role`, `plan`, `trends`, and `task_updates`. The sample request uses fictional backend job listings and portfolio evidence.

## Multi-repository API contract

Send one JSON object to `POST /analyze-gap` with `Content-Type: application/json`. The generated request schema is under `components.schemas.AnalysisRequest` in `GET /openapi.json` and is also available in Swagger UI at `/docs`.

| Field | Required | JSON type and default |
| --- | --- | --- |
| `target_role` | Yes | String |
| `resume_text` | Yes | String |
| `jobs` | Yes | Array of objects with required string fields `title` and `description` |
| `repos` | No | Array of up to 10 repository objects. Defaults to `[]`. |
| `existing_tasks` | No | Array of objects with required string fields `title` and `skill`. Optional `status` is a string that defaults to `"Not started"`. Optional `due_date` and `notion_page_id` are strings or `null` and default to `null`. The array defaults to `[]`. |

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

### Successful response

| Field | Contents |
| --- | --- |
| `role` | The submitted `target_role`. |
| `plan` | A recommended `skill` and `project`, an optional `reason`, and exactly five `tasks` with a `title` and `description` each. |
| `trends` | A list of `{skill, this_week, last_week, change}` entries for recognized skills mentioned in the current postings. Counts are based on job descriptions. `last_week` comes from the latest earlier snapshot for the same role, or zero when the skill has no previous count. |
| `task_updates.to_update` | Unfinished existing tasks carried forward with reassigned due dates and their supplied Notion page IDs. |
| `task_updates.to_create` | New tasks for the remaining slots, with `title`, `description`, `skill`, `status`, and `due_date`. The two scheduling arrays contain at most five tasks combined. |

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
2. **GitHub**. Before the FastAPI POST, collect the selected repositories and combine their evidence into one `repos` array using the API contract above. Store any token needed for private repositories in n8n credentials. [GitHub repository contents API](https://docs.github.com/en/rest/repos/contents)
3. **Notion**. Create a task database with Name, Skill, Status, Due Date, and Description. Grant your Notion integration access and add its credentials to n8n. Before the POST, read the learner's existing tasks and map Name, Skill, Status, Due Date, and page ID to `title`, `skill`, `status`, `due_date`, and `notion_page_id`. After a successful POST, update the due date of each `task_updates.to_update` page by ID and create a page for each `task_updates.to_create` entry. Run the workflow twice manually and confirm it carries unfinished pages forward without duplicates. [n8n Notion node](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.notion/)

## Interview explanation

FastAPI validates the request with Pydantic, then its synchronous handler passes a Python dictionary to `run_analysis(data)`. CrewAI runs three agents in sequence. The market analyst reads the jobs, the portfolio auditor uses the market analysis and the resume and repo evidence, and the project planner uses both outputs to propose one project and five tasks. Python validates the final JSON before updating trends or building a schedule. Trend counts come from keyword matches stored in JSON, and rescheduling uses task status and existing Notion page IDs. The handler packages these results into one HTTP response.
