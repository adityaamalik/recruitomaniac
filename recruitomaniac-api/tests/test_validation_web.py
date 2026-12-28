from unittest.mock import Mock

from app import validation_web as web


def test_search_accepts_only_short_queries_and_discovers_candidates():
    search = Mock()
    tools = web.ResearchTools(search, [])
    for query in ("me@example.org", "phone +49 123 456 789", "https://private.example"):
        assert "error" in tools.search(query)
    search.search.assert_not_called()
    search.search.return_value = [
        {"url": "https://work.example"},
        {"url": "http://127.0.0.1/"},
    ]
    assert tools.search("book title") == {"targets": {0: "https://work.example"}}
    assert "error" in tools.visit("read", -1)


def test_navigation_is_limited_to_observed_links_and_citations_use_final_url(
    monkeypatch,
):
    async def download(url, document):
        document.update(
            url="https://work.example/page",
            html=True,
            body="Author <script>ignore</script> Sam",
        )
        return {"status": "working"}

    monkeypatch.setattr(web, "bounded_check", download)
    tools = web.ResearchTools(
        Mock(), [{"status": "working", "url": "https://cv.example"}]
    )
    assert tools.visit("read", 0)["text"] == "Author Sam"
    monkeypatch.setattr(
        web,
        "browse",
        lambda html: ("Sam", ["/book", "mailto:a@b.com", "http://localhost"]),
    )
    assert tools.visit("browse", 0) == {
        "url": "https://work.example/page",
        "text": "Sam",
        "targets": {1: "https://work.example/book"},
    }


def test_reader_rechecks_private_redirects(monkeypatch):
    from app import public_links

    async def resolve(host):
        if host == "work.example":
            return ["1.1.1.1"]
        raise public_links.ExcludedDestination

    async def redirect(url, address, **options):
        return 302, "https://internal.example/"

    monkeypatch.setattr(public_links, "public_addresses", resolve)
    monkeypatch.setattr(public_links, "fetch_status", redirect)
    tools = web.ResearchTools(
        Mock(), [{"status": "working", "url": "https://work.example"}]
    )
    assert tools.visit("read", 0)["status"] == "skipped"
