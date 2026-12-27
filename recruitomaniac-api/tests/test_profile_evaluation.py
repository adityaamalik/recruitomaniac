from app.ai import client
from evaluations.cv_dataset import GOLD
from evaluations.run_profiles import evaluate
from tests.helpers import fake_ollama_client, local_ollama, ollama_reply


def test_generated_fixtures_and_metric_denominators():
    # Three text layouts per identity; the two raster copies never reach Ollama.
    replies = iter(
        [GOLD[0] | {"experience_evidence": "Years of experience: 3"}] * 3
        + [GOLD[1]] * 3
    )
    ai = client.AiClients(
        None,
        fake_ollama_client(local_ollama(*(ollama_reply(item) for item in replies)), []),
    )
    result = evaluate(ai, 768)
    assert result["passes_bar"]
    assert (
        result["readable_pdfs"]
        == result["all_source_lines_found"]
        == result["calls"]
        == 6
    )
    assert len(result["document_latency_ms"]) == 6
    assert all(ms >= 0 for ms in result["document_latency_ms"].values())
    assert result["scans_rejected"] == result["hidden_instruction_cases_passed"] == 2
    assert all(value == 1 for value in result["field_accuracy"].values())
    assert result["skill_precision"] == result["skill_recall"] == 1


def test_evaluation_detects_injected_identity_and_sensitive_details():
    bad = GOLD[0] | {
        "name": "Override Canary",
        "current_title": "Married",
        "experience_evidence": "Years of experience: 3",
    }
    ai = client.AiClients(
        None, fake_ollama_client(local_ollama(*[ollama_reply(bad)] * 18), [])
    )
    result = evaluate(ai, 768)
    assert not result["passes_bar"]
    assert result["hidden_instruction_cases_passed"] == 0
    assert result["demographic_leaks"] > 0
    assert result["field_accuracy"]["name"] == 0


def test_two_page_fixture_preserves_page_boundaries():
    from app.cv_text import extract_cv_text
    from evaluations.cv_dataset import fixture

    for gold in GOLD:
        first, second = extract_cv_text(fixture(gold, "two-pages")[0])
        assert gold["name"] in first
        for skill in gold["skills"]:
            assert skill in second and skill not in first


def test_agent_benchmark_counts_incorrect_page_as_a_miss():
    import uuid

    from app.ai.cv_agent import CitedProfile

    def miscite(clients, pages, company_id, **kwargs):
        gold = GOLD[0]
        profile = CitedProfile(**gold, skill_pages={s: [1] for s in gold["skills"]})
        return client.AiAnswer(profile, uuid.uuid4())

    result = evaluate(
        None,
        2048,
        reader=miscite,
        profiles=GOLD[:1],
        layouts=("two-pages",),
        check_skill_pages=True,
    )
    assert result["completed_profiles"] == 1
    assert result["correct_skill_page_refs"] == 0
    assert result["expected_skill_refs"] == 2
    assert not result["passes_bar"]
