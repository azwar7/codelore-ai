"""Deterministic offline mock provider for testing, dry-runs, and evaluations."""

import hashlib
import re
from typing import Optional, Type, TypeVar
from pydantic import BaseModel

from .base import LLMProvider

T = TypeVar("T", bound=BaseModel)


class MockProvider(LLMProvider):
    """Deterministic offline provider that extracts rationale directly from commit context."""

    def generate_text(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:
        # Check for PRIMARY MATCH commits first
        primary_matches = re.findall(r"\[PRIMARY MATCH\] Commit `([0-9a-f]{7,40})`\s*\n- \*\*Author\*\*: [^\n]+\n- \*\*Date\*\*: [^\n]+\n- \*\*Message\*\*: ([^\n]+)", prompt)
        all_commits = re.findall(r"(?:Commit `|\[)([0-9a-f]{7,40})(?:`|\])", prompt, re.IGNORECASE)
        all_messages = re.findall(r"(?:- \*\*Message\*\*: |- \[[0-9a-f]{7,10}\] [^:]+: )(.*)", prompt)

        if not all_commits:
            return (
                "Based on the repository commit history, there is no direct evidence or commit explaining "
                "the architectural rationale for this query."
            )

        if primary_matches:
            target_commits = list(reversed([m[0] for m in primary_matches]))[:3]
            target_messages = list(reversed([m[1] for m in primary_matches]))[:3]
        else:
            target_commits = list(reversed(all_commits))[:3]
            target_messages = list(reversed(all_messages))[:3]

        explanation_lines = []
        for chash, msg in zip(target_commits, target_messages):
            explanation_lines.append(
                f"In commit [`{chash[:8]}`], the change was introduced: {msg.strip()}."
            )

        body = " ".join(explanation_lines)
        return (
            f"According to repository institutional memory, this implementation decision was made to resolve "
            f"architectural requirements identified in the git history. {body}"
        )

    def get_embedding(self, text: str) -> list[float]:
        """Generates deterministic pseudo-embedding using SHA-256 hash buckets."""
        h = hashlib.sha256(text.lower().encode("utf-8")).digest()
        # Create 64-dim float vector
        raw = [float(b) / 255.0 for b in h]
        return raw + raw  # 64 dims

    def get_embeddings_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.get_embedding(t) for t in texts]

    def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_instruction: Optional[str] = None,
        temperature: float = 0.1,
        max_retries: int = 3,
    ) -> T:
        # Check schema type
        schema_name = schema.__name__
        if schema_name == "JudgeVerdict":
            has_commits = "Commit `" in prompt or "Evidence #" in prompt
            if has_commits:
                # Find matching commit hash if present
                chash_match = re.search(r"Commit `([0-9a-f]{7,10})`", prompt)
                found_hash = chash_match.group(1) if chash_match else "found"
                return schema(
                    sufficient=True,
                    reason=f"Evidence contains direct commit explanation ({found_hash}).",
                    missing_aspects=[],
                )
            else:
                return schema(
                    sufficient=False,
                    reason="No relevant commits found in retrieved evidence.",
                    missing_aspects=["Context missing"],
                )
        elif schema_name == "RewrittenQuery":
            return schema(
                rewritten_query="leads deletion transaction timeout fix",
                search_focus="Focus on database timeouts and cascade deletions",
            )

        return schema.model_validate({})
