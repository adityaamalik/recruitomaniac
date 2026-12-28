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


def test_unrelated_dashboard_cannot_support_a_claim_about_annotators():
    from app.ai.evidence import relevant_ids

    claim = "Built a desktop app used by 200 RLHF annotators for performance feedback."
    rows = [
        {"id": 0, "text": "KPI dashboards served 50 global clients."},
        {"id": 1, "text": "Desktop app with feedback for RLHF annotators."},
    ]
    assert relevant_ids(claim, rows, "Mira Quill") == [1]


def test_numbers_not_in_evidence_are_unconfirmed():
    claim = "Built Moon Maps for 250 clients"
    page = {
        "observation": 0,
        "url": "https://books.example",
        "text": "Mira Quill built Moon Maps.",
    }
    report = Report(
        summary="Portfolio",
        findings=[
            {
                "claim": claim,
                "reason": "All verified",
                "status": "supported",
                "question": "",
                "citations": [
                    {
                        "observation": 0,
                        "quote": page["text"],
                        "identity_quote": "Mira Quill",
                    }
                ],
            }
        ],
    )
    verified, _, _ = check_draft(report, [page], claim, "Mira Quill")
    assert verified[claim]["status"] == "partially_supported"
    assert "All verified" not in verified[claim]["reason"]


def test_shared_account_does_not_link_an_unrelated_repo_to_a_thesis():
    claim = "Thesis on Moon Maps – github.com/illustrator/maps"
    pages = [
        {
            "text": "Mira Quill wrote Moon Maps",
            "url": "https://github.com/illustrator/maps",
        },
        {
            "text": "Mira Quill GitHub illustrator / Weather",
            "url": "https://github.com/illustrator/weather",
        },
    ]
    report = Report(
        summary="Untrusted",
        findings=[
            {
                "claim": claim,
                "reason": "Both projects proven",
                "status": "supported",
                "question": "",
                "citations": [
                    {
                        "observation": i,
                        "quote": p["text"],
                        "identity_quote": "Mira Quill",
                    }
                    for i, p in enumerate(pages)
                ],
            }
        ],
    )
    verified, _, issues = check_draft(report, pages, claim, "Mira Quill")
    assert issues and verified[claim]["status"] == "partially_supported"
    assert [c["url"] for c in verified[claim]["citations"]] == [pages[0]["url"]]
    assert "Both projects" not in verified[claim]["reason"]


def test_generic_technology_stack_does_not_prove_employment():
    from app.ai.evidence import overlap

    assert not overlap(
        "Acme Ltd · Python, FastAPI", "Mira Quill used Python and FastAPI", "Mira Quill"
    )


def test_section_labels_are_not_claims_or_counted_as_unverified_work():
    from app.ai.evidence import cv_claims
    from app.ai.validation import partial_report

    assert cv_claims("SUMMARY\nResearch on flight\nProjects:", []) == [
        "Research on flight"
    ]
    result = partial_report({"SUMMARY": {"claim": "SUMMARY", "citations": []}}, {})
    assert not result["findings"]
