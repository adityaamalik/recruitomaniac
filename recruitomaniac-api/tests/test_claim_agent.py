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
    with pytest.raises(agent.AiUnusableAnswer):
        agent.grounded(report(**changes), [PAGE], CV)


def run(monkeypatch, answers):
    web = Mock(initial={})
    web.visit.return_value = PAGE
    web.search.return_value = {"targets": {0: PAGE["url"]}}
    events = []
    monkeypatch.setattr(
        agent, "ask_ai", Mock(side_effect=[SimpleNamespace(output=a) for a in answers])
    )
    result = agent.investigate(None, None, {"cv": CV}, web, events.append)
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
            report(),
            report(citations=[REF | {"observation": 1}]),
        ],
    )
    assert events == ["planning", "search", "planning", "read", "planning", "reporting"]
    web.visit.assert_called_once_with("read", 0)
    assert result["findings"][0]["citations"][0]["url"] == PAGE["url"]


def test_repeated_actions_do_not_repeat_requests_or_exceed_the_budget(monkeypatch):
    result, events, web = run(
        monkeypatch,
        [action("search")] * 10
        + [report(status="insufficient_evidence", citations=[])],
    )
    assert events.count("search") == 10
    web.search.assert_called_once()
    assert result["findings"][0]["status"] == "insufficient_evidence"


def test_reject_twice_instead_of_publishing_invented_evidence(monkeypatch):
    with pytest.raises(agent.AiUnusableAnswer):
        run(monkeypatch, [action("finish"), report(), report()])
