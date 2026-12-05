"""Factory for obtaining configured LLM providers."""

import os
from typing import Optional

from config import DEFAULT_PROVIDER
from exceptions import ProviderError
from .base import LLMProvider
from .gemini_provider import GeminiProvider
from .mock_provider import MockProvider
from .openai_provider import OpenAIProvider

_providers: dict[str, LLMProvider] = {}


def get_provider(provider_name: Optional[str] = None) -> LLMProvider:
    """Returns one LLMProvider per process for the configured provider name."""
    choice = (provider_name or os.getenv("CODELORE_PROVIDER") or DEFAULT_PROVIDER).lower()
    cached = _providers.get(choice)
    if cached is not None:
        return cached

    has_gemini = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    has_openai = bool(os.getenv("OPENAI_API_KEY"))

    if choice == "gemini" and has_gemini:
        provider: LLMProvider = GeminiProvider()
    elif choice in ["openai", "openrouter", "groq"] and has_openai:
        provider = OpenAIProvider()
    else:
        provider = MockProvider()

    _providers[choice] = provider
    return provider
