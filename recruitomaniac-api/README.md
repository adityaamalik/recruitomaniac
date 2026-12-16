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
uv run fastapi dev           # start the server (it finds app/main.py by itself)
```

Then open:

- http://127.0.0.1:8000 shows the welcome message
- http://127.0.0.1:8000/docs shows the interactive API docs, generated automatically

The server restarts by itself when you save a file. Press `Ctrl + C` to stop it.

`DATABASE_URL` and `SECRET_KEY` must be set in `.env`, or the server stops with `Field required`.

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

The AI features can use two kinds of models. The recruiter picks one in the web app:

- **Local models, through [Ollama](https://ollama.com)**: free, and nothing leaves the computer. Ollama has to run on the same computer as the API, so this works on your own machine, not for visitors of a hosted version.
- **Google's [Gemini](https://aistudio.google.com/)**, through the `google-genai` package: paid per token. Put your key in `.env` as `GEMINI_API_KEY`. Only the API ever sees it, never the web app.

To use a local model, install Ollama, download a model and make sure Ollama is running:

```bash
ollama pull qwen3.5   # about 8 GB, once
ollama list           # the models you have
```

`GET /ai/models` lists the models the API can use right now: every model installed in Ollama that can write text (embedding models are left out), then Gemini if there's a key. Local models come first, so they're the default. Set `DEFAULT_AI_MODEL` to pick another one.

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

Recruiters can read the stored PDF's text on demand with `GET /recruiter/candidates/{candidate_id}/cv/text` and their bearer token. Use the candidate ID returned by a recruiter upload or the `candidate_id` from an opening's application list. The API returns `{"pages": ["Page one", "", "Page three"]}` in PDF order. Empty entries preserve the page numbers of image-only or blank pages. An unreadable PDF (including an entirely image-only document) returns `422`. Storage failures return `503`. The API processes the bytes in memory and marks the response private and non-cacheable.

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
