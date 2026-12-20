from types import SimpleNamespace

import pytest

from app.retrieval import embeddings as embedding_module
from app.retrieval.embeddings import EmbeddingService


class FakeGoogleGenerativeAIEmbeddings:
    def __init__(self, **kwargs: object) -> None:
        self.configuration = kwargs
        self.document_calls: list[tuple[list[str], int, str]] = []
        self.query_calls: list[tuple[str, str]] = []
        self.document_batch_sizes: list[int] = []
        self.error: Exception | None = None

    def embed_documents(
        self,
        texts: list[str],
        *,
        batch_size: int,
        task_type: str,
    ) -> list[list[float]]:
        self.document_calls.append((texts, batch_size, task_type))
        self.document_batch_sizes = [
            len(texts[start : start + batch_size])
            for start in range(0, len(texts), batch_size)
        ]
        if self.error:
            raise self.error
        dimensions = int(self.configuration["output_dimensionality"])
        return [[float(index)] * dimensions for index in range(len(texts))]

    def embed_query(self, text: str, *, task_type: str) -> list[float]:
        self.query_calls.append((text, task_type))
        dimensions = int(self.configuration["output_dimensionality"])
        return [1.0] * dimensions


def install_embedding_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> list[FakeGoogleGenerativeAIEmbeddings]:
    instances: list[FakeGoogleGenerativeAIEmbeddings] = []

    def build_embeddings(**kwargs: object) -> FakeGoogleGenerativeAIEmbeddings:
        instance = FakeGoogleGenerativeAIEmbeddings(**kwargs)
        instances.append(instance)
        return instance

    monkeypatch.setattr(
        embedding_module,
        "GoogleGenerativeAIEmbeddings",
        build_embeddings,
    )
    monkeypatch.setattr(
        embedding_module,
        "settings",
        SimpleNamespace(
            gemini_api_key="test-api-key",
            embedding_model="configured-embedding-model",
            embedding_dimensions=3,
        ),
    )
    return instances


def test_document_embeddings_use_configured_model_dimensions_and_task_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances = install_embedding_mock(monkeypatch)
    service = EmbeddingService()

    vectors = service.embed_documents(["first chunk", "second chunk"])

    assert instances[0].configuration == {
        "model": "configured-embedding-model",
        "api_key": "test-api-key",
        "output_dimensionality": 3,
    }
    assert instances[0].document_calls == [
        (["first chunk", "second chunk"], 100, "RETRIEVAL_DOCUMENT")
    ]
    assert vectors.shape == (2, 3)


def test_query_embedding_uses_query_task_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances = install_embedding_mock(monkeypatch)
    service = EmbeddingService()

    vector = service.embed_query("a search question")

    assert instances[0].query_calls == [
        ("a search question", "RETRIEVAL_QUERY")
    ]
    assert vector.shape == (3,)


def test_document_embedding_keeps_langchain_batch_size_for_large_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances = install_embedding_mock(monkeypatch)
    service = EmbeddingService()

    vectors = service.embed_documents([f"chunk {index}" for index in range(205)])

    assert instances[0].document_batch_sizes == [100, 100, 5]
    assert vectors.shape == (205, 3)


def test_missing_api_key_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    install_embedding_mock(monkeypatch)
    monkeypatch.setattr(
        embedding_module,
        "settings",
        SimpleNamespace(
            gemini_api_key=None,
            embedding_model="configured-embedding-model",
            embedding_dimensions=3,
        ),
    )

    with pytest.raises(ValueError, match="GEMINI_API_KEY is not configured"):
        EmbeddingService()


def test_embedding_errors_are_not_suppressed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances = install_embedding_mock(monkeypatch)
    service = EmbeddingService()
    error = RuntimeError("embedding request failed")
    instances[0].error = error

    with pytest.raises(RuntimeError, match="embedding request failed"):
        service.embed_documents(["chunk"])
