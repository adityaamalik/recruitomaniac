from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.client import AiError
from app.config import settings
from app.profile_worker import lifespan
from app.routes import (
    ai,
    applications,
    auth,
    candidate_review,
    openings,
    profiles,
    recruiter,
    sourcing,
    usage,
)

# `app` is our server. Every URL (route) we create is attached to it.
app = FastAPI(title="Recruitomaniac API", lifespan=lifespan)

# The web app's address, e.g. "http://localhost:3000".
# A "/" at the end would stop it matching the address the browser sends, so remove it.
web_app_url = settings.frontend_url.rstrip("/")

# CORS: browsers block a website from calling an API on a different address
# unless the API allows it. This allows our web app, and nothing else.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[web_app_url],
    allow_credentials=True,  # allow login cookies and tokens to be sent
    allow_methods=["*"],  # GET, POST, PUT, DELETE, ...
    allow_headers=["*"],
)


# When the AI can't answer (see app/ai/client.py), any route stops with the
# error's status, usually 503 "Service Unavailable", and a message the web app shows.
@app.exception_handler(AiError)
def ai_error(request: Request, error: AiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code, content={"detail": error.message}
    )


# Add the routes from each file in app/routes/.
app.include_router(ai.router)
app.include_router(auth.router)
app.include_router(openings.router)
app.include_router(applications.router)
app.include_router(profiles.router)
app.include_router(candidate_review.router)
app.include_router(recruiter.router)
app.include_router(sourcing.router)
app.include_router(usage.router)


# This runs when someone sends a GET request to "/".
@app.get("/")
def home() -> str:
    message = "Welcome to recruitomaniac APIs"
    return message  # sent back to the browser
