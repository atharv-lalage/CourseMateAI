"""Exercise real prompts and parsers with no provider or database connections."""

import json
from types import SimpleNamespace

import httpx
import pytest
from google.genai.errors import ClientError, ServerError
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.generation import llm_client
from app.generation.llm_client import GeminiAPIError, GeminiClient
from app.services.flashcard_service import FlashcardService
from app.services.structured_output import InvalidStudyOutput

NOTES = [
    "[Document page 2]\nAverage speed measures the distance covered per unit of time. "
    "Elapsed time runs from departure to arrival. "
    "An additional stop increases the duration of the journey."
]
VALID = json.dumps({"flashcards": [dict(question="What is elapsed time?",
    answer="Time from departure to arrival", explanation="Include stops.", source_pages=[2])]})


@pytest.fixture
def delays(monkeypatch):
    waits = []
    monkeypatch.setattr(llm_client.time, "sleep", waits.append)
    monkeypatch.setattr(llm_client, "_MAX_ATTEMPTS", 3)
    return waits


def scripted(monkeypatch, *responses):
    calls = []

    def respond(prompt, **options):
        response = responses[len(calls)]
        calls.append(options)
        if isinstance(response, Exception):
            raise response
        return AIMessage(content=response)

    monkeypatch.setattr(llm_client, "ChatGoogleGenerativeAI", lambda **kw: RunnableLambda(respond))
    return GeminiClient("dummy"), calls


@pytest.mark.parametrize("first", [
    "invalid JSON", VALID.replace("[2]", "[99]"), httpx.ReadTimeout("private PDF"),
    ServerError(503, {"error": {"message": "private PDF"}}),
])
def test_recovers_and_validates_before_returning(monkeypatch, delays, caplog, first):
    client, calls = scripted(monkeypatch, first, VALID)
    card, = FlashcardService(client).generate(NOTES, 1)
    assert not card.from_excerpt and card.source_pages == [2]
    assert len(calls) == 2 and len(delays) == 1
    assert "FlashcardSet" in caplog.text and "private PDF" not in caplog.text
    assert NOTES[0] not in caplog.text


def test_retry_after_and_transport_share_budget(monkeypatch, delays):
    busy = ClientError(429, {"error": {"details": [{"retryDelay": "5s"}]}})
    client, calls = scripted(monkeypatch, busy, httpx.ConnectError("offline"), VALID)
    assert FlashcardService(client).generate(NOTES, 1)[0].answer
    assert len(calls) == 3 and len(delays) == 2
    assert 5 <= delays[0] < 6 and 4 <= delays[1] < 5


@pytest.mark.parametrize("status,delay", [(429, None), (429, "60s"), (503, "90s")])
def test_long_outage_or_quota_uses_original_text(monkeypatch, delays, status, delay):
    error = ClientError if status == 429 else ServerError
    client, calls = scripted(monkeypatch, error(status, {"error": {
        "details": [{"retryDelay": delay}] if delay else []}}))
    cards = FlashcardService(client).generate(NOTES, 3)
    assert len(calls) == 1 and not delays
    assert len(cards) == 3 and len({c.answer for c in cards}) == 3
    for card in cards:
        assert card.from_excerpt and card.source_pages == [2]
        assert card.question.replace("____", card.answer) == card.explanation
        assert card.explanation in NOTES[0]


def test_no_invented_cards_for_sparse_passage(monkeypatch, delays):
    client, calls = scripted(monkeypatch, "bad", "bad")
    with pytest.raises(InvalidStudyOutput):
        FlashcardService(client).generate(["[Document page 1]\nTiny."], 3)
    assert len(calls) == 2


def test_stream_recovers_before_first_token(monkeypatch, delays):
    attempts = iter([[], [SimpleNamespace(content="complete")]])
    model = SimpleNamespace(stream=lambda *args, **kwargs: next(attempts))
    monkeypatch.setattr(llm_client, "ChatGoogleGenerativeAI", lambda **kw: model)
    assert [c.text for c in GeminiClient("dummy").stream(contents="hello")] == ["complete"]
    assert len(delays) == 1


def test_rejected_credentials_fail_immediately(monkeypatch, delays):
    client, calls = scripted(monkeypatch, ClientError(403, {"error": {"message": "no"}}))
    with pytest.raises(GeminiAPIError, match="Check CHAT_MODEL"):
        FlashcardService(client).generate(NOTES, 3)
    assert len(calls) == 1 and not delays
