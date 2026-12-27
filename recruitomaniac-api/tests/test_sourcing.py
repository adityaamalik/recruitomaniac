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
