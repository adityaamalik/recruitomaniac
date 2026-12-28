"""Fictional professional evidence cases using actual retrieval and citation checks."""

import pytest

from app.ai.evidence import inventory, terms
from app.ai.validation import Report, check_draft


@pytest.mark.parametrize(
    "role,profile,work,claim,source,expected",
    [
        (
            "developer",
            "https://github.com/mira",
            "https://github.com/mira/map",
            "Built Moon Maps",
            "Built Moon Maps in Go",
            "self_published",
        ),
        (
            "illustrator",
            "https://mira.example",
            "https://mira.example/books",
            "Drew Moon Orchard",
            "Drew Moon Orchard in ink",
            "self_published",
        ),
        (
            "scientist",
            "https://mira.example",
            "https://journal.example/article",
            "Studied optics",
            "Mira Quill studied optics",
            "supported",
        ),
        (
            "reporter",
            "https://mira.example",
            "https://news.example/byline",
            "Covered the election",
            "Ava Quill covered the election",
            "insufficient_evidence",
        ),
        (
            "other account",
            "https://github.com/mira",
            "https://github.com/mira2/map",
            "Built Moon Maps",
            "Built Moon Maps in Go",
            "insufficient_evidence",
        ),
    ],
)
def test_attribution_across_professions(role, profile, work, claim, source, expected):
    history = [
        {
            "observation": 0,
            "url": profile,
            "text": "Mira Quill portfolio",
            "from_cv": True,
            "targets": {1: work},
        },
        {"observation": 1, "url": work, "text": source, "from_cv": True},
    ]
    inventory(history, "Mira Quill", terms(claim))
    report = Report(
        summary=role,
        findings=[
            {
                "claim": claim,
                "status": "supported",
                "reason": "Work credited",
                "question": "",
                "citations": [
                    {"observation": 1, "quote": "p0", "identity_quote": "Mira Quill"}
                ],
            }
        ],
    )
    verified, uncertain, _ = check_draft(report, history, claim, "Mira Quill")
    item = (verified | uncertain)[claim]
    assert item["status"] == expected
    if expected == "self_published":
        assert item["citations"][0]["identity_url"] == profile
        assert item["citations"][0]["quote"] == source


def test_relevant_passage_beyond_old_cutoff_and_no_search_snippets():
    pages = inventory(
        [
            {"observation": 0, "leads": {"0": ["Title", "fake"]}},
            {
                "observation": 1,
                "url": "https://books.example",
                "text": "menu " * 2500 + "Moon Orchard illustrations",
            },
        ],
        "Mira Quill",
        terms("Moon Orchard"),
    )
    assert len(pages) == 1
    assert "Moon Orchard" in next(iter(pages[0]["passages"].values()))
