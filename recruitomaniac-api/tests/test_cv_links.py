import asyncio
from io import BytesIO
from unittest.mock import AsyncMock

import dns.asyncresolver
import dns.resolver
import httpx
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link

from app import public_links
from app.cv_links import extract_links
from evaluations.pdf_fixture import make_pdf


def linked_pdf():
    pdf = make_pdf(
        b"BT /F1 10 Tf 10 100 Td (See github.com/example and me@example.org.) Tj ET",
        b"BT /F1 10 Tf 10 100 Td (Project portfolio) Tj ET",
    )
    writer = PdfWriter(clone_from=PdfReader(BytesIO(pdf)))
    for uri in (
        "https://github.com/example#work",
        "mailto:me@example.org",
        "https://portfolio.example/demo",
    ):
        writer.add_annotation(1, Link(rect=(10, 90, 150, 110), url=uri))
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_annotations_and_text_share_original_pages():
    assert extract_links(linked_pdf()) == [
        {"url": "https://github.com/example", "pages": [1, 2], "status": "pending"},
        {"url": "https://portfolio.example/demo", "pages": [2], "status": "pending"},
    ]


@pytest.mark.parametrize(
    "code,status",
    [
        (200, "working"),
        (404, "broken"),
        (410, "broken"),
        (400, "unverified"),
        (414, "unverified"),
        (302, "unverified"),
        (403, "unverified"),
        (429, "unverified"),
        (503, "unverified"),
    ],
)
def test_observed_status(monkeypatch, code, status):
    monkeypatch.setattr(
        public_links, "fetch_status", AsyncMock(return_value=(code, None))
    )
    result = public_links.check_link("https://1.1.1.1/")
    assert result == {"status": status, "detail": f"HTTP {code}"}


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://[::1]/",
        "mailto:me@example.org",
        "https://user:password@example.org/",
        "http://1.1.1.1:8080/",
    ],
)
def test_excluded_destinations_do_not_connect(monkeypatch, url):
    monkeypatch.setattr(
        public_links, "fetch_status", lambda *a: pytest.fail("unexpected connection")
    )
    assert public_links.check_link(url)["status"] == "skipped"


def test_rechecks_redirect_destination(monkeypatch):
    calls = []

    async def request(url, address):
        calls.append(address)
        return 302, "http://127.0.0.1/"

    monkeypatch.setattr(public_links, "fetch_status", request)
    assert public_links.check_link("https://1.1.1.1/")["status"] == "skipped"
    assert calls == ["1.1.1.1"]


def test_missing_domain(monkeypatch):
    async def missing(*args, **kwargs):
        raise dns.resolver.NXDOMAIN

    monkeypatch.setattr(dns.asyncresolver, "resolve_name", missing)
    assert public_links.check_link("https://missing.example/")["status"] == "broken"


def test_email_is_ignored_even_when_it_uses_the_same_domain_as_a_bare_portfolio():
    pdf = make_pdf(
        b"BT /F1 10 Tf 10 100 Td (art.photography/work artist@art.photography) Tj ET"
    )
    assert [r["url"] for r in extract_links(pdf)] == ["https://art.photography/work"]


def test_mixed_dns_results_skip_the_request(monkeypatch):
    class Answers:
        def addresses(self):
            return ["1.1.1.1", "127.0.0.1"]

    monkeypatch.setattr(
        dns.asyncresolver, "resolve_name", AsyncMock(return_value=Answers())
    )
    monkeypatch.setattr(
        public_links, "fetch_status", lambda *a: pytest.fail("unexpected connection")
    )
    assert public_links.check_link("https://profile.example")["status"] == "skipped"


def test_public_redirect_rechecks_and_pins_each_destination(monkeypatch):
    resolved, connected = [], []

    async def resolve(host):
        resolved.append(host)
        return ["1.1.1.1" if host == "first.example" else "8.8.8.8"]

    async def request(url, address):
        connected.append((url.host, address))
        return (
            (302, "https://second.example/portfolio")
            if len(connected) == 1
            else (200, None)
        )

    monkeypatch.setattr(public_links, "public_addresses", resolve)
    monkeypatch.setattr(public_links, "fetch_status", request)
    assert public_links.check_link("https://first.example/")["status"] == "working"
    assert resolved == ["first.example", "second.example"]
    assert connected == [("first.example", "1.1.1.1"), ("second.example", "8.8.8.8")]


def test_connection_timeout_tries_next_address(monkeypatch):
    fetch = AsyncMock(side_effect=[httpx.ConnectTimeout("timeout"), (200, None)])
    monkeypatch.setattr(
        public_links, "public_addresses", AsyncMock(return_value=["1.1.1.1", "8.8.8.8"])
    )
    monkeypatch.setattr(public_links, "fetch_status", fetch)
    assert public_links.check_link("https://profile.example")["status"] == "working"
    assert [call.args[1] for call in fetch.await_args_list] == ["1.1.1.1", "8.8.8.8"]


def test_deadline_cancels_outstanding_fetch(monkeypatch):
    closed = []

    async def wait_for_response(*args):
        try:
            await asyncio.sleep(10)
        finally:
            closed.append(True)

    monkeypatch.setattr(public_links, "LINK_TIMEOUT", 0.02)
    monkeypatch.setattr(public_links, "fetch_status", wait_for_response)
    assert public_links.check_link("https://1.1.1.1") == {
        "status": "unverified",
        "detail": "Check timed out",
    }
    assert closed == [True]


def test_degree_abbreviations_are_not_websites():
    pdf = make_pdf(b"BT /F1 10 Tf 10 100 Td (M.Sc B.Tech portfolio.example.com) Tj ET")
    assert [row["url"] for row in extract_links(pdf)] == [
        "https://portfolio.example.com"
    ]
