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

## AI (Gemini)

The AI features use Google's [Gemini API](https://aistudio.google.com/) through the `google-genai` package.
Put your key in `.env` as `GEMINI_API_KEY`. Only the API ever sees it, never the web app.

`POST /recruiter/job-descriptions/generate` turns a short brief into a full job description:

```json
{ "brief": "Senior React developer in Berlin, 5+ years, small fintech team" }
```

The answer always has the same fields, defined by `JobDescription` in [`app/ai/job_description.py`](app/ai/job_description.py).
Gemini is given that class as its response schema, so it always replies in that shape.
When the brief doesn't say something, such as the salary, Gemini estimates it and lists it in `estimated_fields`, so the recruiter knows what to check.

The tests never call the real Gemini: they use a fake one (see `tests/test_job_description.py`).

## Jobs

Generating a job description doesn't save it. These routes do:

| Route                        | What it does                                                   |
| ---------------------------- | -------------------------------------------------------------- |
| `POST /recruiter/jobs`       | Saves `{"brief": ..., "description": ...}` as a draft          |
| `GET /recruiter/jobs`        | Lists the company's jobs, newest first                         |
| `GET /recruiter/jobs/{id}`   | Returns one job. Another company's job returns 404             |
| `PATCH /recruiter/jobs/{id}` | Saves an edited `description`. Send back the job's `updated_at` |
| `PATCH /recruiter/jobs/{id}/status` | Sets `{"status": "ready"}` or `{"status": "draft"}`     |

Jobs belong to a company, so everyone with the same email domain sees the same jobs.
The description is stored as JSONB in the `jobs` table, in the `JobDescription` format.

When saving an edit, the API compares `updated_at` with the saved job. If a colleague saved in between, it returns **409** instead of overwriting their changes.
A detail stays marked as an AI estimate only until the recruiter changes it or confirms it.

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
| `app/ai/`             | The AI features, such as writing job descriptions with Gemini   |
| `migrations/`         | Alembic's setup (`env.py`) and the migrations (`versions/`)     |
| `alembic.ini`         | Alembic's settings                                              |
| `app/routes/`         | One file per group of routes, such as `auth.py`                 |
| `tests/`              | Automatic tests, run with pytest                                |
| `tests/conftest.py`   | Shared test setup, such as the test database and test tokens    |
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
