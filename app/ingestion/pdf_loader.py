"""Validated, page-aware PDF text extraction."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

import pymupdf
from langchain_community.document_loaders import PyMuPDFLoader

from app.config import settings
from app.models import DocumentPage


class PDFIngestionError(ValueError):
    """Base class for user-correctable PDF upload errors."""


class InvalidPDFError(PDFIngestionError):
    """Raised when an upload is not a readable PDF."""


class FileTooLargeError(PDFIngestionError):
    """Raised when an upload exceeds the configured size limit."""


class ScannedPDFError(PDFIngestionError):
    """Raised when a PDF has no extractable text."""


def read_file_bytes(file: BinaryIO) -> bytes:
    data = file.read(settings.max_file_size_mb * 1024 * 1024 + 1)
    if not data:
        raise InvalidPDFError("The uploaded file is empty.")
    if len(data) > settings.max_file_size_mb * 1024 * 1024:
        raise FileTooLargeError(
            f"File is too large. Maximum allowed size is {settings.max_file_size_mb} MB."
        )
    return data


def extract_pages(data: bytes) -> list[DocumentPage]:
    if not data.startswith(b"%PDF-"):
        raise InvalidPDFError("Only valid PDF files can be uploaded.")

    temporary_path: Path | None = None
    invalid_pdf = False
    try:
        with NamedTemporaryFile(suffix=".pdf", delete=False) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(data)
        try:
            loaded_pages = []
            characters = 0
            loader = PyMuPDFLoader(str(temporary_path), mode="page")
            for page in loader.lazy_load():
                characters += len(page.page_content)
                if len(loaded_pages) >= 100 or characters > 120_000:
                    raise FileTooLargeError(
                        "Please split the PDF into sections of at most 100 pages and 120,000 characters."
                    )
                loaded_pages.append(page)
        except FileTooLargeError:
            raise
        except (pymupdf.FileDataError, ValueError):
            invalid_pdf = True
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    if invalid_pdf:
        raise InvalidPDFError("The uploaded file could not be opened as a PDF.")

    pages = [
        DocumentPage(
            page_number=int(page.metadata["page"]) + 1,
            text=page.page_content.strip(),
        )
        for page in loaded_pages
    ]
    if not pages or not any(page.text for page in pages):
        raise ScannedPDFError(
            "No selectable text was found. This may be a scanned PDF; upload a text-based PDF."
        )
    return pages


def extract_text(file: BinaryIO) -> str:
    """Backward-compatible helper returning all extracted text."""
    return "\n\n".join(page.text for page in extract_pages(read_file_bytes(file)))
