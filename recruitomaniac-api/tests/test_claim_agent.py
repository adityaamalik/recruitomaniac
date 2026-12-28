from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.ai import validation as agent

CV = "Mira Quill illustrated Moon Orchard."
PAGE = {"text": "Moon Orchard by Mira Quill", "url": "https://books.example/moon"}
REF = {"observation": 0, "quote": "Moon Orchard", "identity_quote": "Mira Quill"}
FINDING = {
    "claim": CV,
    "reason": "The publisher credits the illustrator.",
    "status": "supported",
    "citations": [REF],
    "question": "",
}


def report(**changes):
    return agent.Report(
        summary="Review", findings=[agent.Finding(**(FINDING | changes))]
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"claim": "Invented work"},
        {"citations": []},
        {"citations": [REF | {"observation": -1}]},
        {"citations": [REF | {"quote": "invented"}]},
        {"citations": [REF | {"identity_quote": "Other author"}]},
    ],
)
def test_unverified_citations_are_rejected(changes):
    checked, _, errors = agent.check_draft(report(**changes), [PAGE], CV, "Mira Quill")
    assert not checked and errors


def selection(**changes):
    fields = {
        "claim_id": 0,
        "evidence_ids": [0],
        "reason": FINDING["reason"],
        "status": "supported",
        "question": "",
    }
    return agent.Assessment(
        summary="Review", findings=[agent.Decision(**(fields | changes))]
    )


def run(monkeypatch, answers, *, cv=CV):
    answers = [agent.Plan(priorities=[0, 1], targets=[]), *answers]
    web = Mock(initial={})
    web.activity.searches = 0
    web.visit.return_value = PAGE
    web.search.return_value = {"targets": {0: PAGE["url"]}}
    events = []
    monkeypatch.setattr(
        agent,
        "ask_ai",
        Mock(
            side_effect=[
                a
                if isinstance(a, Exception)
                else SimpleNamespace(output=a, call_id=None)
                for a in answers
            ]
        ),
    )
    result = agent.investigate(
        None,
        None,
        {
            "cv": cv + "\nMoon Orchard",
            "profile": {"name": "Mira Quill", "projects": ["Moon Orchard"]},
        },
        web,
        events.append,
    )
    return result, events, web


def action(tool, target=0):
    return agent.Action(tool=tool, target=target, query="Moon Orchard")


def test_search_then_read_and_correct_a_misattributed_citation(monkeypatch):
    result, events, web = run(
        monkeypatch,
        [
            action("search"),
            action("read"),
            action("finish"),
            selection(evidence_ids=[99]),
            selection(),
        ],
    )
    assert events == [
        "prioritizing",
        "planning",
        "search",
        "planning",
        "read",
        "planning",
        "reporting",
    ]
    web.visit.assert_called_once_with("read", 0)
    assert result["findings"][0]["citations"][0]["url"] == PAGE["url"]


def test_repeated_actions_do_not_repeat_requests_or_exceed_the_budget(monkeypatch):
    result, events, web = run(
        monkeypatch,
        [action("search")] * 3
        + [selection(status="insufficient_evidence", evidence_ids=[])],
    )
    assert events.count("search") == 3
    web.search.assert_called_once()
    assert result["findings"][0]["status"] == "insufficient_evidence"


def test_missing_sources_leave_only_the_original_cv_claim(monkeypatch):
    result, _, _ = run(monkeypatch, [action("finish"), selection(), selection()])
    (item,) = result["findings"]
    assert item["status"] == "insufficient_evidence"
    assert item["citations"] == [] and item["question"] == ""
    assert item["reason"] != FINDING["reason"] and result["summary"] != "Review"


def test_repair_does_not_lose_good_findings_or_publish_a_bad_summary(monkeypatch):
    first = selection()
    first.findings.append(selection(claim_id=1, evidence_ids=[]).findings[0])
    result, _, _ = run(
        monkeypatch, [action("read"), action("finish"), first, selection(claim_id=-1)]
    )
    by_claim = {item["claim"]: item for item in result["findings"]}
    assert by_claim[CV]["citations"][0]["url"] == PAGE["url"]
    assert by_claim["Moon Orchard"]["status"] == "insufficient_evidence"
    assert "invented" not in str(result) and "Partial review" in result["summary"]


def test_no_verbatim_claims_returns_explicit_inconclusive_result(monkeypatch):
    result, _, _ = run(
        monkeypatch,
        [action("finish"), selection(claim_id=-1), selection(claim_id=-1)],
    )
    assert not result["findings"] and "original PDF" in result["summary"]


def test_exact_quote_from_another_author_is_not_attributed_to_candidate():
    checked, _, errors = agent.check_draft(report(), [PAGE], CV, "Ava Quill")
    assert not checked and errors


def test_search_can_only_send_profile_based_professional_terms():
    profile = {
        "name": "Mira Quill",
        "projects": ["Moon Orchard"],
        "location": "Dresden",
    }
    assert agent.professional_query("Mira Quill Moon Orchard publisher", profile)
    assert not agent.professional_query("Mira Quill", profile)
    assert not agent.professional_query("Mira Quill Moon Orchard Dresden", profile)
    assert not agent.professional_query("Moon Orchard page-injected words", profile)


def test_name_is_only_used_for_attribution():
    draft = report()
    draft.findings.append(agent.Finding(**(FINDING | {"claim": "Mira Quill"})))
    checked, _, _ = agent.check_draft(draft, [PAGE], CV, "Mira Quill")
    assert list(checked) == [CV]


def test_wrong_attribution_gets_a_specific_reason_and_no_generated_explanation(
    monkeypatch,
):
    draft = report(
        citations=[REF | {"identity_quote": "Moon Orchard"}],
        reason="Unverified conclusion",
    )
    _, uncertain, _ = agent.check_draft(draft, [PAGE], CV, "Mira Quill")
    item = uncertain[CV]
    assert item["status"] == "insufficient_evidence"
    assert "Full name attribution" in item["reason"]
    assert "Unverified conclusion" not in str(item)


@pytest.mark.parametrize("first", [True, False])
def test_truncated_action_cannot_discard_research_or_execute_partial_input(
    monkeypatch, first
):
    incomplete = agent.AiUnusableAnswer("length")
    actions = (
        [incomplete, action("read"), action("finish")]
        if first
        else [action("read"), incomplete]
    )
    result, events, web = run(monkeypatch, [*actions, selection()])
    web.visit.assert_called_once_with("read", 0)
    assert events[-1] == "reporting"
    assert result["findings"][0]["citations"][0]["url"] == PAGE["url"]


def test_unconfirmed_numbers_cannot_survive_in_summary_or_question(monkeypatch):
    draft = selection(question="How did you illustrate 250 copies?")
    draft.summary = "All 250 copies were verified."
    result, _, _ = run(
        monkeypatch,
        [action("read"), action("finish"), draft],
        cv="Mira Quill illustrated 250 copies of Moon Orchard.",
    )
    (item,) = result["findings"]
    assert item["status"] == "partially_supported"
    assert item["question"] == ""
    assert "250" not in result["summary"]
    assert item["citations"][0]["url"] == PAGE["url"]
