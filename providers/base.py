"""Multi-provider LLM gateway abstract base interface and structured output handling."""

from abc import ABC, abstractmethod
import json
import re
from typing import Any, Optional, Type, TypeVar
from pydantic import BaseModel, ValidationError

from exceptions import ProviderError, SchemaValidationError

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Abstract gateway interface for all LLM and Embedding providers."""

    @abstractmethod
    def generate_text(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generates plain text response for a given prompt."""
        pass

    def generate_text_stream(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ):
        """Yields response text progressively. Defaults to natural token/word generator."""
        full_text = self.generate_text(
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        words = full_text.split(" ")
        for i, word in enumerate(words):
            yield word + (" " if i < len(words) - 1 else "")


    @abstractmethod
    def get_embedding(self, text: str) -> list[float]:
        """Generates embedding vector for a single text chunk."""
        pass

    @abstractmethod
    def get_embeddings_batch(self, texts: list[str]) -> list[list[float]]:
        """Generates embedding vectors for a batch of text chunks."""
        pass

    def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_instruction: Optional[str] = None,
        temperature: float = 0.1,
        max_retries: int = 3,
    ) -> T:
        """Generates structured output validated against a Pydantic schema with auto-retry."""
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        full_instruction = (
            f"{system_instruction or ''}\n\n"
            f"CRITICAL: You MUST respond ONLY with valid JSON matching this schema:\n{schema_json}\n"
            f"Do not wrap with markdown backticks or include any explanation outside the JSON."
        ).strip()

        current_prompt = prompt
        last_error = None

        for attempt in range(max_retries):
            raw_response = self.generate_text(
                prompt=current_prompt,
                system_instruction=full_instruction,
                temperature=temperature,
            )
            cleaned_json = extract_json_block(raw_response)

            try:
                parsed_dict = json.loads(cleaned_json)
                return schema.model_validate(parsed_dict)
            except (json.JSONDecodeError, ValidationError) as err:
                last_error = err
                # Feed error back to model for next retry attempt
                current_prompt = (
                    f"{prompt}\n\n"
                    f"Previous attempt produced invalid JSON or failed schema validation: {str(err)}\n"
                    f"Invalid output was:\n{raw_response}\n"
                    f"Please correct the JSON and return valid JSON only."
                )

        raise SchemaValidationError(
            f"Failed to produce valid structured output for {schema.__name__} after {max_retries} attempts: {last_error}"
        )


def extract_json_block(text: str) -> str:
    """Extracts JSON substring from text even if enclosed in markdown code fences."""
    text = text.strip()
    # Strip markdown ```json ... ``` or ``` ... ```
    if text.startswith("```"):
        lines = text.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    # Find first '{' and last '}'
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1]

    return text
