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
        page.locator(".composer input").fill("Which color bends more in a prism, red or violet?")
        page.locator(".composer button").click()
        page.locator(".sources, .error").first.wait_for(timeout=120000)
        answer = page.locator(".assistant-content").last.inner_text().lower()
        assert "violet" in answer, answer[:120]
        page.locator(".sources summary").first.click()
        expect(page.locator(".source-list").first).to_contain_text("Page: 1")
        page.reload(wait_until="domcontentloaded")
        expect(page.locator(".sources").first).to_be_visible()
        report("Streaming and saved citations")
        generate("Summary", "Generate summary", ".tool-panel .result")
        button("Flashcards").click()
        page.locator(".control-row select").select_option("3")
        generate("Flashcards", "Generate cards", ".cards .card")
        expect(page.locator(".cards .card")).to_have_count(3)
        button("Quiz").click()
        questions = page.get_by_role("combobox", name="Questions")
        expect(questions).to_have_value("5")
        questions.select_option("3")
        generate("Quiz", "Generate quiz", ".quiz-question")
        button("Submit quiz").click()
        score = page.get_by_text("Score:", exact=False)
        expect(score).to_be_visible()
        first_answer = page.locator(".quiz-question input").first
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
        page.locator(".document-header").wait_for()
        button("Quiz").click()
        page.locator(".asset-history button").first.click()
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
        expect(page.locator(".asset-history button")).to_have_count(0)
        page.locator(".conversation-item").first.click()
        expect(page.locator(".version-item.selected")).to_contain_text("Version 1")
        expect(page.locator(".asset-history button").first).to_be_visible()
        report("New edition, saved chat pinning and study material isolation")
        page.on("dialog", lambda dialog: dialog.accept())
        page.locator(".delete-button").click()
        expect(page.locator(".welcome")).to_be_visible()
        expect(page.locator(".conversation-item")).to_have_count(0)
        assert not errors, errors
        report("Deletion of the synthetic document and its versions")
        browser.close()


if __name__ == "__main__":
    run()
