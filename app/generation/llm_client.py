"""LangChain Gemini generation adapter and Google Gemini embedding client."""

import logging
import math
import random
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, Callable, Optional

import httpx
from google.genai.errors import APIError
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError

from app.config import settings
from app.services.structured_output import InvalidStudyOutput

log = logging.getLogger(__name__)
_TRANSPORT_ERRORS = (httpx.TransportError,)
try:
    import httpx2
except ImportError:
    pass
else:
    _TRANSPORT_ERRORS += (httpx2.TransportError,)

class EmptyResponse(Exception):
    """No answer content was received before the model ended the response."""


_OUTPUT_ERRORS = (OutputParserException, InvalidStudyOutput)
_GENERATION_ERRORS = (APIError, ChatGoogleGenerativeAIError, EmptyResponse, *_TRANSPORT_ERRORS)
_MAX_ATTEMPTS = min(3, max(1, settings.max_retries))


def _retry_seconds(error: Exception) -> float | None:
    """Read Google's RetryInfo or a numeric Retry-After without exposing the payload."""
    response = getattr(error, "response", None)
    raw = getattr(response, "headers", {}).get("retry-after")
    data = getattr(error, "details", None)
    if raw is None and isinstance(data, dict):
        details = data.get("error", data)
        if isinstance(details, dict):
            for item in details.get("details", []) or []:
                if isinstance(item, dict) and "retryDelay" in item:
                    raw = str(item["retryDelay"]).removesuffix("s")
                    break
    if raw is None:
        return None
    try:
        delay = float(raw)
    except (ValueError, TypeError):
        return math.inf
    return delay if math.isfinite(delay) and delay >= 0 else math.inf


def _retry(error: Exception, attempt: int, operation: str, *, started: bool = False) -> None:
    # LangChain wraps Google's client errors, including rate limits.
    cause = error.__cause__ if isinstance(error.__cause__, APIError) else error
    code = getattr(cause, "code", None)
    invalid = isinstance(error, _OUTPUT_ERRORS)
    delay = _retry_seconds(cause)
    transient = isinstance(error, (*_TRANSPORT_ERRORS, EmptyResponse)) or code in {408, 500, 502, 503, 504}
    limited = code == 429
    # One repair attempt for bad output. Never restart a visible answer or
    # retry a quota error without a short explicit retry time.
    retry = (
        not started and attempt < _MAX_ATTEMPTS
        and (transient or (limited and delay is not None) or (invalid and attempt == 1))
        and (delay is None or delay <= 10)
    )
    log.warning("AI operation=%s attempt=%d failure=%s status=%s retry=%s",
                operation, attempt, type(error).__name__, code, retry)
    if retry:
        time.sleep(max(delay or 0, 2 ** attempt) + random.uniform(0, 0.5))
        return
    if invalid:
        raise error
    if limited:
        raise GeminiAPIError("AI usage limit reached. Please try again later.", status=429) from error
    if transient:
        raise GeminiAPIError("The Gemini model is temporarily unavailable. Please try again in a moment.",
                             status=503) from error
    raise GeminiAPIError("AI request rejected. Check CHAT_MODEL and model access.") from error


class GeminiAPIError(RuntimeError):
    """A Gemini generation error with a user-facing, actionable message."""

    def __init__(self, message: str, *, status: int = 502):
        super().__init__(message)
        self.status = status


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None):
        key = api_key or settings.gemini_api_key
        if not key:
            raise ValueError("GEMINI_API_KEY is not configured")
        self._model = ChatGoogleGenerativeAI(
            model=settings.chat_model,
            google_api_key=key,
            max_retries=1,
            timeout=25,
        )

    @property
    def model(self) -> ChatGoogleGenerativeAI:
        return self._model

    @staticmethod
    def _request(
        kwargs: dict[str, Any],
    ) -> tuple[list[Any], dict[str, Any]]:
        requested_model = kwargs.pop("model", None)
        if requested_model is not None and requested_model != settings.chat_model:
            raise ValueError(
                f"Requested Gemini model {requested_model!r} does not match "
                f"configured CHAT_MODEL {settings.chat_model!r}"
            )

        contents = kwargs.pop("contents")
        config = kwargs.pop("config", None)
        if kwargs:
            unexpected = ", ".join(sorted(kwargs))
            raise TypeError(f"Unexpected Gemini request options: {unexpected}")
        if not isinstance(contents, str):
            raise TypeError("Gemini text-generation contents must be a string")

        messages: list[Any] = []
        system_instruction = getattr(config, "system_instruction", None)
        if system_instruction:
            messages.append(SystemMessage(content=system_instruction))
        messages.append(HumanMessage(content=contents))

        options: dict[str, Any] = {}
        for name in ("response_mime_type", "response_schema", "max_output_tokens"):
            value = getattr(config, name, None)
            if value is not None:
                options[name] = value
        return messages, options

    @staticmethod
    def _text_from_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return ""
        return "".join(
            block["text"]
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        )

    def _invoke_with_retry(self, operation: Callable[[], Any], name: str = "generate") -> Any:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                return operation()
            except (*_GENERATION_ERRORS, *_OUTPUT_ERRORS) as error:
                _retry(error, attempt, name)
        raise RuntimeError("Gemini generation retry loop exited unexpectedly")

    def invoke_chain(self, chain: Runnable, values: dict[str, Any], *, name: str = "study") -> Any:
        return self._invoke_with_retry(lambda: chain.invoke(values), name)

    def generate(self, **kwargs: Any) -> Any:
        messages, options = self._request(kwargs)
        def invoke():
            response = self._model.invoke(messages, **options)
            text = self._text_from_content(response.content)
            if not text.strip():
                raise EmptyResponse()
            return SimpleNamespace(text=text)

        return self._invoke_with_retry(invoke)

    def stream(self, **kwargs: Any) -> Iterator[Any]:
        messages, options = self._request(kwargs)
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            emitted_text = False
            try:
                for chunk in self._model.stream(messages, **options):
                    # The final chunk can carry only metadata. Never save a
                    # truncated explanation as a completed answer.
                    metadata = getattr(chunk, "response_metadata", {}) or {}
                    if (metadata.get("finish_reason") == "MAX_TOKENS"
                            or metadata.get("normalized_finish_reason") == "length"):
                        raise GeminiAPIError("Response length limit reached. Try a narrower question.")
                    text = self._text_from_content(chunk.content)
                    if text and (emitted_text or text.strip()):
                        emitted_text = True
                        yield SimpleNamespace(text=text)
                if not emitted_text:
                    raise EmptyResponse()
                return
            except _GENERATION_ERRORS as error:
                _retry(error, attempt, "stream", started=emitted_text)
