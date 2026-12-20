"""Exercise the optional account screens locally with an in-memory mail outbox."""
import os
import secrets
import socket
from dataclasses import replace
from threading import Thread
from time import sleep

import uvicorn
from playwright.sync_api import expect, sync_playwright
from pytest import MonkeyPatch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.staticfiles import StaticFiles

from app import api, auth
from app.database import Base
from tests.test_security import INVITE  # also registers SQLite JSONB support


def run():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    db = sessionmaker(engine, expire_on_commit=False)
    inbox = {}
    with MonkeyPatch.context() as patch, socket.socket() as listener:
        patch.setattr(api, "SessionLocal", db)
        patch.setattr(auth, "SessionLocal", db)
        patch.setattr(auth, "settings", replace(auth.settings, resend_key="dummy", email_from="test@example.invalid", invite_code=INVITE, require_invite=False))
        patch.setattr(api, "settings", auth.settings)
        patch.setattr(auth, "send_email", lambda email, code, purpose: inbox.update({purpose: code}))
        api.app.mount("/", StaticFiles(directory="frontend/dist", html=True))
        listener.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(listener.getsockname()[1])
        server = uvicorn.Server(uvicorn.Config(api.app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel=os.getenv("E2E_BROWSER", "msedge"))
                page = browser.new_page(viewport={"width": 360, "height": 800})
                page.set_default_timeout(7000)
                page.goto(url, wait_until="domcontentloaded")
                field = lambda name: page.locator(f"[name={name}]")
                button = lambda text: page.get_by_role("button", name=text, exact=True)
                email = "test@example.invalid"
                page.get_by_text("Create an account").click()
                field("email").fill(email)
                expect(field("invite")).to_have_count(0)
                expect(page.get_by_text("No token required for now.", exact=False)).to_be_visible()
                field("password").fill("abc1234")
                assert not field("password").evaluate("el => el.checkValidity()")
                field("password").fill("abc12345")
                button("Create account").click()
                field("code").wait_for()
                field("code").fill(inbox["register"])
                button("Verify email").click()
                button("Sign out").click()
                # Start a fresh rate window without a minute of idle time.
                patch.setattr(auth, "limits", auth.Limits())
                button("Forgot password?").click()
                field("email").fill(email)
                button("Send reset code").click()
                field("code").wait_for()
                for _ in range(50):
                    if "reset" in inbox:
                        break
                    sleep(0.05)
                field("code").fill(inbox["reset"])
                password = secrets.token_hex(4)
                field("password").fill(password)
                button("Reset password").click()
                expect(page.get_by_role("status")).to_contain_text("Password updated")
                field("email").fill(email)
                field("password").fill(password)
                button("Sign in").click()
                expect(page.locator(".welcome")).to_be_visible()
                browser.close()
                print("Mobile verification, password reset and login passed with test outbox.")
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            engine.dispose()


if __name__ == "__main__":
    run()
