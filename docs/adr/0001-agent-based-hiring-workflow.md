# Agent-based hiring workflow

**Status** — Accepted target architecture. The recruiter dashboard uses the requirements agent to turn a brief into a draft, with one optional round of questions. The opt-in CV analysis agent, post-match link and claim validation and recruiter-initiated prospect discovery are implemented.

By default, the Python backend runs a fixed sequence of model calls for CV profiling and matching. In the target design, specialist agents can choose among tools for a particular task. The workflow records progress, routes results between agents, and pauses for hiring decisions. The model strategy remains Qwen via Ollama locally and Gemini in the hosted app.

## Who enters screening

A **prospect** is someone the sourcing agent identifies for a published opening. Sourcing widens the pool of people invited to apply. The first release shows discoveries on the recruiter dashboard. Automatic email invitations to the opening are a later stage.

Prospects and applications have separate records and recruiter views. Sending an invitation, receiving a reply, or opening the link leaves the person in the prospect pool for that opening. **Submitting the application through the portal starts screening.** From that point, a sourced applicant goes through the same CV analysis, matching criteria, and hiring-manager review as someone who found the opening independently. Sourcing history is outreach information and has no weight in the match score.

## Workflow

```mermaid
flowchart TD
    brief["Recruiter provides hiring brief"] --> req["Requirements agent drafts mandate and JD"]
    req --> opening["Recruiter approves and publishes opening"]
    opening --> direct["Candidate finds opening"]
    opening --> source["Sourcing agent identifies prospects"]
    source --> prospects["Recruiter dashboard shows cited public work"]
    prospects -.-> invite["Planned automatic email invitation"]
    invite -->|"Prospect chooses to apply"| apply["Candidate submits portal application"]
    direct --> apply
    apply --> cv["CV analysis agent builds a profile with page references"]
    cv --> match["Matching assistant assesses each requirement"]
    match --> links["Check public web links in the CV"]
    links --> research["Validation agent investigates professional claims"]
    match --> review["Recruiter reviews profile, evidence and match"]
    links -.->|"Findings appear as available"| review
    review --> shortlist{"Hiring manager decision"}
    shortlist -->|"Hold or close"| record["Record decision"]
    shortlist -->|"Shortlist"| schedule["Scheduling agent finds interview slots"]
    schedule --> email["Communication agent requests availability"]
    email --> book["Candidate selects a slot and booking is confirmed"]
    book --> interview["Interview assistant transcribes with consent and summarizes"]
    interview --> nextRound{"Hiring manager reviews round"}
    nextRound -->|"Another round"| schedule
    nextRound -->|"Hold or close"| record
    nextRound -->|"Prepare offer"| offer["Communication agent drafts offer from approved terms"]
    offer --> approval["Authorized person approves offer before sending"]
```

## Agent responsibilities and tools

| Agent | Tools and responsibility |
|---|---|
| Requirements | Read the role brief, ask clarifying questions, and draft the job description and requirements for recruiter approval. |
| Sourcing | Search the web, choose public pages to read, and record cited work against a published opening. Initial email outreach is planned. |
| CV analysis | Read extracted PDF text by page, revisit ambiguous passages, and validate a structured profile with evidence references. |
| Validation | After a successful job match, collect web links from the original PDF and check their availability. Record source pages and HTTP or DNS outcomes. Investigate professional claims against public evidence and cite the sources. The recruiter sees a separate report and owns the hiring decision. |
| Matching | Read the complete JD and stored profile. The model estimates fit and explains required and optional qualifications. Python checks quote sources and score bounds. |
| Scheduling | Read availability, propose slots, recheck availability, and confirm a booking for the correct interview round. |
| Communication | Send availability requests and confirmations, draft offers using approved terms, and send an offer after approval. |
| Interview assistant | Transcribe with participant consent and produce a recruiter summary grounded in the conversation. |

## Decision boundaries

The workflow owns stage transitions and records agent actions, tool outcomes, and pending approvals so the recruiter can see what has completed and what is waiting. The hiring manager owns shortlisting, additional rounds, and the decision to prepare an offer. Automatic sourcing outreach grants permission to invite someone to apply. Offer approval remains a separate human decision.

The first validation step uses a deterministic LangGraph workflow for extraction and HTTP checks. It needs no model call. New matches queue automatically and recruiters can request a check on older matches. The worker checks public HTTP and HTTPS destinations on standard ports, including redirects. Missing pages or domains are marked broken. A destination outside the public-address or standard-port policy is marked skipped. Restricted responses, timeouts, redirect loops and other inconclusive responses are marked unverified. A single 12-second deadline covers DNS and every request for one link. Email addresses are ignored.

A second worker runs a LangGraph research loop. The model chooses public search, text reading, browser navigation, link checks or early completion. The model ranks professional claims and initial sources before choosing follow-up actions. Python allows 30 actions per run and reserves at most 10 Tavily searches per CV record across retries. It restricts navigation to observed links and checks the provenance of CV phrases and numbered web passages. A named profile can establish an account connection to a public project while leaving individual contributions unconfirmed. Search results are leads only. The worker records tool names, minimized destinations and outcomes, then stores the cited report alongside private link checks. Missing evidence is inconclusive. The human reviewer assesses identity, context and conclusions. No score or application status changes.

The CV analysis pilot uses LangGraph inside the existing profile worker. The agent can inspect a page, search the current document, and submit for extraction. It records the tool outcome and page numbers in the application’s AI history. Queries, excerpts and graph state stay out of that history.

In this pilot, page references establish where a reported skill literally occurs. Python verifies them against the original pages. Work history and qualifications are extracted as structured fields. Evidence references for those fields are future work. Framework choices for other agents, external integrations and the remaining delivery sequence are open.


## Sourcing pilot

A recruiter selects an opening in **Dashboard → select a job → Potential candidates** and starts a search. Discovery uses the opening’s published location and role to search for public work. If the first search yields no cited prospects, the graph tries other sources such as personal portfolios and graduate projects. It stops at the first supported result set or after three queries. Each round considers up to six new result summaries, skips URLs already considered, and lets Qwen locally or Gemini on a hosted deployment select up to three pages for Tavily Extract. After each successful page read, a model call proposes named prospects, excerpts and requirement references. The backend checks names and citations against the retrieved text and resolves cited contact markers to published emails. Each source link lets the recruiter assess attribution and relevance. An empty result means the checked pages yielded insufficient evidence.

Each opening keeps one company-private report. A successful refresh replaces the previous results. Failures retain the last complete report, and interrupted searches can be restarted when the claim expires. Prospects enter screening only by submitting the normal application. Searching sends no invitations.

Tavily supports rate-limited keyless searches locally. A server-side `TAVILY_API_KEY` selects an account quota. For hosted setups, `HOSTED_SOURCING_ENABLED` controls access to the feature.
