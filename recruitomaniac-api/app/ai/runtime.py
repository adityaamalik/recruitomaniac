"""Model selection for background processing in the running deployment."""

from app.ai.client import AiModel
from app.config import settings


def processing_model() -> AiModel:
    if settings.ai_environment == "hosted":
        return AiModel("gemini", settings.gemini_model)
    return AiModel("ollama", settings.local_ai_model)
