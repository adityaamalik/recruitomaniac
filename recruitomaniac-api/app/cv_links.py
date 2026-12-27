"""Find visible and clickable web links, keeping their original CV page numbers."""

from functools import cache
from importlib.resources import files
from io import BytesIO
from urllib.parse import urljoin

import httpx
from linkify_it import LinkifyIt
from pypdf import PdfReader

from app.cv_text import CvTextError


@cache
def domain_suffixes() -> list[str]:
    # The packaged public suffix list also covers bare domains like name.photography.
    # Load it offline; a CV must never control how URL recognition is configured.
    data = (
        files("tld")
        .joinpath("res", "effective_tld_names.dat.txt")
        .read_text(encoding="utf-8")
    )
    registry, _, _ = data.partition("// ===END ICANN DOMAINS===")
    return sorted(
        {
            entry.rsplit(".", 1)[-1]
            for entry in registry.splitlines()
            if entry and not entry.startswith("//")
        },
        reverse=True,
    )


def extract_links(pdf: bytes) -> list[dict]:
    recognizer = LinkifyIt().tlds(domain_suffixes(), keep_old=True)
    links: dict[str, set[int]] = {}

    def add(raw, number):
        if not isinstance(raw, str):
            return
        try:
            url = httpx.URL(raw.strip())
            if url.scheme in ("https", "http") and url.host and not url.userinfo:
                key = str(url.copy_with(fragment=None))
                links.setdefault(key, set()).add(number)
        except (httpx.InvalidURL, ValueError):
            return

    try:
        with PdfReader(
            BytesIO(pdf), strict=True, root_object_recovery_limit=0
        ) as reader:
            uri_config = reader.root_object.get("/URI")
            base = uri_config.get_object().get("/Base", "") if uri_config else ""
            for number, page in enumerate(reader.pages, 1):
                for match in recognizer.match(page.extract_text()) or []:
                    if match.schema in ("http:", "https:"):
                        add(match.url, number)
                    elif match.schema == "":
                        add("https://" + match.raw, number)
                    elif match.schema == "//":
                        add("https:" + match.raw, number)
                for ref in page.annotations or []:
                    annotation = ref.get_object()
                    if annotation.get("/Subtype") != "/Link" or not annotation.get(
                        "/A"
                    ):
                        continue
                    action = annotation["/A"]
                    uri = action.get("/URI")
                    if action.get("/S") != "/URI" or not isinstance(uri, str):
                        continue
                    if base:
                        uri = urljoin(base, uri)
                    elif uri.startswith("//"):
                        uri = "https:" + uri
                    elif ":" not in uri:
                        matches = recognizer.match(uri) or []
                        if (
                            len(matches) == 1
                            and matches[0].raw == uri
                            and matches[0].schema == ""
                        ):
                            uri = "https://" + uri
                    add(uri, number)
    except Exception as error:
        raise CvTextError("Could not read links from the stored PDF.") from error
    return [
        {"url": url, "pages": sorted(pages), "status": "pending"}
        for url, pages in links.items()
    ]
