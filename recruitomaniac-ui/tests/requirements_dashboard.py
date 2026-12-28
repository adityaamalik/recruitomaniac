# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.55,<2"]
# ///
"""Run with the UI dev server on port 3000 and Playwright Chromium installed."""

import unittest

from playwright.sync_api import expect, sync_playwright

CLEAR = "Build and operate Python ingestion pipelines in Airflow."
VAGUE = "We need an engineer to help our team with AI."
QUESTIONS = ["What will the engineer own?", "Which skills are essential?"]
DRAFT = {
    "title": "Data Engineer",
    "summary": "Own the data pipelines.",
    "responsibilities": ["Build pipelines"],
    "requirements": ["Python"],
    "nice_to_have": [],
    "benefits": [],
    "location": "Munich",
    "work_mode": "hybrid",
    "employment_type": "full-time",
    "salary": {"minimum": 50000, "maximum": 60000, "currency": "EUR", "period": "year"},
    "estimated_fields": [],
}


class RequirementsDashboardTest(unittest.TestCase):
    def setUp(self):
        driver = sync_playwright().start()
        self.addCleanup(driver.stop)
        browser = driver.chromium.launch()
        self.addCleanup(browser.close)
        self.page = browser.new_page()
        self.requests = []
        self.saved = []
        self.fail_next = False
        self.page.route(
            "**/auth/me",
            lambda route: route.fulfill(
                json={
                    "id": "test",
                    "email": "recruiter@example.test",
                    "company": {"name": "Demo", "domain": "example.test"},
                }
            ),
        )
        self.page.route("**/recruiter/**", self.recruiter_api)
        self.page.goto("http://localhost:3000/dashboard/jobs/new")

    def recruiter_api(self, route):
        url = route.request.url
        if url.endswith("/requirements/draft"):
            body = route.request.post_data_json
            self.requests.append(body)
            if self.fail_next:
                self.fail_next = False
                route.fulfill(status=503, json={"detail": "Please try again."})
            elif body == {"brief": VAGUE}:
                route.fulfill(
                    json={"status": "needs_clarification", "questions": QUESTIONS}
                )
            else:
                route.fulfill(
                    json={
                        "status": "draft",
                        "description": DRAFT,
                        "ai_call_id": "draft-call",
                    }
                )
        elif url.endswith("/recruiter/jobs") and route.request.method == "POST":
            self.saved.append(route.request.post_data_json)
            route.fulfill(json={"id": "saved-job"})
        else:
            route.fulfill(status=404, json={})

    def enter_brief(self, text):
        self.page.get_by_label("About the role").fill(text)
        self.page.get_by_role("button", name="Generate draft").click()

    def expect_draft(self):
        expect(self.page.get_by_role("heading", name=DRAFT["title"])).to_be_visible()
        expect(self.page.get_by_text("Clarify the role")).to_have_count(0)

    def test_clear_brief_and_explicit_save(self):
        self.enter_brief(CLEAR)
        self.expect_draft()
        self.assertEqual(self.requests, [{"brief": CLEAR}])
        self.assertEqual(self.saved, [])
        self.page.get_by_role("button", name="Save job").click()
        self.page.wait_for_url("**/dashboard/jobs/saved-job")
        self.assertEqual(
            self.saved,
            [{"brief": CLEAR, "description": DRAFT, "ai_call_id": "draft-call"}],
        )

    def test_partial_answer_survives_retry(self):
        self.enter_brief(VAGUE)
        answer = self.page.get_by_label(QUESTIONS[1])
        answer.fill("  Python  ")
        self.fail_next = True
        submit = self.page.get_by_role("button", name="Draft with answers")
        submit.click()
        expect(
            self.page.get_by_role("alert").filter(has_text="Please try again.")
        ).to_be_visible()
        expect(answer).to_have_value("  Python  ")
        submit.click()
        self.expect_draft()
        reply = {
            "brief": VAGUE,
            "answers": [{"question": QUESTIONS[1], "answer": "Python"}],
        }
        self.assertEqual(self.requests, [{"brief": VAGUE}, reply, reply])

    def test_skip_discards_typed_answers(self):
        self.enter_brief(VAGUE)
        self.page.get_by_label(QUESTIONS[0]).fill("An unfinished thought")
        self.page.get_by_role("button", name="Skip and draft").click()
        self.expect_draft()
        self.assertEqual(
            self.requests, [{"brief": VAGUE}, {"brief": VAGUE, "answers": []}]
        )

    def test_editing_the_brief_starts_a_fresh_review(self):
        self.enter_brief(VAGUE)
        self.page.get_by_label(QUESTIONS[0]).fill("An unrelated answer")
        self.enter_brief(CLEAR)
        self.expect_draft()
        self.assertEqual(self.requests, [{"brief": VAGUE}, {"brief": CLEAR}])


if __name__ == "__main__":
    unittest.main()
