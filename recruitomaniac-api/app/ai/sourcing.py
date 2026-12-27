"""A bounded graph discovers pages, chooses what to browse, and checks its citations."""

import json
import logging
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel

from app.ai.client import AiClients, ask_ai, load_prompt
from app.ai.runtime import processing_model
from app.sourcing_web import BrowsingTools, NoReadablePages

EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
logger = logging.getLogger(__name__)
PAGE_PROMPT = load_prompt("sourcing_pages", 2)
EVIDENCE_PROMPT = load_prompt("sourcing_evidence", 2)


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
    rounds: int
    seen: set[str]
    any_readable: bool
    read_failed: bool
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
    if contact_quote and len(contact_quote) <= 350 and contact_quote in page["text"]:
        # A quotation may mention several people. Require the address to follow
        # this person's name directly or through an explicit contact label.
        markers.update(
            re.findall(
                rf"(?<!\w){named}(?!\w)\s*(?:[:(<>–—|-]\s*)?"
                rf"(?:(?:e-?mail|contact|can be reached at)\s*:?\s*)?(\[contact_\d+\])",
                contact_quote,
                flags=re.IGNORECASE,
            )
        )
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


def discovery_queries(description: dict) -> list[str]:
    title = description["title"]
    # People often publish projects under their field, without a hiring level in their bio.
    field = re.sub(
        r"\b(junior|jr\.?|entry[- ]level|senior|sr\.?)\b",
        " ",
        title,
        flags=re.IGNORECASE,
    )
    location = description.get("location", "").strip()
    subject = " ".join(f"{field[:80]} {location[:80]}".split())
    technical = re.search(
        r"\b(github|software|devops|machine learning|programming|developer)\b",
        " ".join([title, *description["requirements"]]),
        re.IGNORECASE,
    )
    early_career = re.search(
        r"\b(junior|jr|entry[- ]level|graduate|intern)\b", title, re.IGNORECASE
    )
    work_source = (
        "site:github.io projects" if technical else "personal website authored projects"
    )
    last_source = (
        "graduate student thesis projects"
        if early_career
        else "author project case study"
    )
    return [
        f"{subject} {work_source}",
        f"{subject} personal portfolio my work",
        f"{subject} {last_source}",
    ]


def find_prospects(description, company_id, clients: AiClients, web: BrowsingTools):
    requirements = description["requirements"]
    role = {key: description.get(key) for key in ("title", "location", "work_mode")}
    role["requirements"] = dict(enumerate(requirements))
    queries = discovery_queries(description)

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

    def search(state):
        index = state["rounds"]
        hits = [
            hit for hit in web.search(queries[index]) if hit["url"] not in state["seen"]
        ]
        logger.info("Sourcing search %d returned %d new sources", index + 1, len(hits))
        return {
            "rounds": index + 1,
            "hits": hits,
            "seen": state["seen"].union(hit["url"] for hit in hits),
        }

    def browse(state):
        hits = state["hits"]
        summaries = [
            mask_contacts(f"{hit['title']} {hit['snippet']}")[0] for hit in hits
        ]
        selection = ask(PAGE_PROMPT, {"results": dict(enumerate(summaries))}, Selection)
        urls = list(
            dict.fromkeys(
                hits[i]["url"] for i in selection.indices if 0 <= i < len(hits)
            )
        )[:3]
        try:
            pages = web.read(urls)
        except NoReadablePages:
            return {"pages": [], "read_failed": True}
        logger.info(
            "Sourcing search %d selected %d sources and read %d",
            state["rounds"],
            len(urls),
            len(pages),
        )
        return {"pages": pages, "any_readable": state["any_readable"] or bool(pages)}

    def extract(state):
        pages = []
        for page in state["pages"]:
            text, contacts = mask_contacts(page["text"])
            pages.append({"url": page["url"], "text": text, "contacts": contacts})
        evidence = ask(
            EVIDENCE_PROMPT,
            {"pages": {i: p["text"] for i, p in enumerate(pages)}},
            Evidence,
        )
        return {"prospects": collect_findings(evidence.findings, pages, requirements)}

    graph = StateGraph(SearchState)
    graph.add_node("search", search)
    graph.add_node("browse", browse)
    graph.add_node("extract", extract)
    graph.add_edge(START, "search")

    def retry_or_finish(state):
        if state["rounds"] < len(queries):
            return "search"
        if state["read_failed"] and not state["any_readable"]:
            raise NoReadablePages(
                "The selected sources could not be read. Try another search."
            )
        return END

    graph.add_conditional_edges(
        "search", lambda s: "browse" if s["hits"] else retry_or_finish(s)
    )
    graph.add_conditional_edges(
        "browse", lambda s: "extract" if s["pages"] else retry_or_finish(s)
    )
    graph.add_conditional_edges(
        "extract", lambda s: END if s["prospects"] else retry_or_finish(s)
    )
    # Retrieved pages and contact mappings stay out of external tracing systems.
    with tracing_context(enabled=False):
        result = graph.compile().invoke(
            {
                "prospects": [],
                "rounds": 0,
                "seen": set(),
                "any_readable": False,
                "read_failed": False,
            }
        )
    return result["prospects"]
