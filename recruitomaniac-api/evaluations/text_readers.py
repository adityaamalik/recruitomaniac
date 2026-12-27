"""Benchmark text-only CV readers on the same fictional documents."""

import json

from app.ai.client import AiClients
from app.ai.providers.ollama import make_client
from evaluations.run_profiles import evaluate

TEXT_LAYOUTS = ("one-column", "two-pages")


if __name__ == "__main__":
    with make_client() as ollama:
        result = evaluate(AiClients(None, ollama), 2048, layouts=TEXT_LAYOUTS)
        print(json.dumps(result, indent=2))
