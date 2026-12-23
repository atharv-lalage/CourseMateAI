"""Accounts with optional invitations and revocable, single-device sessions."""
import hashlib
import logging
import secrets
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timezone, timedelta
from threading import BoundedSemaphore, Lock
from time import monotonic
from uuid import UUID

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import BackgroundTasks, APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import case, delete, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from app.config import settings
from app.database import SessionLocal
from app.db_models import DailyUsage, EmailChallenge, UserRecord

router = APIRouter(prefix="/api/auth")
current_user: ContextVar[UUID] = ContextVar("current_user")
hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
hash_slots = BoundedSemaphore(2)
TTL = 12 * 3600


class EmailAddress(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Credentials(EmailAddress):
    code: SecretStr | None = Field(default=None, max_length=64)
    password: SecretStr = Field(min_length=8, max_length=128)


class Registration(Credentials):
    invite: SecretStr | None = Field(default=None, max_length=256)


def cookie_name(request: Request) -> str:
    if request.url.hostname in {"localhost", "127.0.0.1", "::1"} and request.url.scheme == "http":
        return "cm_local"
    return "__Host-coursemate"


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def identify(token: str):
    with SessionLocal() as db:
        return db.scalar(select(UserRecord.id).where(
            UserRecord.session_digest == digest(token),
            UserRecord.session_expires > datetime.now(timezone.utc),
        ))


def start_session(db, user, request, response):
    token = secrets.token_urlsafe(32)
    user.session_digest = digest(token)
    user.session_expires = datetime.now(timezone.utc) + timedelta(seconds=TTL)
    db.commit()
    name = cookie_name(request)
    response.set_cookie(name, token, max_age=TTL, secure=name.startswith("__Host-"),
                        httponly=True, samesite="strict", path="/")
    return {"email": user.email}


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, response: Response):
    invite = settings.invite_code
    if settings.require_invite and (
        len(invite.strip()) < 24
        or not data.invite
        or not secrets.compare_digest(invite.encode(), data.invite.get_secret_value().encode())
    ):
        raise HTTPException(403, "A valid invitation is required.")
    email = data.email.lower()
    verify = mail_enabled()
    if verify and data.code is None:
        issue_challenge(email, "register")
        response.status_code = 202
        return {"challenge": True}
    with SessionLocal() as db:
        if verify:
            consume_challenge(db, email, "register", data.code)
        with hash_slots:
            password_hash = hasher.hash(data.password.get_secret_value())
        user = UserRecord(email=email, password_hash=password_hash, email_verified=verify)
        db.add(user)
        try:
            return start_session(db, user, request, response)
        except IntegrityError:
            raise HTTPException(409, "Unable to create this account.") from None


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    with SessionLocal() as db:
        user = db.scalar(select(UserRecord).where(UserRecord.email == data.email.lower()))
        stored = user.password_hash if user else None
        try:
            with hash_slots:
                hasher.verify(stored or dummy_hash, data.password.get_secret_value())
        except VerificationError:
            raise HTTPException(401, "Incorrect email or password.") from None
        if not stored:
            raise HTTPException(401, "Incorrect email or password.")
        if not user.email_verified and mail_enabled():
            if data.code is None:
                db.close()
                issue_challenge(data.email.lower(), "verify")
                response.status_code = 202
                return {"challenge": True}
            consume_challenge(db, user.email, "verify", data.code)
            user.email_verified = True
        return start_session(db, user, request, response)


@router.get("/me")
def me():
    with SessionLocal() as db:
        return {"email": db.get(UserRecord, current_user.get()).email}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    name = cookie_name(request)
    with SessionLocal() as db:
        db.execute(update(UserRecord).where(
            UserRecord.id == current_user.get(),
            UserRecord.session_digest == digest(request.cookies[name]),
        ).values(session_digest=None, session_expires=None))
        db.commit()
    response.delete_cookie(name, secure=name.startswith("__Host-"), httponly=True, samesite="strict")


class Limits:
    """Rolling windows for one small, single-process deployment."""
    def __init__(self):
        self.windows = {}
        self.lock = Lock()

    def allow(self, key, count, seconds=60):
        with self.lock:
            now = monotonic()
            if len(self.windows) >= 4096:
                self.windows = {k: v for k, v in self.windows.items() if v[-1] > now}
                if len(self.windows) >= 4096 and key not in self.windows:
                    return False
            events = self.windows.setdefault(key, deque())
            while events and events[0] <= now:
                events.popleft()
            if len(events) >= count:
                return False
            events.append(now + seconds)
            return True


limits = Limits()


def upsert(db, model):
    return (sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert)(model)


def reserve_daily(*buckets):
    """Atomically debit both budgets or neither, even across process restarts."""
    today = datetime.now(timezone.utc).date()
    with SessionLocal() as db:
        for bucket, maximum in buckets:
            same_day = DailyUsage.day == today
            statement = upsert(db, DailyUsage).values(bucket=bucket, day=today, count=1)
            statement = statement.on_conflict_do_update(
                index_elements=[DailyUsage.bucket],
                set_={"day": today, "count": case((same_day, DailyUsage.count + 1), else_=1)},
                where=(~same_day) | (DailyUsage.count < maximum),
            ).returning(DailyUsage.count)
            if db.scalar(statement) is None:
                return False
        db.commit()
        return True


def mail_enabled():
    if bool(settings.resend_key) != bool(settings.email_from):
        raise HTTPException(503, "Email configuration is incomplete.")
    return bool(settings.resend_key)


def send_email(email, code, purpose):
    action = "reset your password" if purpose == "reset" else "verify your email"
    response = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": "Bearer " + settings.resend_key},
        json={
            "from": settings.email_from, "to": [email],
            "subject": "CourseMate AI verification code",
            "text": f"Use this code to {action} in CourseMate AI within 15 minutes.\n\n"
                    f"{code}\n\nIf you didn't request this, ignore this message.",
        },
        timeout=10,
    )
    response.raise_for_status()


def issue_challenge(email, purpose):
    if not limits.allow(("email", email), 1) or not reserve_daily(("email", 80)):
        raise HTTPException(429, "Email request limit reached. Please try later.")
    code = secrets.token_hex(16)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.execute(delete(EmailChallenge).where(EmailChallenge.expires <= now))
        values = {"token_hash": digest(code), "expires": now + timedelta(minutes=15)}
        statement = upsert(db, EmailChallenge).values(email=email, purpose=purpose, **values)
        db.execute(statement.on_conflict_do_update(index_elements=["email", "purpose"], set_=values))
        db.commit()
    try:
        send_email(email, code, purpose)
    except httpx.HTTPError:
        raise HTTPException(503, "Unable to deliver a code. Please try again later.") from None


def consume_challenge(db, email, purpose, code):
    if not code or db.scalar(delete(EmailChallenge).where(
        EmailChallenge.email == email, EmailChallenge.purpose == purpose,
        EmailChallenge.token_hash == digest(code.get_secret_value().strip()),
        EmailChallenge.expires > datetime.now(timezone.utc),
    ).returning(EmailChallenge.email)) is None:
        raise HTTPException(400, "Invalid or expired code.")


def deliver_reset(email):
    with SessionLocal() as db:
        verified = db.scalar(select(UserRecord.email_verified).where(UserRecord.email == email))
    if verified:
        try:
            issue_challenge(email, "reset")
        except HTTPException as error:
            logging.getLogger(__name__).warning("Reset delivery unavailable (%s)", error.status_code)


@router.post("/forgot", status_code=202)
def forgot(data: EmailAddress, background: BackgroundTasks):
    if not mail_enabled():
        raise HTTPException(503, "Email recovery is disabled. Contact the workspace host.")
    background.add_task(deliver_reset, data.email.lower())
    return {"challenge": True}


@router.post("/reset")
def reset(data: Credentials):
    if not mail_enabled():
        raise HTTPException(503, "Email recovery is disabled.")
    email = data.email.lower()
    with SessionLocal() as db:
        consume_challenge(db, email, "reset", data.code)
        with hash_slots:
            password_hash = hasher.hash(data.password.get_secret_value())
        db.execute(update(UserRecord).where(
            UserRecord.email == email, UserRecord.email_verified.is_(True)
        ).values(password_hash=password_hash, session_digest=None, session_expires=None))
        db.commit()
    return {"reset": True}


async def protect(request: Request, call_next):
    path = request.url.path
    writing = request.method not in {"GET", "HEAD"}
    if writing and request.headers.get("x-coursemate") != "1":
        return JSONResponse({"detail": "Missing request header."}, 403)
    # No CORS middleware. Cross-origin scripts cannot send the custom header.
    if request.headers.get("sec-fetch-site") == "cross-site" and writing:
        return JSONResponse({"detail": "Cross-site request blocked."}, 403)
    if writing:
        maximum = (settings.max_file_size_mb * 1024 * 1024 + 65536
                   if path == "/api/documents" else 131072)
        size = request.headers.get("content-length", "0" if request.method == "DELETE" or path == "/api/auth/logout" or path.endswith("/summary") else "")
        if not size.isdigit() or len(size) > 10 or "transfer-encoding" in request.headers:
            return JSONResponse({"detail": "Content-Length required."}, 411)
        if int(size) > maximum:
            return JSONResponse({"detail": "Request too large."}, 413)

    context = None
    if path in {"/api/auth/login", "/api/auth/register", "/api/auth/forgot", "/api/auth/reset"}:
        host = request.client.host if request.client else "unknown"
        if not limits.allow(("auth", host), 10) or not limits.allow("all_auth", 60):
            return JSONResponse({"detail": "Try again in a minute."}, 429)
    elif path.startswith("/api/") and path != "/api/health":
        token = request.cookies.get(cookie_name(request))
        owner = await run_in_threadpool(identify, token) if token else None
        if owner is None:
            return JSONResponse({"detail": "Sign in to continue."}, 401)
        if writing and path != "/api/auth/logout":
            if not limits.allow(("write", owner), 20):
                return JSONResponse({"detail": "Try again in a minute."}, 429)
            if path.endswith(("/documents", "/messages", "/chat", "/summary", "/quiz", "/flashcards")):
                if not await run_in_threadpool(reserve_daily, ("all_ai", 200), (f"ai:{owner}", 50)):
                    return JSONResponse({"detail": "Daily AI request limit reached."}, 429)
        context = current_user.set(owner)
    try:
        response = await call_next(request)
    finally:
        if context is not None:
            current_user.reset(context)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'self'; frame-ancestors 'self'; base-uri 'none'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "script-src 'self' https://www.googletagmanager.com; "
        "connect-src 'self' https://*.google-analytics.com https://*.analytics.google.com "
        "https://*.googletagmanager.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: "
        "https://*.google-analytics.com https://*.googletagmanager.com"
    )
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response
