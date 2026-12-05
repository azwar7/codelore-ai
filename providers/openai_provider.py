"""OpenAI and OpenAI-compatible provider implementation."""

import json
import os
import urllib.error
import urllib.request
from typing import Any, Optional

from config import OPENAI_MODEL
from exceptions import ProviderError
from .base import LLMProvider


class OpenAIProvider(LLMProvider):
    """Provider for OpenAI and OpenAI-compatible endpoints."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = OPENAI_MODEL,
        embedding_model: str = "text-embedding-3-small",
        base_url: Optional[str] = None,
    ):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ProviderError("OPENAI_API_KEY environment variable is required")
        self.model = model
        self.embedding_model = embedding_model
        self.base_url = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")

    def _post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Executes a JSON POST request to OpenAI API."""
        url = f"{self.base_url}/{endpoint}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                res_bytes = resp.read()
                return json.loads(res_bytes.decode("utf-8"))
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")
            raise ProviderError(
                f"OpenAI API HTTP Error {err.code}: {err.reason}",
                details={"error_body": err_body, "endpoint": endpoint},
            )
        except Exception as err:
            raise ProviderError(f"Failed to communicate with OpenAI API: {err}")

    def generate_text(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens

        res = self._post("chat/completions", payload)
        try:
            return res["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as err:
            raise ProviderError(f"Unexpected response structure from OpenAI: {err}", details=res)

    def get_embedding(self, text: str) -> list[float]:
        payload = {
            "model": self.embedding_model,
            "input": text[:8000],
        }
        res = self._post("embeddings", payload)
        try:
            return res["data"][0]["embedding"]
        except (KeyError, IndexError) as err:
            raise ProviderError(f"Malformed embedding response from OpenAI: {err}", details=res)

    def get_embeddings_batch(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.embedding_model,
            "input": [t[:8000] for t in texts],
        }
        res = self._post("embeddings", payload)
        try:
            return [item["embedding"] for item in res["data"]]
        except (KeyError, TypeError) as err:
            raise ProviderError(f"Malformed batch embedding response: {err}", details=res)
