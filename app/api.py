"""FastAPI backend for the CourseMate AI React client."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Optional
from urllib.parse import quote

import pymupdf
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import auth
from app.ingestion.pdf_loader import PDFIngestionError, FileTooLargeError
from app.database import SessionLocal
from app.db_models import MessageRecord
from app.generation.answer_service import AnswerService
from app.generation.llm_client import GeminiAPIError, GeminiClient
from app.generation.prompts import LearningMode, REFUSAL_MESSAGE
from app.config import settings
from app.ingestion.pipeline import (
    calculate_document_hash,
    process_document,
)
from app.repositories import DocumentRepository
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.pgvector_store import PgVectorStore
from app.retrieval.retriever import Retriever
from app.services.flashcard_service import FlashcardService
from app.services.quiz_service import QuizService
from app.services.summary_service import SummaryService
from app.services.conversation_titles import is_placeholder, question_title
from app.schemas import Quiz, QuizScore, QuizSubmission
from app.schemas import SearchResult

app = FastAPI(title="CourseMate AI API", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
app.middleware("http")(auth.protect)
app.include_router(auth.router)
upload_slot = BoundedSemaphore(1)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Invalid request. Check the fields and try again."}, 422)


@app.exception_handler(ValueError)
async def invalid_identifier(request, exc):
    return JSONResponse({"detail": "Invalid request."}, 400)


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)
    mode: LearningMode = "tutor"


class ConversationCreateRequest(BaseModel):
    document_version_id: str
    title: str = Field(default="New conversation", min_length=1, max_length=512)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=512)


class FlashcardRequest(BaseModel):
    count: int = Field(default=5, ge=3, le=15)


class QuizRequest(BaseModel):
    count: int = Field(default=5, ge=3, le=15)


class QuizSubmissionRequest(BaseModel):
    quiz: Quiz
    answers: dict[int, str]


def _document_response(record: Any) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "document_id": str(record.document_id),
        "filename": record.filename,
        "name": record.filename,
        "status": record.status,
        "page_count": record.page_count,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "error": "Indexing failed." if record.error else None,
        "version_number": record.version_number,
        "version_group_id": str(record.document_id),
        "is_current": record.is_current,
        "preview_url": f"/api/document-versions/{record.id}/file",
    }


def _unique_sources(sources: list[SearchResult]) -> list[SearchResult]:
    """Collapse multiple retrieved chunks from the same document page."""
    unique: list[SearchResult] = []
    seen: set[tuple[str, int]] = set()
    for source in sources:
        key = (source.document_id, source.page_number)
        if key in seen:
            continue
        seen.add(key)
        unique.append(source)
    return unique


def _conversation_response(conversation: Any, first_question: str = "") -> dict[str, Any]:
    version = conversation.version
    return {
        "id": str(conversation.id),
        "document_id": str(version.document_id),
        "document_version_id": str(version.id),
        "title": question_title(first_question) if first_question and is_placeholder(conversation.title) else conversation.title,
        "version_number": version.version_number,
        "created_at": conversation.created_at.isoformat()
        if conversation.created_at
        else None,
    }


def _message_response(message: Any) -> dict[str, Any]:
    document_name = message.conversation.version.document.name
    version_number = message.conversation.version.version_number
    citations = [
        {
            "chunk_id": source.chunk_id,
            "document_id": str(source.document_id),
            "document_version_id": str(source.document_version_id),
            "document_name": document_name,
            "version_number": source.document_version or version_number,
            "page_number": source.page_number,
            "score": source.score,
            "citation": (
                f"{document_name}, Version "
                f"{source.document_version or version_number}, Page {source.page_number}"
            ),
        }
        for source in message.sources
    ]
    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "created_at": message.created_at.isoformat() if message.created_at else None,
        "completed_at": message.completed_at.isoformat()
        if message.completed_at
        else None,
        "sources": citations,
        "citations": citations,
    }


def _generation_inputs(version_id: str) -> tuple[GeminiClient, list[str]]:
    with SessionLocal() as session:
        repository = DocumentRepository(session)
        if repository.get_ready(version_id) is None:
            raise HTTPException(status_code=409, detail="Document is not ready.")
        notes = repository.get_chunk_texts(version_id, limit=20)
    return GeminiClient(), notes


@app.get("/api/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "email_recovery": bool(settings.resend_key and settings.email_from),
        "invite_required": settings.require_invite,
    }


@app.post("/api/conversations", status_code=201)
def create_conversation(request: ConversationCreateRequest) -> dict[str, Any]:
    try:
        with SessionLocal() as session:
            conversation = DocumentRepository(session).create_conversation(
                request.document_version_id,
                title=request.title,
            )
            return _conversation_response(conversation)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Invalid request or resource unavailable.") from error


@app.get("/api/conversations")
def list_conversations(
    document_version_id: Optional[str] = Query(default=None),
) -> list[dict[str, Any]]:
    try:
        with SessionLocal() as session:
            repository = DocumentRepository(session)
            chats = repository.list_conversations(document_version_id)
            questions = repository.first_questions([c.id for c in chats if is_placeholder(c.title)])
            return [_conversation_response(c, questions.get(c.id, "")) for c in chats]
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Invalid request or resource unavailable.") from error


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        repository = DocumentRepository(session)
        conversation = repository.get_conversation(conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation was not found.")
        messages = repository.list_messages(conversation.id)
        first = next((m.content for m in messages if m.role == "user"), "")
        response = _conversation_response(conversation, first)
        response["messages"] = [_message_response(message) for message in messages]
        return response


@app.patch("/api/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, request: ConversationRenameRequest) -> dict[str, str]:
    title = " ".join(request.title.split())
    if not title or "\x00" in title or is_placeholder(title):
        raise HTTPException(status_code=422, detail="Choose a title other than the default chat name.")
    with SessionLocal() as session:
        conversation = DocumentRepository(session).get_conversation(conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation was not found.")
        conversation.title = title
        session.commit()
    return {"title": title}


@app.delete("/api/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str) -> None:
    try:
        with SessionLocal() as session:
            DocumentRepository(session).delete_conversation(conversation_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Invalid request or resource unavailable.") from error


@app.get("/api/documents")
def list_documents() -> list[dict[str, Any]]:
    with SessionLocal() as session:
        return [_document_response(record) for record in DocumentRepository(session).list_documents()]


@app.get("/api/documents/{document_id}/versions")
def list_document_versions(document_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        try:
            versions = DocumentRepository(session).list_versions(document_id)
        except ValueError as error:
            raise HTTPException(status_code=404, detail="Invalid request or resource unavailable.") from error
        if not versions:
            raise HTTPException(status_code=404, detail="Document was not found.")
        return [_document_response(version) for version in versions]


def _asset_response(asset: Any) -> dict[str, Any]:
    version = asset.version
    return {
        "id": str(asset.id),
        "asset_type": asset.asset_type,
        "payload": asset.payload,
        "document_id": str(asset.document_id),
        "document_version_id": str(asset.document_version_id),
        "document_name": version.document.name,
        "version_number": version.version_number,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
    }


@app.get("/api/documents/{document_id}/assets")
def list_document_assets(document_id: str) -> list[dict[str, Any]]:
    try:
        with SessionLocal() as session:
            repository = DocumentRepository(session)
            assets = repository.list_assets(document_id)
            if not assets:
                versions = repository.list_versions(document_id)
                if not versions:
                    raise ValueError("Document version was not found")
            return [_asset_response(asset) for asset in assets]
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Invalid request or resource unavailable.") from error


@app.post("/api/documents", status_code=201)
def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(415, "Only PDF files are supported.")
    if not upload_slot.acquire(blocking=False):
        raise HTTPException(429, "Another PDF is being indexed. Please retry shortly.")
    try:
        limit = settings.max_file_size_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"Maximum PDF size is {settings.max_file_size_mb} MB.")
        filename = file.filename or "uploaded.pdf"
        if len(filename) > 180 or any(ord(c) < 32 for c in filename):
            raise HTTPException(400, "Please use a shorter, valid filename.")
        document_hash = calculate_document_hash(data)
        with SessionLocal() as session:
            existing = DocumentRepository(session).find_by_hash(document_hash)
            if existing and existing.status == "ready":
                if not existing.pdf_data:
                    existing.pdf_data = data
                    session.commit()
                return JSONResponse(_document_response(existing))
        document = process_document(io.BytesIO(data))
        document.filename = filename
        document.pdf_data = data
        chunks = document.chunks or []
        if not chunks or len(chunks) > settings.max_chunks:
            raise HTTPException(413, "Please split this PDF into shorter sections.")
        embeddings = EmbeddingService().embed_documents([chunk.content for chunk in chunks])
        with SessionLocal() as session:
            repository = DocumentRepository(session)
            repository.lock_uploads()
            existing = repository.find_by_hash(document_hash)
            if existing:
                if existing.status == "ready":
                    return JSONResponse(_document_response(existing))
                # Preserve references to legacy failed versions. Regenerate their
                # vectors only if their original ordered text still matches.
                stored = sorted(existing.chunks, key=lambda c: (c.page_number, c.chunk_index))
                if [c.content for c in stored] == [c.content for c in chunks]:
                    existing.pdf_data = data
                    return _document_response(repository.complete(existing.id, embeddings))
                raise HTTPException(409, "This earlier upload used different indexing settings.")
            return _document_response(repository.save(document, embeddings))
    except HTTPException:
        raise
    except FileTooLargeError as error:
        raise HTTPException(413, str(error)) from None
    except PDFIngestionError as error:
        raise HTTPException(400, str(error)) from None
    except Exception:
        raise HTTPException(502, "PDF indexing failed. Please try again.") from None
    finally:
        upload_slot.release()


@app.head("/api/document-versions/{version_id}/file")
def check_document_file(version_id: str) -> Response:
    with SessionLocal() as session:
        if DocumentRepository(session).get_version(version_id) is None:
            raise HTTPException(404, "Document version was not found.")
    return Response(media_type="application/pdf")


@app.get("/api/document-versions/{version_id}/file")
def get_document_file(version_id: str) -> Response:
    with SessionLocal() as session:
        record = DocumentRepository(session).get_version(version_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Document version was not found.")
        pdf_data = record.pdf_data
        if not pdf_data:
            preview = pymupdf.open()
            for stored_page in sorted(record.pages, key=lambda page: page.page_number):
                page = preview.new_page()
                page.insert_textbox(
                    pymupdf.Rect(48, 48, 547, 744),
                    stored_page.content,
                    fontsize=10,
                    lineheight=1.35,
                )
            pdf_data = preview.tobytes(garbage=4, deflate=True)
            preview.close()
        return Response(
            content=pdf_data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(record.filename, safe='')}",
                "Cache-Control": "private, no-store",
            },
        )


@app.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: str) -> None:
    try:
        with SessionLocal() as session:
            DocumentRepository(session).delete(document_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Invalid request or resource unavailable.") from error


@app.post("/api/documents/{document_id}/chat")
def chat(document_id: str, request: ChatRequest) -> StreamingResponse:
    return _stream_chat(request, document_id)


def _stream_chat(
    request: ChatRequest, requested_version_id: Optional[str] = None
) -> StreamingResponse:
    with SessionLocal() as session:
        repository = DocumentRepository(session)
        conversation = repository.get_conversation(request.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation was not found.")
        if requested_version_id is not None:
            requested_version = repository.get_version(requested_version_id)
            if requested_version is None:
                raise HTTPException(
                    status_code=404, detail="Document version was not found."
                )
            if requested_version.document_id != conversation.document_id:
                raise HTTPException(
                    status_code=409,
                    detail="Conversation is not pinned to the requested document.",
                )
        pinned_id = str(conversation.document_version_id)
        pinned_document = repository.get_ready(pinned_id)
        if pinned_document is None:
            raise HTTPException(status_code=409, detail="Document is not ready.")
        history = repository.get_conversation_history(conversation.id)
        conversation_id = str(conversation.id)
        document_version = pinned_document.version_number
        title_headers = {}
        if not history and is_placeholder(conversation.title):
            conversation.title = question_title(request.question)
            title_headers["X-Conversation-Title"] = quote(conversation.title, safe="")
        repository.add_message(
            conversation.id,
            "user",
            request.question,
            status="completed",
            conversation_record=conversation,
        )
    client = GeminiClient()
    answer_service = AnswerService(client)
    intent = answer_service.classify_intent(request.question, history)
    if intent == "CASUAL":
        with SessionLocal() as session:
            assistant_message = DocumentRepository(session).add_message(
                conversation_id,
                "assistant",
                "",
                document_version=document_version,
                status="pending",
            )
        assistant_message_id = str(assistant_message.id)

        def casual_response() -> Iterator[str]:
            emitted = ""
            failed = False
            completed = False
            try:
                for token in answer_service.stream_casual(request.question, history):
                    emitted += token
                    yield token
                completed = True
            except Exception:
                error = "AI response interrupted. Please try again."
                failed = True
                emitted = str(error)
                yield f"\n\n{error}\n"
                with SessionLocal() as session:
                    DocumentRepository(session).update_message(
                        assistant_message_id,
                        content=emitted,
                        status="failed",
                    )
            finally:
                if completed:
                    with SessionLocal() as session:
                        DocumentRepository(session).update_message(
                            assistant_message_id,
                            content=emitted,
                            status="completed",
                        )
                elif not failed:
                    with SessionLocal() as session:
                        DocumentRepository(session).update_message(
                            assistant_message_id,
                            content=emitted or "Response stream interrupted.",
                            status="failed",
                        )

        return StreamingResponse(
            casual_response(),
            media_type="text/plain",
            headers={
                "X-Source-Count": "0",
                "X-Citations": "[]",
                "X-Conversation-Id": conversation_id,
                **title_headers,
            },
        )
    try:
        search_query = answer_service.rewrite_query(request.question, history)
    except GeminiAPIError as error:
        raise HTTPException(status_code=502, detail="AI service unavailable. Please try again.") from error
    with SessionLocal() as session:
        retriever = Retriever(EmbeddingService(), PgVectorStore(session))
        sources = retriever.retrieve(
            search_query,
            version_id=pinned_id,
            k=settings.retrieval_top_k,
        )
    citation_sources = _unique_sources(sources)

    def generate() -> Iterator[str]:
        if not sources:
            with SessionLocal() as session:
                message = DocumentRepository(session).add_message(
                    conversation_id,
                    "assistant",
                    REFUSAL_MESSAGE,
                    document_version=document_version,
                    status="completed",
                )
            yield REFUSAL_MESSAGE
            return
        with SessionLocal() as session:
            assistant_message = DocumentRepository(session).add_message(
                conversation_id,
                "assistant",
                "",
                document_version=document_version,
                status="pending",
            )
        assistant_message_id = str(assistant_message.id)
        emitted = ""
        completed = False
        failed = False
        try:
            for token in answer_service.stream_answer(request.question, sources, history, mode=request.mode):
                emitted += token
                yield token
            completed = True
        except Exception:
            error = "AI response interrupted. Please try again."
            failed = True
            with SessionLocal() as session:
                DocumentRepository(session).update_message(
                    assistant_message_id,
                    content=str(error),
                    status="failed",
                )
            yield f"\n\n{error}\n"
            return
        finally:
            if not completed and not failed:
                with SessionLocal() as session:
                    DocumentRepository(session).update_message(
                        assistant_message_id,
                        content=emitted or "Response stream interrupted.",
                        status="failed",
                    )
        validated = answer_service.validate_answer(emitted)
        with SessionLocal() as session:
            repository = DocumentRepository(session)
            repository.update_message(
                assistant_message_id,
                content=validated,
                status="completed",
            )
            if validated != REFUSAL_MESSAGE:
                message = session.get(MessageRecord, assistant_message.id)
                if message is not None:
                    repository.add_message_sources(message, sources, document_version)
                    session.commit()

    return StreamingResponse(
        generate(),
        media_type="text/plain",
        headers={
            "X-Source-Count": str(len(sources)),
            "X-Citations": json.dumps(
                [
                    {
                        "chunk_id": source.chunk_id,
                        "document_id": source.document_id,
                        "document_version_id": source.document_version_id,
                        "document_name": source.document_name,
                        "version_number": source.version_number,
                        "page_number": source.page_number,
                        "score": source.score,
                        "citation": source.citation,
                    }
                    for source in citation_sources
                ]
            ),
            "X-Conversation-Id": conversation_id,
            **title_headers,
        },
    )


@app.post("/api/conversations/{conversation_id}/messages")
def send_conversation_message(
    conversation_id: str, request: ChatRequest
) -> StreamingResponse:
    if request.conversation_id != conversation_id:
        raise HTTPException(status_code=409, detail="Conversation ID mismatch.")
    return _stream_chat(request)


@app.post("/api/documents/{document_id}/summary")
def summary(document_id: str) -> Any:
    client, notes = _generation_inputs(document_id)
    try:
        result = SummaryService(client).generate(notes)
    except (ValueError, GeminiAPIError) as error:
        raise HTTPException(status_code=502, detail="AI service unavailable. Please try again.") from error
    with SessionLocal() as session:
        DocumentRepository(session).save_asset(document_id, "summary", result.model_dump())
    return result.model_dump()


@app.post("/api/documents/{document_id}/flashcards")
def flashcards(document_id: str, request: FlashcardRequest) -> list[dict[str, Any]]:
    client, notes = _generation_inputs(document_id)
    try:
        cards = FlashcardService(client).generate(notes, request.count)
    except (ValueError, GeminiAPIError) as error:
        raise HTTPException(status_code=502, detail="AI service unavailable. Please try again.") from error
    with SessionLocal() as session:
        DocumentRepository(session).save_asset(
            document_id,
            "flashcards",
            {"flashcards": [card.model_dump() for card in cards]},
        )
    return [card.model_dump() for card in cards]


@app.post("/api/documents/{document_id}/quiz", response_model=Quiz)
def quiz(document_id: str, request: QuizRequest) -> Quiz:
    client, notes = _generation_inputs(document_id)
    try:
        result = QuizService(client).generate(notes, request.count)
    except (ValueError, GeminiAPIError) as error:
        raise HTTPException(status_code=502, detail="AI service unavailable. Please try again.") from error
    with SessionLocal() as session:
        DocumentRepository(session).save_asset(document_id, "quiz", result.model_dump())
    return result


@app.post("/api/documents/{document_id}/quiz/score", response_model=QuizScore)
def score_quiz(document_id: str, request: QuizSubmissionRequest) -> QuizScore:
    with SessionLocal() as session:
        if DocumentRepository(session).get_ready(document_id) is None:
            raise HTTPException(status_code=409, detail="Document is not ready.")
    return QuizService.score(request.quiz, request.answers)


# The production container bundles Vite's output. Keep the API routes first.
static_dir = Path(__file__).resolve().parents[1] / "static"
if static_dir.is_dir():
    app.mount("/", StaticFiles(directory=static_dir, html=True))
