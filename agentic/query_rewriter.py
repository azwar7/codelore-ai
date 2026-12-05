"""Query rewriter for expanding and reformulating search queries on retrieval failure."""

from typing import Optional
from pydantic import BaseModel, Field

from providers.base import LLMProvider
from providers.factory import get_provider


class RewrittenQuery(BaseModel):
    """Structured response containing reformulated search terms."""
    rewritten_query: str = Field(
        description="Reformulated search query focusing on code symbols, error terms, or architectural concepts."
    )
    search_focus: str = Field(
        description="Explanation of the specific technical direction or angle being targeted."
    )


class QueryRewriter:
    """Reformulates queries to improve hybrid retrieval recall."""

    def __init__(self, provider: Optional[LLMProvider] = None):
        self.provider = provider or get_provider()

    def rewrite(
        self,
        original_query: str,
        prior_queries: list[str],
        judge_reason: str,
        missing_aspects: list[str],
    ) -> RewrittenQuery:
        """Generates alternative search terms targeting missing technical evidence."""
        prompt = (
            f"Original Question: \"{original_query}\"\n"
            f"Prior Searches: {prior_queries}\n"
            f"Judge Feedback: {judge_reason}\n"
            f"Missing Aspects: {missing_aspects}\n\n"
            f"Please rewrite the search query to uncover commits that explain the underlying rationale.\n"
            f"Focus on:\n"
            f"- Technical synonyms (e.g. 'timeout', 'concurrency', 'deadlock', 'retry', 'CSP', 'serverless')\n"
            f"- Core function, component, or file keywords\n"
            f"- Git commit prefixes like 'fix', 'refactor', 'perf', or 'feat'\n"
            f"Do not repeat exact prior searches."
        )

        return self.provider.generate_structured(
            prompt=prompt,
            schema=RewrittenQuery,
            system_instruction="You are a senior developer specializing in git history archaeology. Generate precise keyword search queries.",
            temperature=0.3,
        )
