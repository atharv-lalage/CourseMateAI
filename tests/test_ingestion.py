from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from app.ingestion import pdf_loader
from app.ingestion.pdf_loader import (
    FileTooLargeError,
    InvalidPDFError,
    ScannedPDFError,
)
from app.ingestion.chunker import ChunkingConfig, chunk_pages
from app.ingestion.pipeline import (
    DocumentRegistry,
    DuplicateDocumentError,
    process_document,
)
from app.models import DocumentStatus
from app.models import DocumentPage


def make_pdf(*texts: str) -> bytes:
    pdf = pymupdf.open()
    for text in texts:
        page = pdf.new_page()
        if text:
            page.insert_text((72, 72), text)
    return pdf.tobytes()


def install_fake_loader(
    monkeypatch: pytest.MonkeyPatch,
    data: bytes,
    documents: list[SimpleNamespace],
    error: Exception | None = None,
) -> list[SimpleNamespace]:
    instances: list[SimpleNamespace] = []

    class FakeLoader:
        def __init__(self, file_path: str, *, mode: str) -> None:
            instance = SimpleNamespace(path=Path(file_path), mode=mode)
            instances.append(instance)
            self.instance = instance

        def lazy_load(self) -> list[SimpleNamespace]:
            assert self.instance.path.read_bytes() == data
            if error is not None:
                raise error
            return documents

    monkeypatch.setattr(pdf_loader, "PyMuPDFLoader", FakeLoader)
    return instances


def test_extracts_pages_and_tracks_ready_status() -> None:
    document = process_document(BytesIO(make_pdf("first page", "second page")))

    assert document.status == DocumentStatus.READY
    assert [(page.page_number, page.text) for page in document.pages or []] == [
        (1, "first page"),
        (2, "second page"),
    ]
    assert document.chunks
    assert document.chunks[0].id == (
        f"{document.document_hash}-page_1-chunk_0"
    )
    assert document.chunks[0].document_id == document.document_hash
    assert document.chunks[0].content_hash


def test_loader_page_metadata_is_converted_to_one_based_and_temp_file_is_removed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = b"%PDF-test"
    instances = install_fake_loader(
        monkeypatch,
        data,
        [
            SimpleNamespace(page_content=" first page ", metadata={"page": 0}),
            SimpleNamespace(page_content="second page", metadata={"page": 1}),
        ],
    )

    pages = pdf_loader.extract_pages(data)

    assert [(page.page_number, page.text) for page in pages] == [
        (1, "first page"),
        (2, "second page"),
    ]
    assert instances[0].mode == "page"
    assert not instances[0].path.exists()


def test_temp_file_is_removed_when_loader_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = b"%PDF-invalid"
    instances = install_fake_loader(
        monkeypatch,
        data,
        [],
        error=pymupdf.FileDataError("invalid PDF"),
    )

    with pytest.raises(InvalidPDFError, match="could not be opened"):
        pdf_loader.extract_pages(data)

    assert not instances[0].path.exists()


def test_chunk_ids_are_stable_and_page_aware() -> None:
    pages = [DocumentPage(4, "HEADING\n" + ("content " * 100))]
    config = ChunkingConfig(size=400, overlap=50, strategy="heading")

    first = chunk_pages(pages, "doc-id", config)
    second = chunk_pages(pages, "doc-id", config)

    assert [chunk.id for chunk in first] == [chunk.id for chunk in second]
    assert all(chunk.page_number == 4 for chunk in first)
    assert [chunk.chunk_index for chunk in first] == list(range(len(first)))


def test_rejects_duplicate_content_hash() -> None:
    registry = DocumentRegistry()
    data = make_pdf("same content")
    process_document(BytesIO(data), registry)

    with pytest.raises(DuplicateDocumentError):
        process_document(BytesIO(data), registry)


def test_rejects_invalid_and_scanned_pdfs() -> None:
    with pytest.raises(InvalidPDFError, match="empty"):
        process_document(BytesIO(b""))

    with pytest.raises(InvalidPDFError):
        process_document(BytesIO(b"not a pdf"))

    with pytest.raises(ScannedPDFError):
        process_document(BytesIO(make_pdf("")))


def test_rejects_corrupt_pdf_payload() -> None:
    with pytest.raises(InvalidPDFError, match="could not be opened"):
        process_document(BytesIO(b"%PDF-corrupt"))


def test_rejects_oversized_upload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pdf_loader,
        "settings",
        SimpleNamespace(max_file_size_mb=0),
    )

    with pytest.raises(FileTooLargeError, match="Maximum allowed size"):
        process_document(BytesIO(b"%PDF-data"))
