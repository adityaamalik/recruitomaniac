"""A bounded graph discovers pages, chooses what to browse, and checks its citations."""

import json
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel

from app.ai.client import AiClients, ask_ai, load_prompt
from app.ai.runtime import processing_model
from app.sourcing_web import BrowsingTools

EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
PAGE_PROMPT = load_prompt("sourcing_pages", 1)
EVIDENCE_PROMPT = load_prompt("sourcing_evidence", 1)


class Selection(BaseModel):
    indices: list[int]


class Finding(BaseModel):
    page: int
    name: str
    requirement: int
    work_quote: str
    contact_quote: str


class Evidence(BaseModel):
    findings: list[Finding]


class SearchState(TypedDict, total=False):
    hits: list[dict]
    pages: list[dict]
    prospects: list[dict]


def mask_contacts(text):
    contacts = {}
    # Escape literal markers from web pages before introducing trusted references.
    text = text.replace("[contact_", "[source_contact_")

    def replace(match):
        marker = f"[contact_{len(contacts) + 1}]"
        contacts[marker] = match[0]
        return marker

    return EMAIL.sub(replace, text), contacts


def professional_email(page, name, contact_quote):
    # A model sometimes omits even an explicitly labelled professional contact.
    # Accept a literal named contact line as evidence independently of that choice.
    named = re.escape(name)
    labelled = re.findall(
        rf"(?:professional (?:enquiries|inquiries)|business (?:enquiries|inquiries)|contact) (?:for )?{named}\s*[:–—-]\s*(\[contact_\d+\])",
        page["text"],
        flags=re.IGNORECASE,
    )
    markers = set(labelled)
    if (
        name in contact_quote
        and contact_quote in page["text"]
        and len(contact_quote) <= 350
    ):
        markers.update(marker for marker in page["contacts"] if marker in contact_quote)
    emails = {
        page["contacts"][marker] for marker in markers if marker in page["contacts"]
    }
    if len(emails) != 1:
        return None
    email = emails.pop()
    if email.partition("@")[0].lower() in {
        "info",
        "press",
        "support",
        "careers",
        "admin",
        "jobs",
        "editor",
        "noreply",
    }:
        return None
    return email


def collect_findings(findings, pages, requirements):
    prospects = []
    for finding in findings:
        if not (
            0 <= finding.page < len(pages)
            and 0 <= finding.requirement < len(requirements)
        ):
            continue
        page = pages[finding.page]
        name, quote = finding.name.strip(), finding.work_quote.strip()
        if not (
            2 <= len(name) <= 120
            and 15 <= len(quote) <= 600
            and name in page["text"]
            and quote in page["text"]
        ):
            continue
        email = professional_email(page, name, finding.contact_quote.strip())
        item = {
            "source": page["url"],
            "requirement": requirements[finding.requirement],
            "quote": quote,
        }
        # A name alone is ambiguous across sites. Merge cross-page evidence only
        # when both pages give the same person the same published contact.
        person = next(
            (
                p
                for p in prospects
                if p["name"].casefold() == name.casefold()
                and (
                    (email and p["email"] and email.casefold() == p["email"].casefold())
                    or any(w["source"] == page["url"] for w in p["work"])
                )
            ),
            None,
        )
        if person is None:
            person = {"name": name, "email": None, "contact_source": None, "work": []}
            prospects.append(person)
        if email:
            person.update(email=email, contact_source=page["url"])
        if item not in person["work"]:
            person["work"].append(item)
    return prospects


def find_prospects(description, company_id, clients: AiClients, web: BrowsingTools):
    requirements = description["requirements"]
    role = {"title": description["title"], "requirements": requirements}

    def ask(prompt, data, schema):
        return ask_ai(
            clients,
            processing_model(),
            feature="sourcing",
            prompt=prompt,
            text=json.dumps({"opening": role, **data}),
            response_model=schema,
            max_output_tokens=2200,
            company_id=company_id,
            step=prompt.name,
        ).output

    def search(_state):
        query = f"{role['title'][:100]} {' '.join(requirements[:2])[:150]} portfolio projects case study"
        return {"hits": web.search(query)}

    def browse(state):
        hits = state["hits"]
        summaries = [
            mask_contacts(f"{hit['title']} {hit['snippet']}")[0] for hit in hits
        ]
        selection = ask(PAGE_PROMPT, {"results": summaries}, Selection)
        urls = list(
            dict.fromkeys(
                hits[i]["url"] for i in selection.indices if 0 <= i < len(hits)
            )
        )
        return {"pages": web.read(urls[:3])}

    def extract(state):
        pages = []
        for page in state["pages"]:
            text, contacts = mask_contacts(page["text"])
            pages.append({"url": page["url"], "text": text, "contacts": contacts})
        evidence = ask(EVIDENCE_PROMPT, {"pages": [p["text"] for p in pages]}, Evidence)
        return {"prospects": collect_findings(evidence.findings, pages, requirements)}

    graph = StateGraph(SearchState)
    graph.add_node("search", search)
    graph.add_node("browse", browse)
    graph.add_node("extract", extract)
    graph.add_edge(START, "search")
    graph.add_conditional_edges("search", lambda s: "browse" if s["hits"] else END)
    graph.add_conditional_edges("browse", lambda s: "extract" if s["pages"] else END)
    graph.add_edge("extract", END)
    # Retrieved pages and contact mappings stay out of external tracing systems.
    with tracing_context(enabled=False):
        return graph.compile().invoke({"prospects": []})["prospects"]
