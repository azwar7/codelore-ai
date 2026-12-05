"""Embedder interface for generating vector representations via LLMProvider."""

from typing import Optional
from providers.base import LLMProvider
from providers.factory import get_provider


class Embedder:
    """Handles text and batch vector embedding operations."""

    def __init__(self, provider: Optional[LLMProvider] = None):
        self.provider = provider or get_provider()

    def embed_text(self, text: str) -> list[float]:
        """Generates embedding for a single string."""
        return self.provider.get_embedding(text)

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generates embeddings for a batch of strings."""
        return self.provider.get_embeddings_batch(texts)
