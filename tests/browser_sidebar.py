"""After building frontend/dist run python -m tests.browser_sidebar."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


def run():
    docs = [dict(id="v"+key, document_id=key, filename=name, version_number=1,
                 page_count=16, status="ready", is_current=True)
            for key, name in [("a", "Computer Networking Notes.pdf"), ("b", "DBMS_Notes.pdf")]]
    chats = [dict(id=title, document_id=key, document_version_id="v"+key, version_number=1,
                  title=title, created_at="2026-12-20T12:00:00Z")
             for key, title in [("a", "TCP"), ("b", "SQL"), ("a", "Routing")]]
    data = {"/api/auth/me": {"email": "study@example.invalid"}, "/api/health": {},
            "/api/documents": docs, "/api/conversations": chats}
    for doc in docs:
        prefix = "/api/documents/" + doc["document_id"]
        data[prefix + "/versions"] = [doc]
        data[prefix + "/assets"] = []
    for chat in chats:
        data["/api/conversations/" + chat["id"]] = dict(
            **chat, messages=[dict(role="user", content="Explain " + chat["title"])])

    def respond(route):
        req = route.request
        url = urlparse(req.url)
        if url.hostname != "sidebar.test":
            return route.abort()
        if req.method == "PATCH":
            assert url.path == "/api/conversations/SQL"
            assert req.post_data_json == {"title": "Database revision"}
            return route.fulfill(json=req.post_data_json)
        if url.path in data:
            return route.fulfill(json={} if req.method == "DELETE" else data[url.path])
        file = (DIST / (url.path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(DIST) and file.is_file():
            return route.fulfill(path=file)
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
        for width in [1366, 390, 320]:
            page = browser.new_page(viewport={"width": width, "height": 830})
            page.route("**/*", respond)
            page.on("dialog", lambda dialog: dialog.accept())
            page.set_default_timeout(4500)
            page.goto("http://sidebar.test/")
            page.get_by_role("button", name="Continue studying").click()
            drawer = page.get_by_role("button", name="Open notes sidebar")
            if width < 900:
                drawer.click()
            groups = page.locator(".document-group")
            a, b = groups.nth(0), groups.nth(1)
            expect(a.locator(".conversation-item b")).to_have_text(["TCP", "Routing"])
            expect(b.locator(".conversation-item b")).to_have_text(["SQL"])
            expect(a.locator("summary span")).to_have_text("2")
            assert page.locator(".library-scroll").evaluate("el => el.scrollWidth <= el.clientWidth")
            a.locator("summary").click()
            expect(a.locator(".conversation-item").first).to_be_hidden()
            b.locator(".conversation-item").click()
            expect(page.get_by_text("Explain SQL", exact=True)).to_be_visible()
            expect(page.locator(".document-header h1")).to_contain_text("DBMS")
            if width < 900:
                drawer.click()
            expect(b.locator(".conversation-item.selected")).to_be_visible()
            b.locator(".rename-button").click()
            field = page.get_by_role("textbox", name="Conversation title")
            expect(field).to_have_value("SQL")
            field.fill("  ")
            expect(b.get_by_role("button", name="Save")).to_be_disabled()
            field.press("Escape")
            expect(b.locator(".conversation-item b")).to_have_text("SQL")
            b.locator(".rename-button").click()
            field.fill("Database revision")
            assert page.locator(".library-scroll").evaluate("el => el.scrollWidth <= el.clientWidth")
            if width < 900:
                b.get_by_role("button", name="Save").click()
            else:
                field.press("Enter")
            expect(b.locator(".conversation-item.selected b")).to_have_text("Database revision")
            b.locator(".rename-button").click()
            field.fill("Discarded")
            b.get_by_role("button", name="Cancel").click()
            expect(b.locator(".conversation-item.selected b")).to_have_text("Database revision")
            b.locator(".conversation-row .item-delete-button").click()
            expect(b.locator(".conversation-row")).to_have_count(0)
            expect(b.locator(".document-item.selected")).to_be_visible()
            expect(a.locator(".conversation-row")).to_have_count(2)
            page.close()
            print(width, "passed")
        browser.close()


if __name__ == "__main__":
    run()
