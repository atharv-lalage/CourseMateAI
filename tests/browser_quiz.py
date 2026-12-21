"""Offline quiz UI checks. Build frontend/dist first, then run python -m tests.browser_quiz."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from app.schemas import Quiz
from app.services.quiz_service import QuizService


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
DOC = dict(id="v1", document_id="doc", filename="Optics.pdf", version_number=1,
           page_count=8, status="ready", is_current=True)
QUESTIONS = [
    dict(question="Which color bends more when white light passes through a prism?",
         question_type="multiple_choice", options=["Red", "Violet", "Yellow", "Green"],
         correct_answer="Violet", explanation="Violet light has the shorter wavelength.",
         topic="Refraction", common_mistake="Compare how strongly the colours bend.",
         difficulty="easy", source_pages=[1]),
    dict(question="What is the name of the process that separates white light into its component colors?",
         question_type="short_answer", options=[], correct_answer="Dispersion",
         explanation="Different wavelengths bend by different amounts.", difficulty="medium", source_pages=[2, 3]),
    dict(question="How are the angles of incidence and reflection measured?",
         question_type="multiple_choice", options=["From the normal", "From the surface of the mirror",
         "From the direction of the light source", "From a horizontal line parallel to the ground"],
         correct_answer="From the normal", explanation="Both angles use a line perpendicular to the surface.",
         difficulty="hard", source_pages=[4]),
]


def run():
    assets = []
    errors = []

    def respond(route):
        req = route.request
        url = urlparse(req.url)
        if url.hostname != "quiz.test":
            return route.abort()
        path = url.path
        data = {"/api/auth/me": {"email": "study@example.invalid"}, "/api/health": {},
                "/api/documents": [DOC], "/api/documents/doc/versions": [DOC],
                "/api/conversations": [], "/api/documents/doc/assets": assets}
        if path in data:
            return route.fulfill(json=data[path])
        if path == "/api/documents/v1/quiz":
            payload = {"questions": (QUESTIONS * 5)[:req.post_data_json["count"]]}
            assets.insert(0, dict(id=str(len(assets)+1), document_version_id="v1", asset_type="quiz",
                                  created_at="2026-12-20T08:00:00Z", payload=payload))
            return route.fulfill(json=payload)
        if path == "/api/documents/v1/quiz/score":
            body = req.post_data_json
            result = QuizService.score(Quiz(**body["quiz"]), {int(i): v for i, v in body["answers"].items()})
            return route.fulfill(json=result.model_dump())
        asset = (DIST / (path.lstrip("/") or "index.html")).resolve()
        if asset.is_relative_to(DIST) and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
        page = browser.new_page()
        page.route("**/*", respond)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(4500)
        button = lambda name: page.get_by_role("button", name=name, exact=True)

        def check_layout(label):
            for width, height in [(1366, 850), (768, 1024), (844, 390), (390, 844), (320, 658)]:
                page.set_viewport_size({"width": width, "height": height})
                assert page.evaluate("""() => [document.documentElement, ...document.querySelectorAll(
                    '.workspace,.quiz-panel,.quiz-question,.quiz-option,.quiz-progress,.deck-setup,.quiz-feedback,.quiz-review'
                )].every(el => el.scrollWidth <= el.clientWidth + 1)"""), (label, width)
                if os.getenv("QUIZ_SCREENSHOTS") and width in (320, 1366):
                    page.screenshot(path=f".pytest_cache/quiz-{label}-{width}.png")
            print(label, "passed", flush=True)

        page.goto("http://quiz.test/")
        button("Continue studying").click()
        button("Quiz").click()
        expect(button("Generate quiz")).to_be_visible()
        check_layout("setup")
        page.get_by_role("radio", name="3", exact=True).check()
        button("Generate quiz").click()
        expect(page.locator(".quiz-question")).to_have_count(3)
        page.get_by_role("radio", name="Violet").check()
        button("Unanswered").click()
        expect(page.locator("textarea")).to_be_focused()
        page.locator("textarea").fill("dispersion")
        button("Chat").click()
        button("Quiz").click()
        expect(page.get_by_text("2 of 3", exact=True)).to_be_visible()
        check_layout("attempt")
        button("Submit quiz").click()
        expect(page.get_by_text("Score: 2/3")).to_be_visible()
        expect(page.locator(".quiz-feedback.correct")).to_have_count(2)
        expect(page.locator(".quiz-feedback").last).to_contain_text("From the normal")
        check_layout("results")
        page.get_by_role("radio", name="From the normal").check()
        expect(page.locator(".quiz-feedback")).to_have_count(0)
        button("Submit quiz").click()
        expect(page.get_by_text("Score: 3/3")).to_be_visible()
        page.locator(".quiz-question").last.scroll_into_view_if_needed()
        button("Retry").click()
        expect(page.get_by_text("0 of 3", exact=True)).to_be_visible()
        expect(page.locator(".quiz-question").first).to_be_in_viewport()
        page.get_by_role("radio", name="Red", exact=True).check()
        page.locator("textarea").fill("Dispersion.")
        button("Submit quiz").click()
        expect(page.locator(".quiz-review")).to_contain_text("1 correct · 1 incorrect · 1 skipped")
        expect(page.locator(".quiz-review")).to_contain_text("Refraction")
        expect(page.locator(".quiz-feedback").first).to_contain_text("Compare how strongly")
        expect(page.locator(".quiz-wrong")).to_have_count(1)
        button("Retry missed (2)").click()
        expect(page.locator(".quiz-question")).to_have_count(2)
        expect(page.locator(".quiz-feedback")).to_have_count(0)
        expect(page.locator(".quiz-right")).to_have_count(0)
        expect(page.locator(".quiz-question input:checked")).to_have_count(0)
        check_layout("practice")
        page.get_by_role("radio", name="Violet").check()
        button("Submit quiz").click()
        expect(page.get_by_text("Score: 1/2")).to_be_visible()
        button("Retry missed (1)").click()
        page.get_by_role("radio", name="From the normal").check()
        button("Submit quiz").click()
        expect(page.get_by_text("Score: 1/1")).to_be_visible()
        button("Full quiz").click()
        expect(page.get_by_text("0 of 3", exact=True)).to_be_visible()
        assert len(assets) == 1
        button("New quiz").click()
        button("Cancel").click()
        button("New quiz").click()
        page.get_by_role("radio", name="15", exact=True).check()
        button("Generate quiz").click()
        expect(page.locator(".quiz-question")).to_have_count(15)
        page.get_by_role("combobox", name="Saved quizzes").select_option("1")
        expect(page.locator(".quiz-question")).to_have_count(3)
        page.reload()
        expect(page.locator(".quiz-question")).to_have_count(15)
        assert not errors, errors
        browser.close()
        print("Scoring, retry and saved quizzes passed")


if __name__ == "__main__":
    run()
