# Recruitomaniac

[![CI](https://github.com/adityaamalik/recruitomaniac/actions/workflows/ci.yml/badge.svg)](https://github.com/adityaamalik/recruitomaniac/actions/workflows/ci.yml)

An AI-assisted recruitment platform: AI handles the repetitive work, and people make the hiring decisions.

> **Work in progress.** This is a portfolio project, so please don't upload real candidate data.

## What works today

Recruiters can turn a short brief into a reviewed job description, publish an opening, and receive applications.

1. Sign in with a work email and the demo code `0000`. The email domain determines which company dashboard you see. Email delivery is still pending.
2. Enter a role brief and choose an available model from Ollama or Gemini. The model generates a structured description and flags details it estimated, such as salary or location.
3. Save the description as a draft on the company dashboard. You and your colleagues can edit it, confirm estimates, and mark it ready. The API detects edits based on an outdated version so one recruiter cannot silently overwrite another's changes.
4. From a ready description, choose **Create a job with this description**, select any extra questions, and publish. Each opening keeps a copy of the description as published. You can also copy the description for an external job board.
5. Candidates browse **Open jobs** at `/jobs` across all companies. Applying takes a name, email, phone, current city and country, answers to the selected questions, and a PDF CV of up to 5 MB. The first submission creates a candidate identity automatically. Recruiters can view applications and close the opening from the description page.
6. On any saved description, recruiters can pick or drop PDF CVs (5 MB each), see their company’s uploads for that job, and open a CV in a new tab.
7. With the profile worker running, open **Candidate profile** beside either type of CV to see the extracted facts, refresh a pending read, or retry a failure. The worker reads embedded PDF text and calls Qwen 3.5 via Ollama. Image-only scans require a text layer for this workflow. [Worker setup and sample evaluation](recruitomaniac-api/README.md#candidate-profile-worker)

The public site includes home, about, pricing, how-it-works, and contact pages. The contact form is a UI prototype.

The API checks login tokens on private routes and scopes jobs to the recruiter's company. PostgreSQL stores descriptions, openings, applicant identities, submissions, and AI call records. The API stores CVs in private Supabase Storage. Configure the API’s storage credentials before trying an application. Each model attempt records the provider, model, prompt version, duration, and outcome, with token counts and estimated cost when available. [API documentation](recruitomaniac-api/README.md)

## Tech stack

- **Web app:** Next.js 16, React 19, TypeScript, Tailwind CSS 4
- **API:** Python 3.13, FastAPI, uv
- **Auth:** work email and a login code (a demo code for now), with our own login tokens
- **Database:** PostgreSQL (hosted by Supabase), SQLAlchemy, Alembic

## Project structure

```
recruitomaniac-ui/    Web app
recruitomaniac-api/   API
.github/workflows/    CI checks, run by GitHub on every pull request
```

## Getting started

You need [Node.js](https://nodejs.org/) 20.9 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/adityaamalik/recruitomaniac.git
cd recruitomaniac
```

**API**, at http://127.0.0.1:8000 (docs at `/docs`):

```bash
cd recruitomaniac-api
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run fastapi dev
```

**Web app**, at http://localhost:3000 (in a second terminal, from the project folder):

```bash
cd recruitomaniac-ui
cp .env.example .env
npm install
npm run dev
```

The database is a [Supabase](https://supabase.com) project. Before starting, fill in `DATABASE_URL` and `SECRET_KEY` in `recruitomaniac-api/.env`.

To log in, use any work email (not Gmail, Outlook and so on) and the demo code `0000`.

Each `.env.example` explains where to find the values.

## Roadmap

- **Candidate review.** Match candidates to a role, let recruiters review them and update their status, and delete candidate data on request or after a retention period. [Matching #26](https://github.com/adityaamalik/recruitomaniac/issues/26) · [Review and status #27](https://github.com/adityaamalik/recruitomaniac/issues/27) · [Data retention #28](https://github.com/adityaamalik/recruitomaniac/issues/28)
- **AI evaluation and budgets.** Measure model quality and cost, publish evaluation results, and give each company a usage page and monthly AI budget. [Evaluations #30](https://github.com/adityaamalik/recruitomaniac/issues/30) · [Usage and budgets #31](https://github.com/adityaamalik/recruitomaniac/issues/31)

The longer-term hiring workflow includes scheduling interviews and having the hiring team make the final decision.

## AI evaluation results

| Fictional benchmark | Result |
|---|---|
| CV text and profile extraction | 6/6 readable PDFs recovered, 2/2 image-only scans identified |
| Candidate ranking | 63/65 within-role orderings agreed with reference labels |
| Match explanations | Local Qwen supported 86/90 claims |
| Job descriptions | 20/20 judged clear, 3/20 judged faithful, 4/20 marked every estimated field correctly |

The release measurements, limitations and commands are in the [AI engineering notes](docs/ai-engineering.md).
