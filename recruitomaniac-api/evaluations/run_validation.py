"""Local fictional validation smoke test with fixed public pages and no paid tools."""

import uuid
from unittest.mock import Mock, patch

from app.ai.client import get_ai_clients
from app.ai.validation import investigate
from app.config import settings
from app.validation_web import ResearchTools

CASES = [
    (
        "Illustrator",
        "Mira Quill",
        "I illustrated the book Moon Orchard for Fern Press in 2024.",
        "Illustrations by Mira Quill. Moon Orchard, published by Fern Press in 2024.",
        True,
    ),
    (
        "Science journalist",
        "Tia Martin",
        "Wrote the feature Ice Storms for the Science Post.",
        "Ice Storms. By Pat Miller, Science Post.",
        False,
    ),
    (
        "Researcher",
        "Lars Bergen",
        "Published the Coastal Drift study in May 2023.",
        "Coastal Drift study by Lars Bergen, published May 2023 in Ocean Reports.",
        True,
    ),
]


def evaluate(role, name, claim, source):
    links = [{"status": "working", "url": "https://publisher.example/work"}]
    tools = ResearchTools(Mock(), links)
    tools.web.search.return_value = []

    async def fake(url, document):
        document.update(url=url, html=True, body=f"<article>{source}</article>")
        return {"status": "working"}

    with (
        patch("app.validation_web.bounded_check", fake),
        patch("app.validation_web.check_link", return_value={"status": "working"}),
        patch("app.ai.client.save_call", return_value=uuid.uuid4()),
    ):
        result = investigate(
            get_ai_clients(),
            uuid.uuid4(),
            {
                "cv": name + "\n" + claim,
                "profile": {"name": name, "projects": [claim]},
                "job_description": {"title": role},
                "link_health": links,
            },
            tools,
            lambda tool: None,
        )
    return result["findings"]


if __name__ == "__main__":
    if settings.ai_environment != "local":
        raise RuntimeError("Only run this smoke test with local Ollama.")
    for role, name, claim, source, positive in CASES:
        findings = evaluate(role, name, claim, source)
        cited = any(f["citations"] for f in findings)
        print(
            role,
            [f["status"] for f in findings],
            "PASS" if findings and cited == positive else "CHECK",
            flush=True,
        )
