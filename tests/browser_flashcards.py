"""Build frontend/dist, then run python -m tests.browser_flashcards for offline UI checks."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
DOC = dict(id="v1", document_id="doc", filename="Optics.pdf", version_number=1,
           page_count=8, status="ready", is_current=True)


def run():
    cards = [
        dict(question=f"What is {i} plus one?", answer=str(i+1), difficulty="easy",
             explanation=f"Count one step after {i}.", hint="Think about counting.", source_pages=[1])
        for i in range(5)
    ]
    if os.getenv("CARD_SAMPLE"):
        cards = json.loads(Path(os.environ["CARD_SAMPLE"]).read_text(encoding="utf8"))
    old = [dict(question="Old question", answer="Old answer", difficulty="easy", source_pages=[1])]

    def asset(key, deck):
        return dict(id=key, document_version_id="v1", asset_type="flashcards",
                    created_at="2026-12-21T10:00:00Z", payload={"flashcards": deck})

    fallback = [dict(question="Light changes direction through a ____.", answer="prism",
                     difficulty="medium", source_pages=[1], from_excerpt=True,
                     explanation="Light changes direction through a prism.")]
    assets = [asset("old", old), asset("fallback", fallback)]
    errors = []

    def respond(route):
        req = route.request
        url = urlparse(req.url)
        if url.hostname != "chat.test":
            return route.abort()
        path = url.path
        data = {"/api/auth/me": {"email": "study@example.invalid"}, "/api/health": {},
                "/api/documents": [DOC], "/api/documents/doc/versions": [DOC],
                "/api/conversations": [],
                "/api/documents/doc/assets": assets}
        if path in data:
            return route.fulfill(json=data[path])
        if path == "/api/documents/v1/flashcards":
            assets.insert(0, asset("new", cards))
            return route.fulfill(json=cards)
        file = (DIST / (path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(DIST) and file.is_file():
            return route.fulfill(path=file)
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
        page = browser.new_page()
        page.add_init_script("sessionStorage.clear(); localStorage.clear();")
        page.route("**/*", respond)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(5000)
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        page.goto("http://chat.test/")
        button("Continue studying").click()
        button("Flashcards").click()
        expect(page.get_by_text("Old question")).to_be_visible()
        button("Show answer").click()
        expect(page.get_by_text("Old answer")).to_be_visible()
        button("New set").click()
        button("Generate cards").click()
        expect(page.get_by_text("Card 1 of 5")).to_be_visible()

        def layout():
            assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll(
                '.deck-panel,.deck-study,.deck-face,.deck-rating,.deck-tools,.deck-list'
            )].every(el=>el.scrollWidth<=el.clientWidth+1)""")

        for width in [1366, 390, 320]:
            page.set_viewport_size({"width": width, "height": 780})
            button("Next").click()
            page.locator(".deck-hint summary").click()
            expect(page.locator(".deck-hint p")).to_have_text(cards[1]["hint"])
            layout()
            button("Show answer").click()
            expect(page.locator(".deck-explanation")).to_have_text(cards[1]["explanation"])
            layout()
            button("Review again").click()
            button("Shuffle cards").click()
            button("All cards").click()
            expect(page.locator(".deck-list article")).to_have_count(5)
            layout()
            button("Practice").click()
            expect(page.locator("#deck-content")).not_to_contain_text(cards[1]["question"])
            for _ in range(4):
                button("Show answer").click()
                button("Got it").click()
            button("Review missed (1)").click()
            expect(page.get_by_text(cards[1]["question"], exact=True)).to_be_visible()
            expect(button("Shuffle cards")).to_be_disabled()
            layout()
            button("Show answer").click()
            button("Got it").click()
            expect(page.get_by_text("You recalled every card this round!")).to_be_visible()
            button("Practise full set").click()
            print(width, "passed")
        page.get_by_label("Saved flashcard sets").select_option("fallback")
        expect(page.locator(".deck-fallback")).to_be_visible()
        button("Show answer").click()
        expect(page.locator(".deck-explanation")).to_have_text(fallback[0]["explanation"])
        layout()
        page.get_by_label("Saved flashcard sets").select_option("old")
        expect(page.locator(".deck-fallback")).to_have_count(0)
        expect(page.get_by_text("Old question")).to_be_visible()
        assert len(assets) == 3 and not errors, errors
        browser.close()


if __name__ == "__main__":
    run()
