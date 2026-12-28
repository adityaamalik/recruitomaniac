# Recruitomaniac API

The backend for Recruitomaniac, built with [FastAPI](https://fastapi.tiangolo.com/).

## Requirements

[uv](https://docs.astral.sh/uv/), which manages Python and the packages for this project.

## Run the server

From inside the `recruitomaniac-api` folder:

```bash
cp -n .env.example .env      # create your settings file (first time only), then fill it in
uv sync                      # install the packages (first time, and after packages change)
uv run alembic upgrade head  # create or update the database tables
uv run playwright install chromium --only-shell  # install the validation browser
uv run fastapi dev           # start the server (it finds app/main.py by itself)
```

Then open:

- http://127.0.0.1:8000 shows the welcome message
- http://127.0.0.1:8000/docs shows the interactive API docs, generated automatically

The server restarts by itself when you save a file. Press `Ctrl + C` to stop it.

`DATABASE_URL` and `SECRET_KEY` must be set in `.env`, or the server stops with `Field required`.

## Validate professional claims

After a successful match the background workers check public links and then research professional evidence. On the candidate page, open **Professional evidence**. For an older matched application, select **Validate claims**. A new search can use Tavily quota. Link checks, evidence and hiring decisions remain separate.

- Use fictional CVs for the demo. Local mode uses Ollama for inference. Public websites still receive requests, and Tavily may receive professional terms and the candidate's name. Hosted inference sends the CV text, profile, job and observations to Gemini. The worker uses the existing company model budget. Search quota is separate.
- Run the migration before starting this version. Set up Chromium on the worker host, including its OS dependencies. If Chromium is unavailable, the agent can still choose the text reader. The browser only sees a bounded snapshot with JavaScript and network access disabled. Login walls, script-only sites, aliases and unlisted work may leave evidence inconclusive.
- The graph allows up to 30 actions per investigation and stops early on completion or repeated errors. Tavily has a separate hard limit of 10 search requests per stored CV, including retries. The worker reserves a slot before each request, including requests that time out. Legacy reports can only count search attempts in their last saved action list. Uploading another copy creates a new application with a separate counter. A worker interruption leaves the report eligible to be marked failed after a 30-minute lease. Retry from candidate details. Review attribution and sources yourself. Matching names and verbatim text alone cannot establish identity or authorship.

The investigation plan lists exact CV phrases. Source activity shows destination domains, target IDs and tool outcomes. The agent can use search titles and excerpts to select pages, but citations require a direct read. Source text stays in memory during the investigation. The saved report contains selected quotes, source URLs and any linked profile used for attribution.

The evidence tests in `tests/test_evidence.py` cover fictional professional scenarios and lookalike accounts with deterministic fixtures. Run `uv run pytest tests/test_evidence.py tests/test_claim_agent.py tests/test_validation_web.py` for focused checks. No external API key is required for these tests. Run `uv run python -m evaluations.run_validation` to exercise local Qwen on three fictional CVs with fixed web pages, including a different author with a similar claim. The smoke check measures whether a citation was returned when expected. Review evidence quality separately.

The agent ranks professional claims by ID, reads priority links, and uses a separate inventory of passages for reporting. Words shared only by a URL, a name or an unrelated technology stack are weak evidence. The relevance filter is conservative and may miss paraphrases. Self-published work can show a project exists without proving sole authorship or business outcomes. Review private details directly with the applicant. If a hosted worker and a development worker share a database, either can claim a link health task. Run both at the same revision or use isolated demo databases for consistent results.

## Logins

Recruiters log in with their **work email** and a code, without passwords. Their company comes from the email's domain: the first person from `acme.de` creates the company "Acme", and everyone after them with an `@acme.de` email joins it.

1. `POST /auth/send-code` with `{"email": "jane@acme.de"}` checks that it's a work email. Personal addresses, such as Gmail, are refused (see `PERSONAL_EMAIL_DOMAINS` in [`app/accounts.py`](app/accounts.py)).
2. `POST /auth/login` with `{"email": "jane@acme.de", "code": "0000"}` creates the user and company the first time, and returns a login token.

**Demo:** no email is sent yet. The code is always `DEMO_LOGIN_CODE` (default `0000`).

The token lasts 30 days. The web app sends it with each request:

```
Authorization: Bearer <token>
```

[`app/security.py`](app/security.py) makes the tokens and checks them, using `SECRET_KEY`.
To require a login:

- **For one route**, add a `user` parameter:
  ```python
  def my_route(user: Annotated[CurrentUser, Depends(get_current_user)]):
  ```
- **For every route in a file**, add `dependencies=[Depends(get_current_user)]` to its `APIRouter(...)`.

To try a protected route on the `/docs` page, call `POST /auth/login` and copy the `token` from the answer. Then click **Authorize** and paste it in.

## AI (Ollama or Gemini)

The API uses Ollama in local mode and Gemini in hosted mode. The same environment selects the provider for job descriptions, candidate profiles and matching.

- **Local models, through [Ollama](https://ollama.com)**: free, and nothing leaves the computer. The process making the call connects to `OLLAMA_URL`, which defaults to the local machine. Use a private connection if the model runs on another host.
- **Google's [Gemini](https://aistudio.google.com/)**, through the `google-genai` package: paid per token. Put your key in `.env` as `GEMINI_API_KEY`. Only the API ever sees it, never the web app.

To use a local model, install Ollama, download a model and make sure Ollama is running:

```bash
ollama pull qwen3.5   # about 8 GB, once
ollama list           # the models you have
```

`GET /ai/models` lists installed text models in local mode. Hosted mode offers the configured Gemini model. `DEFAULT_AI_MODEL` selects a default within the environment's available models.

```json
{
  "models": [
    { "id": "ollama/qwen3.5:latest", "provider": "ollama", "name": "qwen3.5:latest", "local": true },
    { "id": "gemini/gemini-3.5-flash-lite", "provider": "gemini", "name": "gemini-3.5-flash-lite", "local": false }
  ],
  "default": "ollama/qwen3.5:latest"
}
```

`POST /recruiter/job-descriptions/generate` turns a short brief into a full job description, with the model the recruiter picked (or the default, without `model`):

```json
{ "brief": "Senior React developer in Berlin, 5+ years, small fintech team", "model": "ollama/qwen3.5:latest" }
```

It answers with `{"ai_call_id": "...", "description": {...}}`. The description always has the same fields, defined by `JobDescription` in [`app/ai/job_description.py`](app/ai/job_description.py).
The model is given that class as its response schema, so it always replies in that shape.
When the brief doesn't say something, such as the salary, the model estimates it and lists it in `estimated_fields`, so the recruiter knows what to check.
A model that isn't available returns **422**. No model at all returns **503**.

With Qwen 3.5 on a Mac, a job description takes about 7 to 15 seconds (a few more the first time, while Ollama loads the model). Local models don't "think" before answering here: it made Qwen 3.5 five times slower without a better result.

The tests never call the real Gemini or your Ollama: they use fake ones (see `tests/helpers.py`).

### Requirements agent

Open **New job** on the recruiter dashboard to draft a JD. For an ambiguous brief, the recruiter can answer any subset of the questions or select **Skip and draft**. To try the same flow in the API docs, use the authenticated `POST /recruiter/requirements/draft` endpoint and send the original brief on each call.

| Request | Result |
|---|---|
| `{"brief": "..."}` | Returns `status: "draft"` with the JD, or `status: "needs_clarification"` with one to three questions. |
| `{"brief": "...", "answers": [{"question": "...", "answer": "..."}]}` | Drafts using the supplied answers. Send only the questions the recruiter answered. |
| `{"brief": "...", "answers": []}` | Skips clarification and drafts from the original brief. |

A draft includes `description` and the generation's `ai_call_id` for the existing save flow. The agent uses `LOCAL_AI_MODEL` in local mode and `GEMINI_MODEL` in hosted mode. Each HTTP request has its own AI usage operation. Clients hold the brief and questions between requests.

### The AI harness

Every AI feature calls a model through `ask_ai()` in [`app/ai/client.py`](app/ai/client.py), never directly. Each provider has a small file in [`app/ai/providers/`](app/ai/providers/) (`gemini.py`, `ollama.py`) with the same `ask()` function, so the harness treats them the same way. It:

- **Retries temporary problems**, such as the model being overloaded (429, 5xx), timeouts or lost connections. It waits 1s, then 2s, 4s... Mistakes in our own request, such as a wrong key or a model that isn't installed, aren't retried.
- **Tries a fallback model** after Gemini's last attempt, if `GEMINI_FALLBACK_MODEL` is set. Local models have no fallback, so a local call never turns into a paid one.
- **Checks the answer** against the feature's format. An answer in the wrong format isn't retried, because the same request would likely give the same answer.
- **Limits each answer's length** with `max_output_tokens`, so one call can't cost more than a set amount.
- **Saves every attempt** in the `ai_calls` table: company, feature, provider (`ollama` or `gemini`), model, prompt version, attempt number, success or the error, tokens, cost and duration.

`ai_calls` never stores what was sent or answered, only facts about the call. Briefs and CVs can contain personal data.

AI errors become **503** in every route (422 for a model that isn't available), with a message the web app shows (see `ai_error` in `app/main.py`).

**Prompts** are files in [`app/ai/prompts/`](app/ai/prompts/), named `<name>.v<version>.md`. To change a prompt, add the next version and point the feature to it, instead of editing the old file. Each AI call records its prompt version, and each saved job is linked to the call that wrote it (`jobs.ai_call_id`).

**Costs** of Gemini calls are worked out from the token counts and the prices in `AI_PRICES` (US dollars per 1 million tokens). Prices change, so check [Google's pricing page](https://ai.google.dev/pricing). A model without a price still works, but its calls are saved without a cost. Local calls are saved with a cost of 0, and still with their tokens and duration, to compare models.

To see what the AI has cost so far, run this in the Supabase SQL editor:

```sql
SELECT feature, provider, model, count(*) AS calls, sum(cost_usd) AS cost_usd,
       avg(duration_ms) AS avg_ms
FROM ai_calls GROUP BY feature, provider, model;
```

| Setting                 | Default                 | What it does                                  |
| ----------------------- | ----------------------- | --------------------------------------------- |
| `OLLAMA_URL`            | `http://localhost:11434` | Where Ollama answers                         |
| `DEFAULT_AI_MODEL`      | the first local model   | The model selected first, such as `ollama/qwen3.5:latest` |
| `GEMINI_MODEL`          | `gemini-3.5-flash-lite` | The Gemini model offered                      |
| `GEMINI_FALLBACK_MODEL` | none                    | The model to try when Gemini's main one fails |
| `AI_MAX_ATTEMPTS`       | `2`                     | Tries per model for temporary problems        |
| `AI_RETRY_WAIT_SECONDS` | `1`                     | The first wait before retrying. It doubles    |
| `AI_PRICES`             | the default model       | Prices, as JSON (see `.env.example`)          |

## Jobs

Generating a job description doesn't save it. These routes do:

| Route                        | What it does                                                   |
| ---------------------------- | -------------------------------------------------------------- |
| `POST /recruiter/jobs`       | Saves `{"brief", "description", "ai_call_id"}` as a draft      |
| `GET /recruiter/jobs`        | Lists the company's jobs, newest first                         |
| `GET /recruiter/jobs/{id}`   | Returns one job. Another company's job returns 404             |
| `PATCH /recruiter/jobs/{id}` | Saves an edited `description`. Send back the job's `updated_at` |
| `PATCH /recruiter/jobs/{id}/status` | Sets `{"status": "ready"}` or `{"status": "draft"}`     |

Jobs belong to a company, so everyone with the same email domain sees the same jobs.
The description is stored as JSONB in the `jobs` table, in the `JobDescription` format.

When saving an edit, the API compares `updated_at` with the saved job. If a colleague saved in between, it returns **409** instead of overwriting their changes.
A detail stays marked as an AI estimate only until the recruiter changes it or confirms it.

## Recruiter CV uploads

Set `SUPABASE_URL` to the project URL for the API's database and `SUPABASE_SECRET_KEY` to a server-side `sb_secret_` key in the API's `.env`. The first upload creates the private `recruitomaniac-cvs` bucket with a PDF MIME restriction and a 5 MB limit. Each batch checks that the bucket is private. Keep access to this bucket restricted to the backend when configuring Storage policies. [Supabase bucket documentation](https://supabase.com/docs/guides/storage/buckets/creating-buckets)

Send a signed-in recruiter's bearer token to `POST /recruiter/jobs/{job_id}/candidates` with one multipart `files` field per PDF. Use made-up CVs with the demo login. The API validates the whole batch and accepts up to 5,242,880 bytes per file. A successful response (`201`) lists each candidate's ID, original filename, status, and creation time in upload order. A different company's job returns `404`, an oversized file returns `413`, and an invalid PDF returns `422`.

Use `GET /recruiter/jobs/{job_id}/candidates` to list the company's recruiter uploads for this job, newest first. Public applications appear under their opening. Both lists use the same private CV viewer.

Before applying, a candidate can preview a text PDF of up to 5 MB with `POST /openings/{opening_id}/application-preview` (multipart field `cv`). The API returns editable contact and selected question suggestions extracted in memory. Previewing requires an open job and creates no applicant, upload, or processing job. The candidate supplies missing required fields and confirms the existing application submission. A selected portfolio question accepts a blank or omitted answer.

Recruiters can read the stored PDF's text on demand with `GET /recruiter/candidates/{candidate_id}/cv/text` and their bearer token. Use the candidate ID returned by a recruiter upload or the `candidate_id` from an opening's application list. The API returns `{"pages": ["Page one", "", "Page three"]}` in PDF order. Empty entries preserve the page numbers of image-only or blank pages. An unreadable PDF (including an entirely image-only document) returns `422`. Storage failures return `503`. The API processes the bytes in memory and marks the response private and non-cacheable.

## Candidate profile worker

Uploads from recruiters and public applicants automatically queue a profile read in PostgreSQL. The worker reads the private CV, sends its embedded text to `qwen3.5:latest` through Ollama, verifies the proposed profile, and saves the result. A missing text layer or a persistent read error leaves the application and its PDF available for review.

### Run locally or deploy

1. From the release checkout in `recruitomaniac-api`, run `uv sync --locked` and `uv run alembic upgrade head` against the intended database **before the API deploys**. The additive migration `c38fa206bde1` also queues existing CVs. On Render, a configured pre-deploy migration can perform this step.
2. On the machine running Ollama, install the model with `ollama pull qwen3.5:latest`. The process below needs private access to that Ollama service and the demo project's database and bucket.
3. Start a separate long-running process with `uv run --no-sync python -m app.profile_worker` from the API directory. Reuse the API's `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, and required `SECRET_KEY` configuration. Set `OLLAMA_URL` if Ollama is on another host. The simplest demo setup runs the worker alongside Ollama on your machine, with Render serving HTTP. An always-on worker needs an always-on host with model access.
4. Open **Candidate profile** beside a fictional applicant or recruiter upload. Refresh a pending read to see its result. If it failed, the panel shows the reason and offers **Retry CV reading**. Stopping the worker leaves queued work pending. Multiple workers can share the database. After a crash, an unfinished claim becomes available within one hour.

The company-private API exposes `GET /recruiter/candidates/{id}/profile` and `POST /recruiter/candidates/{id}/profile/retry`. A completed read records the validated JSONB profile and the successful AI call ID for prompt/model provenance. A retry of a pending or completed read returns its current state. Reading status is independent of the hiring decision.

### Evaluate the model

With development dependencies installed and Ollama running, execute `uv run python -m evaluations.run_profiles` from the API directory. The runner generates fictional PDFs from two known JSON profiles, scores extraction separately from model output, and records the AI client's normal usage measurements in memory. It uses no candidate rows or private bucket. [Dataset](evaluations/profiles.json) · [Measured results and limits](evaluations/RESULTS.md)

## Database

The API stores its data in PostgreSQL, hosted by Supabase. It uses:

- [SQLAlchemy](https://docs.sqlalchemy.org/) to read and write rows from Python
- [Alembic](https://alembic.sqlalchemy.org/) to create and change tables, using files called migrations

**Use the database in a route.** Add a `db: DbSession` parameter (from `app/database.py`). Call `db.commit()` to save your changes.

**Change a table:**

1. Edit the classes in `app/models.py`.
2. Create a migration. Alembic compares the models with the database and writes the changes into a new file in `migrations/versions/`:
   ```bash
   uv run alembic revision --autogenerate -m "add website to companies"
   ```
3. Read the new file. Alembic can miss some changes, such as renamed columns.
4. **For a new table**, add `op.execute("ALTER TABLE <name> ENABLE ROW LEVEL SECURITY")` to `upgrade()`. Without it, anyone with your Supabase project's public key could read the table through Supabase's Data API. A test fails if you forget.
5. Apply it with `uv run alembic upgrade head`.

To undo the last migration: `uv run alembic downgrade -1`.

## Check your code

Run these before opening a pull request. CI runs the same ones on GitHub.

```bash
uv run ruff check .      # find likely mistakes
uv run ruff format .     # tidy the formatting
uv run pytest            # run the tests
```

The database tests are skipped unless you set `TEST_DATABASE_URL` to an empty, throwaway PostgreSQL database, because they delete its tables.
**Never** point it at your Supabase database. CI always runs them with its own database.

```bash
TEST_DATABASE_URL=postgresql://postgres@localhost:5432/recruitomaniac_test uv run pytest
```

## Files

| File                  | What it is for                                                  |
| --------------------- | --------------------------------------------------------------- |
| `app/main.py`         | Creates the server, allows the web app (CORS), adds the routes  |
| `app/config.py`       | Reads settings from `.env`                                      |
| `app/security.py`     | Makes login tokens and checks the one sent with each request    |
| `app/accounts.py`     | Work emails only, and finding or creating users and companies   |
| `app/database.py`     | Connects to PostgreSQL and gives routes a session (`DbSession`) |
| `app/models.py`       | The database tables, as Python classes                          |
| `app/ai/client.py`    | The AI harness: every AI call goes through it                   |
| `app/ai/providers/`   | Calling Gemini and Ollama, the same way for both                |
| `app/ai/prompts/`     | The prompts, one file per version                               |
| `app/ai/`             | The AI features, such as writing job descriptions               |
| `migrations/`         | Alembic's setup (`env.py`) and the migrations (`versions/`)     |
| `alembic.ini`         | Alembic's settings                                              |
| `app/routes/`         | One file per group of routes, such as `auth.py`                 |
| `tests/`              | Automatic tests, run with pytest                                |
| `tests/conftest.py`   | Shared test setup, such as the test database and test tokens    |
| `tests/helpers.py`    | Logging in, and the fake Gemini and Ollama that tests use       |
| `.env.example`        | The settings the API needs. Copy it to `.env`                   |
| `pyproject.toml`      | Project details and the packages it needs                       |
| `uv.lock`             | Exact package versions. uv updates it, so don't edit it         |
| `.python-version`     | The Python version uv uses                                      |
| `.gitignore`          | Files that git should not save                                  |

## Add a package

```bash
uv add package-name
```

## Add a new group of routes

1. Create `app/routes/<name>.py` with `router = APIRouter(prefix="/<name>", tags=["<name>"])`.
2. Add routes to it with `@router.get(...)`, `@router.post(...)` and so on.
3. In `app/main.py`, import it and add `app.include_router(<name>.router)`.

### Candidate matching

Apply Alembic revision `7845bd17fc23` before updating the API and profile worker. The API starts a consumer for both queues. Local mode uses Qwen for profiling and matching. Hosted mode uses the configured Gemini model for both stages. Matching sends the full stored candidate profile (including contact information) and job description to the selected provider. Matching enables model thinking. The model estimates overall fit and explains the score. Python checks the score range, required and optional findings, and quote presence in professional profile fields. A verified quote can still be misinterpreted. Recruiters make the hiring decision. Older reports can be refreshed with **Check again** using the stored profile. Only fresh CV reads extract the new projects, certifications and accomplishments fields.

Open **Candidate profile → Job match** to inspect the last result. **Check again** queues an updated comparison after a JD edit or a failed attempt. Public applications retain their opening's published description. Stable job instructions appear before candidate evidence so eligible repeated job prefixes can benefit from Gemini's implicit caching. Short jobs may fall below the provider threshold. [Gemini context caching](https://ai.google.dev/gemini-api/docs/caching)

Run `uv run python -m evaluations.run_matching` from the API directory to evaluate the configured processing model with a local Qwen judge using only fictional examples. The runner compares candidate order within each role, checks support for individual claims, and calibrates the judge against independently labeled assertions.

### Candidate retention

`CANDIDATE_RETENTION_DAYS` defaults to 180 days from the recruiter's rejection decision. Changing the decision to new or shortlisted clears the deletion date. Choose the interval appropriate for the deployment. Germany's federal data protection commissioner recommended a maximum six-month period in a recruitment audit. [BfDI inspection report, page 3](https://www.bfdi.bund.de/SharedDocs/Downloads/DE/DokumenteBfDI/Kontrollberichte/Allgemeine-Verwaltung/Kontrolle-BPolD-St.Augustin.pdf?__blob=publicationFile)

Run `uv run --no-sync python -m app.retention` in the API directory to count eligible submissions. The running profile worker checks on startup and daily, retrying storage failures after one hour. If the deployment runs the API without the worker, schedule `uv run --no-sync python -m app.retention --apply` at 03:15 UTC (cron expression `15 3 * * *`) on the worker host, using its database and private storage configuration. Each run removes the PDF first and retains the database path after a storage failure so the next run can retry. The process exits nonzero if a removal fails. The application date is the earliest eligible date. A scheduled run must be active to carry out the cleanup.

### Company AI usage and budgets

Apply revision `f6c82eda49bd` before updating the API and worker. `MONTHLY_AI_BUDGET_USD` defaults to 1.00. An operator can override it for one company using `companies.monthly_ai_budget_usd`. The app uses the configured token prices to estimate costs, including on free-tier projects. Set `AI_PRICES` when changing paid models. Each calendar month begins at midnight UTC.

The dashboard's **AI usage** page shows attempts, failures, latency and attributed costs. Pending requests reserve capacity under a short database lock. Completed replies settle their measured token amounts. Transport failures with uncertain charges conservatively retain their reservation for that month. Uploads remain available when a budget is exhausted. Pending profiles and matches recheck the allowance hourly. Open **AI processing history** on a candidate to inspect their checks, repairs, models and tokens. Older records can be attributed when the original saved job, profile or match still contains its final call ID. Earlier unlinked retries count towards the company total.

### Automatic processing after applying

The API starts a background consumer during startup. After a public application or recruiter upload commits its PDF and candidate row, the consumer reads embedded PDF text, builds a profile and matches it to the correct job. The recruiter job page refreshes its candidate list every five seconds. **View match explanation** opens a dedicated page with matched requirements, requirements needing more evidence, the cited phrases and an explanation. Pending results refresh automatically. Image-only PDFs still require OCR or a text layer.

For local development, start Ollama with `qwen3.5:latest` installed and run the API normally. `AI_ENVIRONMENT=local` is the default and ignores any configured Gemini credential. `LOCAL_AI_MODEL` chooses the local processing model. For Render set `AI_ENVIRONMENT=hosted` and `GEMINI_API_KEY`. Hosted CV profiling sends extracted CV text to Gemini. Hosted matching sends the full stored profile to Gemini. A Render service must be awake to process queued work. Pending database rows survive sleep and restart.

`CANDIDATE_WORKER_ENABLED=true` is the default. Set it to false if an independently deployed worker consumes this database. An explicit `python -m app.profile_worker` worker remains supported. Local and hosted instances should use their respective databases so workers consume the intended environment's applications. This change requires an API restart and no database migration. Existing completed reports remain viewable, with **Check again** available when the model or prompt changes.
