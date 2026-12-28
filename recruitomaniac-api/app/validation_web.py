"""Read-only professional research. The model selects observed URLs by number."""

import asyncio
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from app.public_links import bounded_check, check_link
from app.research_activity import Activity
from app.sourcing_web import BrowsingTools, SearchUnavailable, public_page


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.hidden = False
        self.hrefs = []
        self.article = []
        self.heading = []
        self.in_heading = False
        self.inside = False

    def handle_starttag(self, tag, attrs):
        if tag in ("title", "h1"):
            self.in_heading = True
        if tag == "article":
            self.inside = True
        if tag == "a" and not self.hidden and (href := dict(attrs).get("href")):
            self.hrefs.append(href)
        if tag in ("script", "style", "noscript", "svg", "template"):
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in ("title", "h1"):
            self.in_heading = False
        if tag == "article":
            self.inside = False
        if tag in ("script", "style", "noscript", "svg", "template"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)
            if self.in_heading:
                self.heading.append(data)
            if self.inside:
                self.article.append(data)


def browse(html: str):
    # Chromium renders a snapshot only. All network access stays in the
    # DNS-pinned reader, including any subsequent navigation chosen by the model.
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(
            java_script_enabled=False,
            offline=True,
            service_workers="block",
            accept_downloads=False,
        )
        page.route("**/*", lambda route: route.abort())
        page.set_default_timeout(5000)
        page.set_content(
            """<meta http-equiv="Content-Security-Policy"
            content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">"""
            + html
        )
        text = page.locator("body").inner_text()
        hrefs = page.locator("a[href]").evaluate_all(
            "links => links.slice(0,200).map(a => a.getAttribute('href'))"
        )
        return text, hrefs


class ResearchTools:
    def __init__(self, web: BrowsingTools, links: list[dict], activity=None):
        self.activity = activity or Activity(0, lambda stage: None)
        self.web = web
        self.urls: list[str] = []
        self.initial = {}
        self.keywords = set()
        for link in links:
            if link["url"].lower().rstrip("/") in {
                "https://m.sc",
                "https://b.tech",
                "https://m.tech",
                "https://b.sc",
            }:
                continue
            if link["status"] not in ("broken", "skipped"):
                self.add(link["url"], self.initial)
            if len(self.urls) >= 25:
                break

    def add(self, raw, targets):
        if url := public_page(raw):
            if url not in self.urls:
                self.urls.append(url)
            targets[self.urls.index(url)] = url

    def search(self, query):
        # Search results are leads only. A citation requires a separate page read.
        if (
            not query
            or len(query) > 150
            or re.search(r"[@:/]|\d[\d ().+-]{6,}\d", query)
        ):
            return {"error": "Use short professional terms without contact details."}
        if not self.activity.reserve_search():
            return {"error": "Search budget exhausted. Use known targets."}
        try:
            hits = self.web.search(query)
        except (SearchUnavailable, KeyError, TypeError):
            return {"error": "Search unavailable"}
        targets = {}
        leads = {}
        for hit in hits:
            self.add(hit["url"], targets)
            if hit.get("title") and hit["url"] in self.urls:
                leads[self.urls.index(hit["url"])] = [hit["title"], hit["snippet"]]
        return {"targets": targets, **({"leads": leads} if leads else {})}

    def navigation(self, base, hrefs):
        targets = {}

        def rank(href):
            terms = set(re.findall(r"\w+", href.lower()))
            return len(terms & self.keywords) + bool(
                terms
                & {
                    "publications",
                    "portfolio",
                    "projects",
                    "work",
                    "about",
                    "research",
                    "readme",
                    "awards",
                    "certifications",
                }
            )

        for href in sorted(dict.fromkeys(hrefs), key=rank, reverse=True):
            if not href or href.startswith("#"):
                continue
            try:
                url = urljoin(base, href)
                if url != base:
                    self.add(url, targets)
            except ValueError:
                continue
            if len(targets) >= 15:
                break
        return targets

    def visit(self, tool, target):
        if not 0 <= target < len(self.urls):
            return {"error": "Select an existing target number"}
        url = self.urls[target]
        if tool == "check":
            return check_link(url)
        document = {}
        status = asyncio.run(bounded_check(url, document=document))
        if not document or not public_page(document["url"]):
            return {"error": "No readable document", **status}
        text = document["body"]
        targets = {}
        if document["html"]:
            if tool == "browse":
                try:
                    text, hrefs = browse(text)
                except BrowserError:
                    return {"error": "Browser unavailable. Try read instead."}
            else:
                parser = Article()
                try:
                    parser.feed(text)
                except (ValueError, AssertionError):
                    return {"error": "Unreadable HTML"}
                # Prefer substantive article content to navigation chrome.
                article = " ".join(parser.article)
                text = (
                    " ".join(parser.heading + [article])
                    if len(article) > 500
                    else " ".join(parser.text)
                )
                hrefs = parser.hrefs
            targets = self.navigation(document["url"], hrefs)
        text = " ".join(text.split())[:50000]
        if not text:
            return {"error": "No readable text"}
        return {"url": document["url"], "text": text, "targets": targets}
