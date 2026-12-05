"""LLM Judge for evaluating whether retrieved evidence explains the 'why'."""

from typing import Optional
from pydantic import BaseModel, Field

from providers.base import LLMProvider
from providers.factory import get_provider
from retrieval.evidence_assembler import EvidenceChain


class JudgeVerdict(BaseModel):
    """Structured verdict from the Judge call."""
    sufficient: bool = Field(
        description="True if the evidence chain clearly answers or explains why the code was written this way."
    )
    reason: str = Field(
        description="Detailed explanation of why the evidence is sufficient or what is missing."
    )
    missing_aspects: list[str] = Field(
        default_factory=list,
        description="Specific aspects, symbols, or context that remain unanswered."
    )


class RetrievalJudge:
    """Evaluates whether assembled evidence answers the 'why' question."""

    def __init__(self, provider: Optional[LLMProvider] = None):
        self.provider = provider or get_provider()

    def evaluate(self, query: str, evidence: EvidenceChain) -> JudgeVerdict:
        """Judges the evidence chain against the user query."""
        if evidence.is_empty():
            return JudgeVerdict(
                sufficient=False,
                reason="No evidence items were retrieved for this query.",
                missing_aspects=["All context missing"],
            )

        evidence_text = evidence.format_for_prompt()
        prompt = (
            f"You are an expert software archaeologist and code reviewer.\n"
            f"A developer is asking: \"{query}\"\n\n"
            f"Review the following retrieved git commit evidence chain:\n"
            f"{evidence_text}\n\n"
            f"Determine if this evidence contains an explanation for WHY this decision was made or changed.\n"
            f"- If the commit messages, diffs, or changes directly or strongly explain the rationale, set sufficient=true.\n"
            f"- If the evidence only shows superficial changes without explaining the 'why', or is completely off-topic, set sufficient=false.\n"
        )

        return self.provider.generate_structured(
            prompt=prompt,
            schema=JudgeVerdict,
            system_instruction="You are a strict, impartial judge of software engineering evidence. Validate claims against the provided commits.",
            temperature=0.0,
        )
