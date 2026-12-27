"""Compare readers on fictional text PDFs. Only hosted-smoke contacts Gemini."""

import argparse
import json

from app.ai.candidate_profile import MAX_OUTPUT_TOKENS
from app.ai.client import AiClients, AiModel
from app.ai.cv_agent import EXTRACT, build_agent_profile
from app.ai.providers import gemini, ollama
from app.config import settings
from evaluations.cv_dataset import GOLD
from evaluations.run_profiles import evaluate

TEXT_LAYOUTS = ("one-column", "two-pages")


def run(mode):
    with ollama.make_client() as local:
        clients = AiClients(None, local)
        if mode == "baseline":
            return evaluate(clients, MAX_OUTPUT_TOKENS, layouts=TEXT_LAYOUTS)
        options = {
            "reader": build_agent_profile,
            "prompt": EXTRACT,
            "check_skill_pages": True,
        }
        if mode == "hosted-smoke":
            # Use only the first fictional two-page fixture, with no paid fallback.
            if settings.gemini_fallback_model or settings.ai_max_attempts != 1:
                raise SystemExit(
                    "Run hosted-smoke with GEMINI_FALLBACK_MODEL='' and AI_MAX_ATTEMPTS=1."
                )
            remote = gemini.make_client()
            if remote is None:
                raise SystemExit(
                    "Configure the free-tier Gemini key for this smoke test."
                )
            with remote:
                return evaluate(
                    AiClients(remote, local),
                    MAX_OUTPUT_TOKENS,
                    model=AiModel("gemini", settings.gemini_model),
                    profiles=GOLD[:1],
                    layouts=("two-pages",),
                    **options,
                )
        return evaluate(clients, MAX_OUTPUT_TOKENS, layouts=TEXT_LAYOUTS, **options)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", choices=("baseline", "agent", "hosted-smoke"))
    result = run(parser.parse_args().reader)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passes_bar"] else 1)
