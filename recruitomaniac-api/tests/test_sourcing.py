import json
import uuid

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ai.sourcing import Finding, collect_findings, find_prospects, mask_contacts
from app.database import engine
from app.models import Candidate, Job, SourcingReport
from app.sourcing_web import BrowsingTools
from tests.helpers import local_ollama, log_in, ollama_reply
from tests.test_openings import publish, ready_job


def test_prospect_storage_is_private_and_separate_from_applications(empty_tables):
    owner = log_in("owner@studio.example")
    opening = uuid.UUID(publish(owner, ready_job(owner)).json()["id"])
    with Session(engine) as db, db.begin():
        db.add(SourcingReport(opening_id=opening))
        db.flush()
        assert db.get(SourcingReport, opening).prospects == []
        assert db.scalar(select(Candidate)) is None
        assert db.scalar(
            text(
                "select relrowsecurity from pg_class where oid = 'sourcing_reports'::regclass"
            )
        )


def test_browsing_graph_publishes_only_cited_work(
    empty_tables, fake_ai, fake_ollama, monkeypatch
):
    from app.config import settings

    monkeypatch.setattr(settings, "tavily_api_key", None)
    headers = log_in("owner@studio.example")
    job = ready_job(headers)
    with Session(engine) as db:
        company = db.scalar(select(Job.company_id))
    source = "https://portfolio.example/work"
    quote = "I built an analytics warehouse with SQL."
    name = "Robin Example"
    email = "robin@portfolio.example"
    calls = []

    def provider(request):
        calls.append(request)
        assert request.headers["X-Tavily-Access-Mode"] == "keyless"
        if request.url.path == "/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": source, "title": name, "content": email},
                        {"url": "file:///tmp/private", "title": "", "content": ""},
                    ]
                },
            )
        assert json.loads(request.content)["urls"] == [source]
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": source,
                        "raw_content": f"{name} — {quote} Contact {name}: {email}",
                    }
                ]
            },
        )

    finding = {
        "name": name,
        "page": 0,
        "work_quote": quote,
        "requirement": 0,
        "contact_quote": "Contact Robin Example: [contact_1]",
    }
    chats = fake_ollama(
        local_ollama(
            ollama_reply({"indices": [0, -1, 0, 100]}),
            ollama_reply(
                {
                    "findings": [
                        finding,
                        finding,
                        finding | {"name": "Invented Name"},
                        finding | {"work_quote": "An invented piece of work"},
                    ]
                }
            ),
        )
    )
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        rows = find_prospects(
            job["description"], company, fake_ai, BrowsingTools(client)
        )
    assert [r.url.path for r in calls] == ["/search", "/extract"]
    assert rows == [
        {
            "name": name,
            "email": email,
            "contact_source": source,
            "work": [
                {
                    "quote": quote,
                    "requirement": job["description"]["requirements"][0],
                    "source": source,
                }
            ],
        }
    ]
    assert all(email.encode() not in r.content for r in chats if r.method == "POST")


def test_unattributed_contact_keeps_the_work_without_an_email():
    quote = "I designed a dashboard for transport routes."
    text, contacts = mask_contacts(
        f"Morgan Example. {quote} Press office: press@news.example"
    )
    page = {"url": "https://news.example/work", "text": text, "contacts": contacts}
    finding = Finding(
        name="Morgan Example",
        page=0,
        work_quote=quote,
        requirement=0,
        contact_quote="Press office: [contact_1]",
    )
    assert (
        collect_findings([finding], [page], ["Data visualisation"])[0]["email"] is None
    )


def test_contact_quote_must_attribute_the_address_to_the_named_prospect():
    from app.ai.sourcing import professional_email

    text, contacts = mask_contacts(
        "Morgan Example built the pipeline. For interviews contact Jamie Other: jamie@studio.example."
    )
    page = {"text": text, "contacts": contacts}
    assert professional_email(page, "Morgan Example", text) is None
    assert professional_email(page, "Jamie Other", text) == "jamie@studio.example"

    text, contacts = mask_contacts("Morgan Example (morgan@studio.example)")
    assert (
        professional_email({"text": text, "contacts": contacts}, "Morgan Example", text)
        == "morgan@studio.example"
    )


def test_dashboard_search_is_private_and_failed_refresh_keeps_citations(
    empty_tables, fake_ai, monkeypatch
):
    from app.routes import sourcing
    from app.sourcing_web import SearchUnavailable
    from tests.helpers import client

    owner, other = log_in("owner@studio.example"), log_in("other@elsewhere.example")
    opening = publish(owner, ready_job(owner)).json()["id"]
    path = f"/recruiter/openings/{opening}/sourcing"

    def read(who):
        response = client.get("/recruiter/sourcing", headers=who)
        assert response.headers["cache-control"] == "private, no-store"
        return response.json()["openings"]

    assert read(owner)[0]["status"] == "not_started"
    assert client.post(path, headers=other).status_code == 404
    assert client.get("/recruiter/sourcing").status_code == 401
    assert read(other) == []
    prospect = {
        "name": "Robin Example",
        "email": None,
        "contact_source": None,
        "work": [],
    }
    monkeypatch.setattr(sourcing, "find_prospects", lambda *args: [prospect])
    assert client.post(path, headers=owner).status_code == 202
    saved = read(owner)[0]
    assert saved["status"] == "done" and saved["prospects"] == [prospect]

    def quota(*args):
        raise SearchUnavailable("The web search quota is exhausted. Try again later.")

    monkeypatch.setattr(sourcing, "find_prospects", quota)
    assert client.post(path, headers=owner).status_code == 202
    retry = read(owner)[0]
    assert (
        retry["status"] == "failed" and retry["completed_at"] == saved["completed_at"]
    )
    assert retry["prospects"] == [prospect] and "quota" in retry["error"]
    assert (
        client.post(f"/recruiter/openings/{opening}/close", headers=owner).status_code
        == 204
    )
    assert client.post(path, headers=owner).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(Candidate)) is None


def test_job_sourcing_only_lists_openings_from_that_job_and_company(empty_tables):
    from tests.helpers import client

    owner = log_in("owner@studio.example")
    other = log_in("owner@other.example")
    job = ready_job(owner)
    first = publish(owner, job).json()["id"]
    second = publish(owner, job).json()["id"]
    publish(owner, ready_job(owner))
    client.post(f"/recruiter/openings/{first}/close", headers=owner)

    path = f"/recruiter/sourcing?job_id={job['id']}"
    openings = client.get(path, headers=owner).json()["openings"]
    assert [(row["id"], row["is_open"]) for row in openings] == [
        (second, True),
        (first, False),
    ]
    assert client.get(path, headers=other).json()["openings"] == []


def test_repeated_click_and_expired_run(empty_tables, fake_ai, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.routes import sourcing
    from tests.helpers import client

    owner = log_in("owner@studio.example")
    opening_id = uuid.UUID(publish(owner, ready_job(owner)).json()["id"])
    path = f"/recruiter/openings/{opening_id}/sourcing"
    calls = []
    monkeypatch.setattr(sourcing, "run_search", lambda *args: calls.append(args))
    for _ in range(2):
        assert client.post(path, headers=owner).status_code == 202
    assert len(calls) == 1
    with Session(engine) as db, db.begin():
        db.get(SourcingReport, opening_id).expires_at = datetime.now(UTC) - timedelta(
            seconds=1
        )
    assert (
        client.get("/recruiter/sourcing", headers=owner).json()["openings"][0]["status"]
        == "failed"
    )
    assert client.post(path, headers=owner).status_code == 202
    assert len(calls) == 2 and calls[0][1] != calls[1][1]


def test_explicit_named_contact_survives_model_omission():
    from app.ai.sourcing import professional_email

    text, contacts = mask_contacts(
        "Professional enquiries for Robin Field: robin@studio.example"
    )
    page = {"text": text, "contacts": contacts}
    assert professional_email(page, "Robin Field", "") == "robin@studio.example"
    assert professional_email(page, "Robin Fields", "") is None


def test_discovery_uses_the_openings_location_and_searches_for_work():
    from app.ai.sourcing import discovery_queries

    job = {
        "title": "Junior AI Engineer",
        "location": "Munich, Germany",
        "requirements": ["Contribute to GitHub projects."],
    }
    queries = discovery_queries(job)
    assert len(set(queries)) == 3
    assert all(
        "Munich, Germany" in query and "AI Engineer" in query for query in queries
    )
    assert any("site:github.io" in query for query in queries)
    assert any("graduate" in query for query in queries)
    other = discovery_queries(
        {
            "title": "Service Designer",
            "location": "Berlin",
            "requirements": ["User research"],
        }
    )
    assert all("Berlin" in query and "github" not in query for query in other)


def test_empty_selection_and_rejected_evidence_trigger_new_searches(
    empty_tables, fake_ai, fake_ollama
):
    from app.ai.sourcing import discovery_queries

    headers = log_in("owner@studio.example")
    job = ready_job(headers)
    description = dict(job["description"], location="Munich, Germany")
    with Session(engine) as db:
        company = db.scalar(select(Job.company_id))
    urls = [f"https://portfolio.example/{i}" for i in range(3)]
    opened = []
    queries = []

    class Web:
        def search(self, query):
            queries.append(query)
            # Later rounds overlap. Previously seen sources must not consume new page slots.
            return [
                {"url": u, "title": "Result", "snippet": "Project summary"}
                for u in urls[: len(queries)]
            ]

        def read(self, selected):
            opened.extend(selected)
            return [
                {"url": u, "text": "Morgan Example built a public SQL warehouse."}
                for u in selected
            ]

    finding = {
        "name": "Morgan Example",
        "page": 0,
        "work_quote": "built a public SQL warehouse.",
        "requirement": 0,
        "contact_quote": "",
    }
    fake_ollama(
        local_ollama(
            ollama_reply({"indices": []}),
            ollama_reply({"indices": [0]}),
            ollama_reply(
                {
                    "findings": [
                        finding | {"work_quote": "A claim the page does not support."}
                    ]
                }
            ),
            ollama_reply({"indices": [0]}),
            ollama_reply({"findings": [finding]}),
        )
    )
    result = find_prospects(description, company, fake_ai, Web())
    assert queries == discovery_queries(description)
    assert opened == urls[1:]
    assert result[0]["work"][0]["source"] == urls[2]
    assert result[0]["email"] is None


def test_repeated_unreadable_sources_end_with_an_extraction_error(
    empty_tables, fake_ai, fake_ollama
):
    import pytest

    from app.sourcing_web import NoReadablePages

    owner = log_in("owner@studio.example")
    job = ready_job(owner)
    with Session(engine) as db:
        company = db.scalar(select(Job.company_id))

    class Web:
        def search(self, query):
            return [
                {
                    "url": "https://portfolio.example/work",
                    "title": "An authored project",
                    "snippet": "",
                }
            ]

        def read(self, urls):
            raise NoReadablePages("Unavailable page")

    fake_ollama(local_ollama(ollama_reply({"indices": [0]})))
    with pytest.raises(NoReadablePages):
        find_prospects(job["description"], company, fake_ai, Web())
