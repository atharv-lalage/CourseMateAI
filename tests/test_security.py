"""HTTP workflow with real ORM persistence and local PDF parsing."""
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import api, auth
from app.database import Base
from app.db_models import UserRecord, DocumentVersionRecord
from tests.test_ingestion import make_pdf


@compiles(JSONB, "sqlite")
def sqlite_json(element, compiler, **kw):
    return "JSON"


INVITE = "a private test invitation code"
PASSWORD = "a unique password for testing"
HEADERS = {"X-CourseMate": "1"}


@pytest.fixture
def database(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    for module in (api, auth):
        monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setattr(auth, "settings", replace(auth.settings, require_invite=False, invite_code=INVITE, resend_key="", email_from=""))
    monkeypatch.setattr(api, "settings", auth.settings)
    monkeypatch.setattr(auth, "limits", auth.Limits())
    class Embeddings:
        def embed_documents(self, chunks):
            return np.ones((len(chunks), api.settings.embedding_dimensions))
    monkeypatch.setattr(api, "EmbeddingService", Embeddings)
    yield factory
    engine.dispose()


def client():
    return TestClient(api.app, base_url="https://course.test", headers=HEADERS)


def register(browser, name):
    response = browser.post("/api/auth/register", json={
        "email": name + "@example.org", "password": PASSWORD,
    })
    assert response.status_code == 201, response.text
    return response


def test_account_lifecycle(database):
    a = client()
    assert a.get("/api/documents").status_code == 401
    assert a.get("/api/health").status_code == 200
    assert TestClient(api.app).post("/api/auth/login").status_code == 403
    credentials = {"email": "a@example.org", "password": PASSWORD}
    response = register(a, "a")
    assert all(flag in response.headers["set-cookie"] for flag in ("Secure", "HttpOnly", "SameSite=strict"))
    token = a.cookies["__Host-coursemate"]
    with database() as db:
        account = db.scalar(select(UserRecord))
        assert account.password_hash.startswith("$argon2id$")
        assert account.session_digest != token
    assert a.get("/api/auth/me").json() == {"email": credentials["email"]}
    assert a.post("/api/auth/logout").status_code == 204
    assert a.get("/api/documents", headers={"Cookie": "__Host-coursemate=" + token}).status_code == 401
    assert a.post("/api/auth/login", json={**credentials, "password": PASSWORD+"!"}).status_code == 401
    assert a.post("/api/auth/login", json=credentials).status_code == 200
    b = client()
    assert b.post("/api/auth/login", json=credentials).status_code == 200
    assert a.get("/api/documents").status_code == 401


def test_two_private_workspaces(database):
    a, b = client(), client()
    register(a, "a")
    register(b, "b")
    files = {"file": ("notes.pdf", make_pdf("First topic"), "application/pdf")}
    result = a.post("/api/documents", files=files)
    assert result.status_code == 201, result.text
    version = result.json()["id"]
    doc = result.json()["document_id"]
    chat = a.post("/api/conversations", json={"document_version_id": version}).json()["id"]
    assert a.get("/api/document-versions/"+version+"/file").content == files["file"][1]
    assert b.get("/api/documents").json() == []
    assert b.get("/api/conversations").json() == []
    for url in (f"documents/{doc}/versions", f"documents/{doc}/assets",
                f"document-versions/{version}/file", f"conversations/{chat}"):
        assert b.get("/api/"+url).status_code == 404
    assert b.post("/api/conversations", json={"document_version_id": version}).status_code == 404
    assert b.post(f"/api/documents/{version}/summary").status_code == 409
    assert b.delete(f"/api/documents/{doc}").status_code == 404
    assert b.delete(f"/api/documents/{version}").status_code == 404
    assert b.delete(f"/api/conversations/{chat}").status_code == 404
    assert a.get(f"/api/conversations/{chat}").status_code == 200
    other = b.post("/api/documents", files=files).json()
    assert other["document_id"] != doc and other["version_number"] == 1
    assert a.post("/api/documents", files=files).json()["id"] == version
    files["file"] = ("notes.pdf", make_pdf("Second topic"), "application/pdf")
    assert a.post("/api/documents", files=files).json()["version_number"] == 2
    assert b.delete("/api/documents/"+other["id"]).status_code == 204
    assert len(a.get(f"/api/documents/{doc}/versions").json()) == 2


def test_reject_large_payload_and_throttle(database):
    a = client()
    register(a, "a")
    assert a.post("/api/documents", headers={"content-length": "999999999"}).status_code == 413
    for _ in range(10):
        result = a.post("/api/auth/login", json={})
    assert result.status_code == 429


def test_failed_embedding_does_not_poison_retry(database, monkeypatch):
    a = client()
    register(a, "a")
    files = {"file": ("retry.pdf", make_pdf("Study notes"), "application/pdf")}
    with monkeypatch.context() as patch:
        def fail():
            raise RuntimeError("private provider details")
        patch.setattr(api, "EmbeddingService", fail)
        result = a.post("/api/documents", files=files)
        assert result.status_code == 502 and "private provider" not in result.text
    with database() as db:
        assert db.scalar(select(DocumentVersionRecord)) is None
    assert a.post("/api/documents", files=files).status_code == 201


def test_chat_stream_keeps_owner_and_saves_history(database, monkeypatch):
    from tests.test_api import FakeClient
    monkeypatch.setattr(api, "GeminiClient", lambda: FakeClient("You're welcome!"))
    a, b = client(), client()
    register(a, "first")
    register(b, "second")
    files = {"file": ("notes.pdf", make_pdf("Sample course"), "application/pdf")}
    version = a.post("/api/documents", files=files).json()["id"]
    chat = a.post("/api/conversations", json={"document_version_id": version}).json()["id"]
    path = f"/api/conversations/{chat}"
    body = {"conversation_id": chat, "question": "Thanks!"}
    assert b.post(path + "/messages", json=body).status_code == 404
    response = a.post(path + "/messages", json=body)
    assert response.text == "You're welcome!"
    assert response.headers["X-Conversation-Title"] == "Thanks"
    assert a.get(path).json()["title"] == "Thanks"
    assert a.get("/api/conversations").json()[0]["title"] == "Thanks"
    messages = a.get(path).json()["messages"]
    assert sorted(m["content"] for m in messages) == ["Thanks!", "You're welcome!"]
    assert all(m["status"] == "completed" for m in messages)
    followup = a.post(path + "/messages", json={**body, "question": "Hello!"})
    assert "X-Conversation-Title" not in followup.headers
    assert a.get(path).json()["title"] == "Thanks"


def test_manual_rename_is_owner_only_and_survives_messages(database, monkeypatch):
    from tests.test_api import FakeClient
    monkeypatch.setattr(api, "GeminiClient", lambda: FakeClient("Welcome!"))
    a, b = client(), client()
    register(a, "first")
    register(b, "second")
    version = a.post("/api/documents", files={"file": ("notes.pdf", make_pdf("Notes"), "application/pdf")}).json()["id"]
    chat = a.post("/api/conversations", json={"document_version_id": version}).json()["id"]
    path = f"/api/conversations/{chat}"
    assert b.patch(path, json={"title": "Other"}).status_code == 404
    for title in ["", "   ", "New conversation", "a" * 513]:
        assert a.patch(path, json={"title": title}).status_code == 422
    assert a.patch(path, json={"title": "  Résumé   1 "}).json() == {"title": "Résumé 1"}
    body = {"conversation_id": chat, "question": "Hello!"}
    assert a.post(path + "/messages", json=body).status_code == 200
    assert a.get(path).json()["title"] == "Résumé 1"
    assert a.patch(path, json={"title": "Revision"}).status_code == 200
    assert a.get("/api/conversations").json()[0]["title"] == "Revision"
    assert len(a.get(path).json()["messages"]) == 2


def test_old_placeholder_titles_are_read_only_and_scoped(database):
    from app.db_models import ConversationRecord, MessageRecord
    a, b = client(), client()
    register(a, "first")
    register(b, "second")
    version = a.post("/api/documents", files={"file": ("notes.pdf", make_pdf("Sample course"), "application/pdf")}).json()["id"]
    for title in ["New conversation", "My custom title"]:
        a.post("/api/conversations", json={"document_version_id": version, "title": title})
    with database() as db:
        for chat in db.scalars(select(ConversationRecord)):
            db.add(MessageRecord(conversation_id=chat.id, role="user", status="completed",
                                 content="Can you explain TCP congestion control?"))
        db.commit()
    chats = a.get("/api/conversations").json()
    assert {c["title"] for c in chats} == {"TCP congestion control", "My custom title"}
    for chat in chats:
        assert a.get("/api/conversations/" + chat["id"]).json()["title"] == chat["title"]
    assert b.get("/api/conversations").json() == []
    with database() as db:
        assert "New conversation" in db.scalars(select(ConversationRecord.title)).all()


def test_expired_session_and_unclaimed_data(database):
    from app.db_models import DocumentRecord
    from datetime import datetime, timezone, timedelta
    with database() as db:
        legacy = DocumentRecord(name="legacy.pdf", filename="legacy.pdf")
        db.add(legacy)
        db.commit()
    a = client()
    register(a, "new")
    assert a.delete("/api/documents/" + str(legacy.id)).status_code == 404
    with database() as db:
        user = db.scalar(select(UserRecord))
        user.session_expires = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    assert a.get("/api/auth/me").status_code == 401


def test_flashcard_outage_saves_one_complete_excerpt_deck(database, monkeypatch):
    from google.genai.errors import ServerError
    from langchain_core.runnables import RunnableLambda
    from app.generation import llm_client

    calls = []

    def offline(prompt, **kwargs):
        calls.append(1)
        raise ServerError(503, {"error": {"message": "private provider data"}})

    monkeypatch.setattr(llm_client, "ChatGoogleGenerativeAI", lambda **kw: RunnableLambda(offline))
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)
    monkeypatch.setattr(api, "GeminiClient", lambda: llm_client.GeminiClient("dummy"))
    a = client()
    register(a, "offline")
    data = make_pdf("Average speed measures the distance covered per unit of time.",
                    "Elapsed time runs from departure to arrival.",
                    "An additional stop increases the duration of the journey.")
    doc = a.post("/api/documents", files={"file": ("notes.pdf", data, "application/pdf")}).json()
    path = "/api/documents/" + doc["id"]
    response = a.post(path + "/flashcards", json={"count": 3})
    assert response.status_code == 200 and len(calls) == llm_client._MAX_ATTEMPTS
    cards = response.json()
    assert [c["source_pages"] for c in cards] == [[1], [2], [3]]
    assert all(c["from_excerpt"] for c in cards)
    insufficient = a.post(path + "/flashcards", json={"count": 10})
    assert insufficient.status_code == 503 and "private" not in insufficient.text
    asset, = a.get("/api/documents/" + doc["document_id"] + "/assets").json()
    assert asset["payload"]["flashcards"] == cards


def test_generation_samples_last_page_and_protects_assets(database, monkeypatch):
    from app.schemas import Summary
    seen = []
    class StudyGuide:
        def __init__(self, client):
            pass

        def generate(self, passages):
            seen.append("\n".join(passages))
            return Summary(title="Course", summary="Notes", key_topics=["Topic"],
                           difficulty="beginner", study_tips=["Read"])

    monkeypatch.setattr(api, "GeminiClient", object)
    monkeypatch.setattr(api, "SummaryService", StudyGuide)
    a, b = client(), client()
    register(a, "first")
    register(b, "second")
    data = make_pdf(*[f"Lesson {i}" for i in range(25)])
    doc = a.post("/api/documents", files={"file": ("notes.pdf", data, "application/pdf")}).json()
    assert a.post("/api/documents/" + doc["id"] + "/summary").status_code == 200
    assert "Lesson 0" in seen[0] and "Lesson 24" in seen[0] and seen[0].count("Lesson") == 20
    url = "/api/documents/" + doc["document_id"] + "/assets"
    assert a.get(url).json()[0]["payload"]["title"] == "Course"
    assert b.get(url).status_code == 404


def test_persistent_daily_limits_are_atomic(database, monkeypatch):
    from datetime import date, timedelta
    from app.db_models import DailyUsage
    assert auth.reserve_daily(("global", 2), ("one", 1))
    monkeypatch.setattr(auth, "limits", auth.Limits())
    assert not auth.reserve_daily(("global", 2), ("one", 1))
    assert auth.reserve_daily(("global", 2), ("two", 1))
    assert not auth.reserve_daily(("global", 2), ("three", 1))
    with database() as db:
        db.get(DailyUsage, "global").day = date.today() - timedelta(days=2)
        db.commit()
    assert auth.reserve_daily(("global", 2), ("three", 1))


def test_mail_challenges_reset_and_session_revocation(database, monkeypatch):
    a, b = client(), client()
    mailbox = {}
    monkeypatch.setattr(auth, "settings", replace(auth.settings, resend_key="test", email_from="host@example.org"))
    monkeypatch.setattr(auth, "send_email", lambda email, code, purpose: mailbox.update({purpose: code}))
    credentials = {"email": "user@example.org", "password": PASSWORD}
    registration = credentials
    assert a.post("/api/auth/register", json=registration).status_code == 202
    assert a.get("/api/auth/me").status_code == 401
    assert a.post("/api/auth/register", json={**registration, "code": "wrong"}).status_code == 400
    assert a.post("/api/auth/register", json={**registration, "code": mailbox["register"]}).status_code == 201
    monkeypatch.setattr(auth, "limits", auth.Limits())
    assert b.post("/api/auth/forgot", json={"email": credentials["email"]}).status_code == 202
    password = PASSWORD + " updated"
    reset = {"email": credentials["email"], "password": password, "code": mailbox["reset"]}
    assert b.post("/api/auth/reset", json={**reset, "code": mailbox["register"]}).status_code == 400
    assert b.post("/api/auth/reset", json=reset).status_code == 200
    assert b.post("/api/auth/reset", json=reset).status_code == 400
    assert a.get("/api/auth/me").status_code == 401
    assert b.post("/api/auth/login", json=credentials).status_code == 401
    assert b.post("/api/auth/login", json={**credentials, "password": password}).status_code == 200


@pytest.mark.parametrize("password", ["abcd1234", "abcdefgh", "12345678", "abc#123!"])
def test_open_registration_without_token(database, password):
    a = client()
    assert a.get("/api/health").json()["invite_required"] is False
    data = {"email": "new@example.org", "password": password}
    assert a.post("/api/auth/register", json={**data, "password": password[:7]}).status_code == 422
    assert a.post("/api/auth/register", json=data).status_code == 201
    assert a.post("/api/auth/logout").status_code == 204
    assert a.post("/api/auth/login", json=data).status_code == 200


def test_invite_can_be_required_later(database, monkeypatch):
    a = client()
    config = replace(auth.settings, require_invite=True)
    for module in (api, auth):
        monkeypatch.setattr(module, "settings", config)
    assert a.get("/api/health").json()["invite_required"] is True
    data = {"email": "invited@example.org", "password": PASSWORD}
    assert a.post("/api/auth/register", json=data).status_code == 403
    assert a.post("/api/auth/register", json={**data, "invite": "wrong"}).status_code == 403
    assert a.post("/api/auth/register", json={**data, "invite": INVITE}).status_code == 201
