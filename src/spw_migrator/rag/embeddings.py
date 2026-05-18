from __future__ import annotations

import logging
from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from ..config import Settings

log = logging.getLogger("spw.embeddings")


class Embedder(Protocol):
    def fit_transform(self, texts: list[str]) -> np.ndarray: ...
    def transform(self, texts: list[str]) -> np.ndarray: ...


class LocalTfidfEmbedder:
    """Fast local fallback. Deterministic and good enough for code retrieval."""

    def __init__(self) -> None:
        self.vectorizer = TfidfVectorizer(token_pattern=r"(?u)[A-Za-z_][A-Za-z_0-9]+", lowercase=False, max_features=50000)

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        matrix = self.vectorizer.fit_transform(texts)
        return matrix.astype(np.float32).toarray()

    def transform(self, texts: list[str]) -> np.ndarray:
        matrix = self.vectorizer.transform(texts)
        return matrix.astype(np.float32).toarray()


class OpenAIEmbedder:
    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAI embeddings")
        self.client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
        self.model = settings.openai_embedding_model

    def _embed(self, texts: list[str]) -> np.ndarray:
        response = self.client.embeddings.create(model=self.model, input=texts)
        return np.array([d.embedding for d in response.data], dtype=np.float32)

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def transform(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)


def make_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "openai":
        try:
            return OpenAIEmbedder(settings)
        except Exception as exc:
            log.warning("OpenAI embeddings unavailable, using local TF-IDF: %s", exc)
    return LocalTfidfEmbedder()
