# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.55,<2"]
# ///
"""Exercise a historical CV, live activity, citations and retry on localhost:3000."""

from playwright.sync_api import expect, sync_playwright


def run():
    report = {"status": "done", "links": [], "research": None}

    def retry(route):
        assert route.request.method == "POST"
        report["research"] = {
            "status": "running",
            "stage": "read",
            "actions": ["search", "read"],
            "action_limit": 30,
            "search_limit": 10,
            "searches": 2,
            "plan": ["Moon Orchard"],
            "events": [
                {"tool": "search", "number": 0, "outcome": "3 results"},
                {
                    "tool": "read",
                    "domain": "books.example",
                    "number": 1,
                    "outcome": "175 characters read",
                },
            ],
        }
        route.fulfill(status=204)

    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 850})
        page.route(
            "**/recruiter/candidates/demo",
            lambda route: route.fulfill(
                json={"name": "Mira Quill", "job_id": "test", "status": "new"}
            ),
        )
        page.route(
            "**/demo/profile",
            lambda route: route.fulfill(
                json={"profile_status": "done", "profile": None}
            ),
        )
        page.route(
            "**/demo/processing",
            lambda route: route.fulfill(
                json={"phase": "complete", "finished": True, "completed_steps": 4}
            ),
        )
        page.route("**/demo/link-validation", lambda route: route.fulfill(json=report))
        page.route("**/demo/claim-validation/retry", retry)
        page.goto("http://localhost:3000/dashboard/candidates/demo")
        page.get_by_role("button", name="Validate claims").click()
        expect(page.get_by_text("2 of 30 tool calls", exact=False)).to_be_visible()
        expect(page.get_by_text("1 · Web search")).to_be_visible()
        expect(page.get_by_text("175 characters read")).to_be_visible()
        expect(page.get_by_text("2 / 10")).to_be_visible()
        page.get_by_text("Investigation plan", exact=False).click()
        expect(page.get_by_text("Moon Orchard", exact=True)).to_be_visible()
        report["research"].update(
            status="done",
            report={
                "summary": "Public evidence available.",
                "findings": [
                    {
                        "claim": "I illustrated Moon Orchard.",
                        "status": "self_published",
                        "reason": "Publisher credit.",
                        "citations": [
                            {
                                "url": "https://books.example/moon",
                                "quote": "Moon Orchard",
                                "identity_quote": "Mira Quill",
                                "identity_url": "https://books.example/mira",
                                "linked": True,
                            }
                        ],
                        "question": "How did you choose the palette?",
                    }
                ],
            },
        )
        expect(page.get_by_text("Self-published evidence", exact=True)).to_be_visible(
            timeout=9000
        )
        expect(page.get_by_text("How did you choose the palette?")).to_be_visible()
        expect(
            page.get_by_role("link", name="https://books.example/moon", exact=False)
        ).to_have_attribute("rel", "noopener noreferrer")
        expect(
            page.get_by_role("link", name="Linked profile", exact=False)
        ).to_have_attribute("href", "https://books.example/mira")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        page.get_by_role("button", name="Validate again").click()
        expect(page.get_by_text("2 of 30 tool calls", exact=False)).to_be_visible()
        report["research"].update(status="failed", error="Research interrupted.")
        expect(page.get_by_role("button", name="Retry validation")).to_be_visible(
            timeout=9000
        )
        expect(page.get_by_text("No web links found in the CV.")).to_be_visible()
        browser.close()


if __name__ == "__main__":
    run()
