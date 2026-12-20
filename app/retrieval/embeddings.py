"""LangChain Google GenAI embedding adapter."""

import numpy as np
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.config import settings


class EmbeddingService:
    def __init__(self) -> None:
        api_key = settings.gemini_api_key
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured")
        self._embeddings = GoogleGenerativeAIEmbeddings(
            model=settings.embedding_model,
            api_key=api_key,
            output_dimensionality=settings.embedding_dimensions,
        )

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        vectors = self._embeddings.embed_documents(
            texts,
            batch_size=100,
            task_type="RETRIEVAL_DOCUMENT",
        )
        return np.asarray(vectors)

    def embed_query(self, text: str) -> np.ndarray:
        vector = self._embeddings.embed_query(
            text,
            task_type="RETRIEVAL_QUERY",
        )
        return np.asarray(vector)
