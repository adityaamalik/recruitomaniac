"""Find visible and clickable web links, keeping their original CV page numbers."""

from io import BytesIO

import httpx
from linkify_it import LinkifyIt
from pypdf import PdfReader

from app.cv_text import CvTextError


def extract_links(pdf: bytes) -> list[dict]:
    recognizer = LinkifyIt().tlds(
        [
            "dev",
            "app",
            "tech",
            "design",
            "cloud",
            "engineering",
            "studio",
            "portfolio",
            "xyz",
        ],
        keep_old=True,
    )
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
            for number, page in enumerate(reader.pages, 1):
                for match in recognizer.match(page.extract_text()) or []:
                    if match.schema in ("http:", "https:"):
                        add(match.url, number)
                    elif match.schema == "":
                        add("https://" + match.raw, number)
                    elif match.schema == "//":
                        add("https:" + match.raw, number)
                for ref in page.get("/Annots", []):
                    annotation = ref.get_object()
                    if annotation.get("/Subtype") == "/Link":
                        action = annotation.get("/A")
                        if action and action.get_object().get("/S") == "/URI":
                            add(action.get_object().get("/URI"), number)
    except Exception as error:
        raise CvTextError("Could not read links from the stored PDF.") from error
    return [
        {"url": url, "pages": sorted(pages), "status": "pending"}
        for url, pages in links.items()
    ]
