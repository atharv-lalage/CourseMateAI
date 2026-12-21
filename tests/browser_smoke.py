"""Opt-in localhost smoke test. Use only with a disposable test database.

Runs real indexing, chat and study tools against the configured model.
Run python -m tests.browser_smoke with open registration enabled.
"""
import os
import secrets
import time
from uuid import uuid4

import pymupdf
from playwright.sync_api import expect, sync_playwright


def sample_pdf():
    with pymupdf.open() as pdf:
        for text in (
            "A prism splits white light into its component colors by dispersion. "
            "Violet light bends more than red light because of its shorter wavelength.",
            "Reflection occurs when light bounces off a surface. The angle of incidence "
            "equals the angle of reflection. Both are measured from the normal.",
        ):
            pdf.new_page().insert_textbox((60, 60, 460, 400), text)
        return pdf.tobytes()


def run():
    origin = "http://127.0.0.1:18086"
    email = f"{uuid4().hex}@example.invalid"
    password = secrets.token_urlsafe(24)
    started = time.monotonic()
    errors = []

    def report(name):
        print(f"{time.monotonic()-started:.1f}s {name}", flush=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(15000)
        page.on("pageerror", lambda exc: errors.append(str(exc)[:150]))
        page.on("response", lambda r: report(f"{r.status} {r.url.split('/api/')[-1]}")
                if "/api/" in r.url and (r.request.method != "GET" or r.status >= 400) else None)
        button = lambda label: page.get_by_role("button", name=label, exact=True)

        def check_width():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"

        def credentials():
            page.locator('[name=email]').fill(email)
            page.locator('[name=password]').fill(password)

        def generate(tab, action, target):
            button(tab).click()
            button(action).click()
            page.locator(target + ", .error").first.wait_for(timeout=120000)
            if page.locator(".error").count():
                raise AssertionError(page.locator(".error").first.inner_text())
            report(tab)

        page.goto(origin, wait_until="domcontentloaded")
        page.get_by_text("Create an account").click()
        credentials()
        expect(page.locator('[name=invite]')).to_have_count(0)
        check_width()
        button("Create account").click()
        page.locator(".welcome").wait_for()
        check_width()
        report("Mobile registration")
        page.set_viewport_size({"width": 1366, "height": 768})
        file = {"name": "Optics.pdf", "mimeType": "application/pdf", "buffer": sample_pdf()}
        page.locator('input[type=file]').first.set_input_files(file)
        page.locator(".document-header, .error").first.wait_for(timeout=120000)
        expect(page.locator(".document-header h1")).to_have_text(file["name"])
        button("Read PDF").click()
        frame = page.locator(".pdf-section iframe")
        expect(frame).to_be_visible()
        preview = frame.get_attribute("src")
        response = page.request.get(preview if preview.startswith("http") else origin + preview)
        assert response.body() == file["buffer"]
        button("Read PDF").click()
        report("PDF preview")
        button("Explain simply").click()
        expect(page.locator(".composer textarea")).to_have_value("Explain the hardest topic simply.")
        page.locator(".composer textarea").fill("Which color bends more in a prism, red or violet?")
        page.locator(".composer button").click()
        page.locator(".sources, .error").first.wait_for(timeout=120000)
        answer = page.locator(".assistant-content").last.inner_text().lower()
        assert "violet" in answer, answer[:120]
        page.locator(".sources summary").first.click()
        expect(page.locator(".source-list").first).to_contain_text("Page: 1")
        page.reload(wait_until="domcontentloaded")
        expect(page.locator(".sources").first).to_be_visible()
        expect(button("Copy answer")).to_be_visible()
        page.set_viewport_size({"width": 320, "height": 668})
        check_width()
        button("New chat").click()
        expect(page.locator(".chat-empty")).to_be_visible()
        button("Open notes sidebar").click()
        page.locator(".conversation-item").first.click()
        expect(page.locator(".sources").first).to_be_visible()
        page.set_viewport_size({"width": 1366, "height": 768})
        report("Streaming, saved citations and mobile chat navigation")
        generate("Summary", "Generate summary", ".summary-guide")
        expect(button("Copy summary")).to_be_visible()
        expect(page.locator(".summary-history")).to_be_visible()
        page.reload(wait_until="domcontentloaded")
        expect(page.locator(".summary-guide")).to_be_visible()
        check_width()
        button("Flashcards").click()
        page.get_by_role("radio", name="3", exact=True).check()
        generate("Flashcards", "Generate cards", ".deck-face")
        expect(page.get_by_text("Card 1 of 3")).to_be_visible()
        button("Show answer").click()
        expect(button("Show question")).to_be_visible()
        button("Next").click()
        expect(page.get_by_text("Card 2 of 3")).to_be_visible()
        expect(button("Show answer")).to_be_visible()
        button("All cards").click()
        expect(page.locator(".deck-list article")).to_have_count(3)
        button("Practice").click()
        button("New set").click()
        button("Cancel").click()
        expect(page.get_by_text("Card 2 of 3")).to_be_visible()
        page.reload(wait_until="domcontentloaded")
        expect(page.locator(".deck-face")).to_be_visible()
        button("Quiz").click()
        expect(page.get_by_role("radio", name="5", exact=True)).to_be_checked()
        page.get_by_role("radio", name="3", exact=True).check()
        generate("Quiz", "Generate quiz", ".quiz-question")
        button("Submit quiz").click()
        score = page.get_by_text("Score:", exact=False)
        expect(score).to_be_visible()
        first_answer = page.locator(".quiz-question input, .quiz-question textarea").first
        if first_answer.get_attribute("type") == "radio":
            first_answer.check()
        else:
            first_answer.fill("Dispersion")
        expect(score).to_be_hidden()
        button("Submit quiz").click()
        expect(score).to_be_visible()
        page.set_viewport_size({"width": 360, "height": 800})
        check_width()
        button("Sign out").click()
        button("Sign in").wait_for()
        assert page.request.get(response.url).status == 401
        credentials()
        button("Sign in").click()
        button("Continue studying").wait_for()
        check_width()
        button("Open notes sidebar").click()
        expect(page.get_by_role("dialog", name="Notes")).to_be_visible()
        button("Close notes sidebar").click()
        button("Continue studying").click()
        page.locator(".document-header").wait_for()
        button("Quiz").click()
        expect(page.get_by_role("combobox", name="Saved quizzes")).to_be_visible()
        expect(page.locator(".quiz-question")).to_have_count(3)
        check_width()
        assert not errors, errors
        report("Mobile sign-out, preview protection, sign-in and saved quiz")
        # An upload after restoring a previous chat must stay on the new version.
        page.set_viewport_size({"width": 1366, "height": 768})
        second = {**file, "buffer": sample_pdf() + b"\n% Second edition"}
        page.locator("input[type=file]").first.set_input_files(second)
        page.locator(".version-notice").first.wait_for(timeout=60000)
        expect(page.locator(".version-item.selected")).to_contain_text("Version 2")
        expect(page.locator(".assistant-content")).to_have_count(0)
        button("Quiz").click()
        expect(page.locator(".quiz-question")).to_have_count(0)
        expect(page.get_by_role("combobox", name="Saved quizzes")).to_have_count(0)
        page.locator(".conversation-item").first.click()
        expect(page.locator(".version-item.selected")).to_contain_text("Version 1")
        expect(page.locator(".composer")).to_be_visible()
        button("Quiz").click()
        expect(page.get_by_role("combobox", name="Saved quizzes")).to_be_visible()
        report("New edition, saved chat pinning and study material isolation")
        page.on("dialog", lambda dialog: dialog.accept())
        page.locator(".document-row .item-delete-button").click()
        expect(page.locator(".welcome")).to_be_visible()
        expect(page.locator(".conversation-item")).to_have_count(0)
        assert not errors, errors
        report("Deletion of the synthetic document and its versions")
        browser.close()


if __name__ == "__main__":
    run()
