"""Public search and page reading through Tavily. Only search results can be read."""

from ipaddress import ip_address

import httpx

from app.config import settings
from app.public_links import is_web_url


class SearchUnavailable(RuntimeError):
    """Contains only messages that are safe to show to recruiters."""


class NoReadablePages(SearchUnavailable):
    """Extraction succeeded but none of the selected pages could be read."""


def public_page(value: str) -> str | None:
    try:
        url = httpx.URL(value)
        if not is_web_url(url) or url.port is not None or len(value) > 2048:
            return None
        host = url.host.rstrip(".").lower()
        if "." not in host or host.endswith(
            (".localhost", ".local", ".internal", ".home.arpa")
        ):
            return None
        try:
            ip_address(host)
        except ValueError:
            return str(url.copy_with(fragment=None))
    except (ValueError, httpx.InvalidURL):
        pass
    return None


class BrowsingTools:
    def __init__(self, client: httpx.Client):
        self.client = client

    def request(self, tool: str, **payload) -> list:
        key = settings.tavily_api_key
        headers = (
            {"Authorization": f"Bearer {key.get_secret_value()}"}
            if key
            else {"X-Tavily-Access-Mode": "keyless"}
        )
        try:
            response = self.client.post(
                f"https://api.tavily.com/{tool}", json=payload, headers=headers
            )
            if response.status_code in (429, 432, 433):
                raise SearchUnavailable(
                    "The web search quota is exhausted. Try again later."
                )
            response.raise_for_status()
            results = response.json().get("results")
            if not isinstance(results, list):
                raise SearchUnavailable(
                    "The web search service returned an unreadable response."
                )
            return results
        except (httpx.HTTPError, ValueError, AttributeError) as error:
            raise SearchUnavailable(
                "The web search service is unavailable. Check its configuration and retry."
            ) from error

    def search(self, query: str) -> list[dict]:
        hits = {}
        for result in self.request(
            "search", query=query, max_results=6, search_depth="basic"
        ):
            url = public_page(result["url"])
            if url:
                hits[url] = {
                    "url": url,
                    "title": result["title"][:180],
                    "snippet": result["content"][:350],
                }
        return list(hits.values())[:6]

    def read(self, urls: list[str]) -> list[dict]:
        if not urls:
            return []
        pages = []
        for result in self.request("extract", urls=urls, extract_depth="basic"):
            url = public_page(result["url"])
            content = result.get("raw_content")
            if url in urls and isinstance(content, str) and content.strip():
                text = " ".join(content.split())
                # Keep the contact section commonly found at the end of a portfolio.
                if len(text) > 6000:
                    text = text[:4500] + " […] " + text[-1500:]
                pages.append({"url": url, "text": text})
        if not pages:
            raise NoReadablePages(
                "The selected sources could not be read. Try another search."
            )
        return pages
