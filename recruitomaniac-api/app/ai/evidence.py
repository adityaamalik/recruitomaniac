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
        if (
            name
            and page.get("from_cv")
            and (
                match := re.search(
                    r"(?<!\w)" + re.escape(name) + r"(?!\w)", page["text"], re.IGNORECASE
                )
            )
        ):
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
            for key in ("observation", "url", "passages", "attribution", "from_cv")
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
