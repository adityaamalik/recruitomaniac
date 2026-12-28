"""Build a compact, numbered view of actual passages. Search snippets stay separate."""

import re
from urllib.parse import urlsplit


def terms(text):
    return set(re.findall(r"\w{4,}", text.casefold()))


def passages(text, keywords, limit):
    # Stable offsets let citations refer to source text without copying it from memory.
    parts = {}
    start = 0
    while start < len(text):
        end = min(start + 420, len(text))
        if end < len(text):
            end = (
                max(
                    text.rfind(". ", start + 240, end) + 1,
                    text.rfind(" ", start + 380, end),
                    0,
                )
                or end
            )
        parts[f"p{start}"] = text[start:end].strip()
        start = end
    return dict(
        sorted(
            parts.items(), key=lambda pair: len(terms(pair[1]) & keywords), reverse=True
        )[:limit]
    )


def account_link(profile, source):
    """Only trust an exact account namespace or an explicit same-site portfolio link."""
    a, b = urlsplit(profile["url"]), urlsplit(source["url"])
    if a.scheme != "https" or a.netloc != b.netloc or b.scheme != "https":
        return False
    if a.hostname == "github.com":
        user = a.path.strip("/")
        path = b.path.strip("/").split("/")
        return bool(
            re.fullmatch(r"[a-zA-Z0-9-]+", user)
            and len(path) == 2
            and path[0] == user
            and re.fullmatch(r"[a-zA-Z0-9_.-]+", path[1])
        )
    return source["url"] in profile.get("targets", {}).values() and source.get(
        "from_cv"
    )


def inventory(history, name, keywords):
    pages = [o for o in history if o.get("text")]
    profiles = []
    for page in pages:
        if name and (
            match := re.search(
                r"(?<!\w)" + re.escape(name) + r"(?!\w)", page["text"], re.IGNORECASE
            )
        ):
            page["identity"] = match.group()
            if page.get("from_cv"):
                profiles.append((page, match.group()))
    for page in pages:
        page["passages"] = passages(
            page["text"], keywords, max(2, min(9, 48 // len(pages)))
        )
        for profile, identity in profiles:
            if profile is not page and account_link(profile, page):
                page["attribution"] = {"url": profile["url"], "name": identity}
                break
    return [
        {
            key: page[key]
            for key in (
                "observation",
                "url",
                "passages",
                "identity",
                "attribution",
                "from_cv",
            )
            if key in page
        }
        for page in pages
    ]


def planning_view(history, keywords):
    # Avoid resending every page body to the model on every decision.
    view = []
    for item in history:
        summary = {
            k: v
            for k, v in item.items()
            if k not in ("text", "targets", "passages", "attribution")
        }
        if "text" in item:
            summary["sample"] = list(passages(item["text"], keywords, 1).values())
        if item.get("targets"):
            summary["targets"] = dict(list(item["targets"].items())[:6])
        view.append(summary)
    return view


def section_heading(value):
    return value.strip().rstrip(":").casefold() in {
        "summary",
        "professional summary",
        "experience",
        "work experience",
        "education",
        "projects",
        "skills",
        "certifications",
        "languages",
        "references",
        "contact",
    }


def cv_claims(cv, priorities):
    # Number exact CV passages before inference. Join wrapped bullet lines while
    # keeping separate headings and projects independently addressable.
    claims = []
    for line in cv.splitlines():
        raw = line.strip()
        value = raw.lstrip("•-–\x7f ").strip()
        if (
            not value
            or section_heading(value)
            or "@" in value
            or re.search(r"\d[\d ()+-]{7,}\d", value)
        ):
            continue
        if (
            claims
            and value == raw
            and value[0].islower()
            and len(claims[-1]) + len(value) < 600
        ):
            claims[-1] += " " + value
        elif len(value) >= 5:
            claims.append(value)
    return list(dict.fromkeys([*priorities, *claims]))


def evidence_table(pages, name):
    # Only give the reporter passages with an observable identity route.
    table = []
    for page in pages:
        identity = page.get("attribution", {}).get("name") or page.get("identity")
        if not identity or not name:
            continue
        for key, text in page["passages"].items():
            table.append(
                {
                    "id": len(table),
                    "observation": page["observation"],
                    "key": key,
                    "url": page["url"],
                    "text": text,
                    "identity": identity,
                    "profile": page.get("attribution", {}).get("url"),
                }
            )
    return table


def overlap(claim, excerpt, name):
    """Rank plausible passages, excluding the person's name and generic CV language."""
    # A shared hosting domain or account handle is not evidence of shared work.
    claim = re.sub(r"(?:https?://|www\.|[\w.-]+\.[a-zA-Z]{2,}/)\S+", "", claim).strip()
    if not claim:
        return 0
    generic = terms(
        "this that with from work project built made designed developed created used using worked over into their about through other system software application every github linkedin"
    )
    # In a CV heading such as "Acme Ltd · Python, SQL", a matching stack
    # alone says nothing about work for the named organization.
    if " · " in claim:
        heading = claim.split(" · ")[0]
        if terms(heading) and not (terms(heading) - generic) & terms(excerpt):
            return 0
    shared = (terms(claim) & terms(excerpt)) - terms(name or "") - generic
    # Short distinctive phrases and uncommon product names can be sufficient
    # for retrieval. The model still has to evaluate actual attribution.
    if len(shared) >= 2 or any(len(term) >= 8 for term in shared):
        return len(shared)
    if shared and len(terms(claim) - generic) <= 2:
        return 1
    if len(claim.strip()) >= 4 and claim.casefold() in excerpt.casefold():
        return 1
    return 0


def relevant_ids(claim, table, name):
    ranked = [(overlap(claim, row["text"], name), row["id"]) for row in table]
    return [idx for score, idx in sorted(ranked, reverse=True) if score][:5]
