# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.55,<2"]
# ///
"""Exercise old and new match reports with the UI running on localhost:3000."""

from playwright.sync_api import expect, sync_playwright


def run():
    report = {
        "profile_status": "done",
        "status": "done",
        "stale": True,
        "result": {
            "score": 50,
            "summary": "One of two requirements supported.",
            "findings": [
                {"requirement": "SQL", "supported": True, "evidence": ["sql"]},
                {"requirement": "Kafka", "supported": False, "evidence": []},
            ],
        },
    }

    def refresh(route):
        report.update(
            stale=False,
            result={
                "score": 76,
                "summary": "Ingestion experience, with a gap in operations.",
                "findings": [
                    {
                        "requirement": "Build and operate pipelines",
                        "status": "partial",
                        "supported": False,
                        "reason": "The project demonstrates development.",
                        "evidence": ["Built Lakeflow in Python"],
                        "sources": ["projects[0]"],
                    },
                ],
                "nice_to_have": [
                    {
                        "requirement": "SQL",
                        "supported": True,
                        "status": "matched",
                        "reason": "SQL is listed.",
                        "evidence": ["SQL"],
                        "sources": ["skills[0]"],
                    },
                ],
            },
        )
        route.fulfill(json=report)

    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        page.route(
            "**/recruiter/candidates/demo/match",
            lambda route: route.fulfill(json=report),
        )
        page.route("**/recruiter/candidates/demo/match/retry", refresh)
        page.route(
            "**/recruiter/candidates/demo/processing",
            lambda route: route.fulfill(
                json={"phase": "complete", "completed_steps": 4, "finished": True}
            ),
        )
        page.goto("http://localhost:3000/dashboard/candidates/demo/match")
        expect(page.get_by_text("50% requirement coverage")).to_be_visible()
        page.get_by_role("button", name="Check again").click()
        for label in (
            "76% AI match",
            "Partial matches (1)",
            "Nice to have (1)",
            "projects 1",
            "Built Lakeflow in Python",
        ):
            expect(page.get_by_text(label)).to_be_visible()
        expect(page.get_by_text("Kafka")).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    run()
