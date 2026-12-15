from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.ai.client import (
    AiClientsDep,
    AiModel,
    AiUnavailable,
    available_models,
    choose_model,
)
from app.security import get_current_user

# Routes about the AI itself. Every path here starts with "/ai", and needs a login.
router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(get_current_user)])


class AiModelOut(BaseModel):
    id: str  # what to send back to pick it, such as "ollama/qwen3.5:latest"
    provider: str  # "ollama" or "gemini"
    name: str  # such as "qwen3.5:latest"
    local: bool  # True when it runs on this computer, for free


class AiModels(BaseModel):
    models: list[AiModelOut]
    default: str | None  # the id to select first. None when there are no models


def model_out(model: AiModel) -> AiModelOut:
    return AiModelOut(
        id=model.id, provider=model.provider, name=model.name, local=model.is_local
    )


# GET /ai/models lists the models the recruiter can pick from: the ones installed
# in Ollama on this computer, and Gemini if the API has a key for it.
@router.get("/models")
def list_models(ai: AiClientsDep) -> AiModels:
    models = available_models(ai)
    try:
        default = choose_model(models, wanted_id=None).id
    except AiUnavailable:  # there are no models
        default = None
    return AiModels(models=[model_out(model) for model in models], default=default)
