"""Build frontend/dist, then run python -m tests.browser_chat for offline UI checks."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
DOC = dict(id="v1", document_id="doc", filename="Optics.pdf", version_number=1,
           page_count=8, status="ready", is_current=True)


def run():
    requests = []
    errors = []
    conversation = dict(id="c1", document_id="doc", document_version_id="v1",
                        version_number=1, title="Optics")

    def respond(route):
        req = route.request
        url = urlparse(req.url)
        if url.hostname != "chat.test":
            return route.abort()
        path = url.path
        data = {"/api/auth/me": {"email": "study@example.invalid"}, "/api/health": {},
                "/api/documents": [DOC], "/api/documents/doc/versions": [DOC],
                "/api/conversations": conversation if req.method == "POST" else [],
                "/api/documents/doc/assets": []}
        if path in data:
            return route.fulfill(json=data[path])
        if path == "/api/conversations/c1/messages":
            requests.append(req.post_data_json)
            headers = {"X-Conversation-Title": "Light%20%26%20optics"} if len(requests) == 1 else {}
            return route.fulfill(content_type="text/plain", headers=headers, body=(
                "| Property | Reflection | Refraction |\n|---|---|---|\n"
                "| Light | Bounces back | Enters another medium |"))
        asset = (DIST / (path.lstrip("/") or "index.html")).resolve()
        if asset.is_relative_to(DIST) and asset.is_file():
            return route.fulfill(path=asset)
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
        page = browser.new_page()
        page.add_init_script("sessionStorage.clear(); localStorage.clear();")
        page.route("**/*", respond)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(5000)
        mode = page.get_by_role("combobox", name="Learning mode")
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        field = page.locator(".composer textarea")
        for width, height in [(1366, 850), (390, 844), (320, 658)]:
            page.set_viewport_size({"width": width, "height": height})
            page.goto("http://chat.test/")
            button("Continue studying").click()
            expect(mode).to_have_value("tutor")
            requests.clear()
            for key, label in [("quick", "Quick comparison"), ("exam", "5-mark answer"),
                               ("revision", "Revision sheet"), ("tutor", "Explain simply")]:
                mode.select_option(key)
                expect(button(label)).to_be_visible()
            button("Explain simply").click()
            expect(field).to_have_value("Explain the hardest topic simply.")
            for i, key in enumerate(["tutor", "quick", "exam", "revision"]):
                mode.select_option(key)
                assert len(requests) == i
                if i:
                    field.fill("Compare reflection and refraction")
                button("Send question").click()
                expect(page.locator(".assistant-content table")).to_have_count(i + 1)
                expect(mode).to_be_enabled()
                expect(page.locator(".conversation-item b")).to_have_text("Light & optics")
                assert requests[i]["mode"] == key
                assert page.evaluate("""() => [document.documentElement, ...document.querySelectorAll(
                    '.chat-heading,.chat-panel,.messages,.assistant-content'
                )].every(el => el.scrollWidth <= el.clientWidth + 1)"""), (width, key)
            assert len(requests) == 4
            print(width, "passed")
        browser.close()
    assert not errors, errors


if __name__ == "__main__":
    run()
