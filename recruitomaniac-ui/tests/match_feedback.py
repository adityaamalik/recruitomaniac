# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.55,<2"]
# ///
"""Run with the dashboard on localhost:3000. No user login or live model needed."""

from playwright.sync_api import expect, sync_playwright


def run():
    sql = {
        "requirement": "SQL",
        "status": "matched",
        "supported": True,
        "evidence": ["SQL"],
    }
    report = {
        "status": "done",
        "profile_status": "done",
        "stale": False,
        "call_id": "first",
        "feedback": [],
        "result": {
            "score": 82,
            "summary": "Strong SQL skills with limited production experience.",
            "findings": [
                {
                    "requirement": "Kafka",
                    "status": "insufficient_evidence",
                    "supported": False,
                    "evidence": [],
                },
                sql,
            ],
            "nice_to_have": [sql | {"requirement": "Reporting"}],
        },
    }

    def save(route):
        assert route.request.method == "PUT"
        body = route.request.post_data_json
        if not route.request.url.endswith(f"/{report['call_id']}/feedback"):
            route.fulfill(status=409)
            return
        report["feedback"] = [
            row
            for row in report["feedback"]
            if (row["section"], row["position"]) != (body["section"], body["position"])
        ] + [body]
        route.fulfill(status=204)

    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page()
        base = "**/recruiter/candidates/demo"
        page.route(base + "/match", lambda route: route.fulfill(json=report))
        page.route(base + "/match/*/feedback", save)
        page.route(
            base + "/processing",
            lambda route: route.fulfill(
                json={"phase": "complete", "completed_steps": 4, "finished": True}
            ),
        )
        page.goto("http://localhost:3000/dashboard/candidates/demo/match")

        def click(name, scope=page):
            scope.get_by_role("button", name=name, exact=True).click()

        click("Too high")
        click("Edit or add details")
        page.get_by_label("Expected score").fill("70")
        page.get_by_label("Comment").fill("Weight production experience more.")
        click("Save feedback")
        expect(page.get_by_text("Your feedback · Too high · 70%")).to_be_visible()
        expect(page.get_by_text("82% AI match")).to_be_visible()
        assert report["feedback"][0]["expected_score"] == 70

        # SQL is shown first on screen but was second in the original JD.
        item = page.get_by_role("listitem").filter(
            has=page.get_by_role("heading", name="SQL")
        )
        click("Incorrect", item)
        item.get_by_label("Partially matched").check()
        item.get_by_label("Reason").fill("Only academic projects.")
        click("Save feedback", item)
        expect(item.get_by_text("Your feedback · Partially matched")).to_be_visible()
        assert report["feedback"][-1] == {
            "section": "findings",
            "position": 1,
            "assessment": "partial",
            "comment": "Only academic projects.",
        }
        optional = page.get_by_role("listitem").filter(has_text="Reporting")
        click("Correct", optional)
        expect(optional.get_by_text("Your feedback · Matched")).to_be_visible()
        assert report["feedback"][-1]["section"] == "nice_to_have"

        page.set_viewport_size({"width": 375, "height": 812})
        page.reload()
        expect(item.get_by_text("Only academic projects.")).to_be_visible()
        expect(page.get_by_text("Weight production experience more.")).to_be_visible()
        click("Edit feedback", item)
        item.get_by_label("Insufficient evidence").check()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        click("Cancel", item)
        expect(item.get_by_text("Your feedback · Partially matched")).to_be_visible()

        click("Edit feedback", item)
        item.get_by_label("Insufficient evidence").check()
        click("Save feedback", item)
        expect(
            item.get_by_text("Your feedback · Insufficient evidence")
        ).to_be_visible()
        assert len(report["feedback"]) == 3

        report.update(call_id="second", feedback=[])
        click("Edit feedback", item)
        click("Save feedback", item)
        expect(item.get_by_role("alert")).to_contain_text("match has changed")
        report["result"]["score"] = 100
        page.reload()
        expect(page.get_by_role("button", name="Too low")).to_be_disabled()
        expect(page.get_by_role("button", name="Accurate")).to_be_visible()
        expect(page.get_by_text("Your feedback", exact=False)).to_have_count(0)
        report.update(stale=True)
        page.reload()
        expect(page.get_by_text("100% AI match")).to_be_visible()
        expect(page.get_by_role("button", name="Accurate")).to_have_count(0)
        expect(page.get_by_role("button", name="Incorrect")).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    run()
