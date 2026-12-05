"""Synthesizes human-readable, grounded answers with commit citations."""

from dataclasses import dataclass
from typing import Optional

from providers.base import LLMProvider
from providers.factory import get_provider
from retrieval.evidence_assembler import EvidenceChain
from .citation_formatter import CitationFormatter, GroundingValidationResult


@dataclass
class SynthesizedAnswer:
    """The final synthesized answer with citation metadata and grounding verification."""
    query: str
    answer: str
    is_grounded: bool
    citations: list[str]
    is_fallback: bool


SYSTEM_INSTRUCTION = "You are a precise code archaeologist who explains software engineering history with grounded commit citations."


class AnswerSynthesizer:
    """Generates cited answers explaining the architectural rationale behind code changes."""

    def __init__(self, provider: Optional[LLMProvider] = None):
        self.provider = provider or get_provider()
        self.formatter = CitationFormatter()

    def build_prompt(self, query: str, evidence: EvidenceChain, is_fallback: bool) -> str:
        """Shared prompt for sync synthesis and the streaming path."""
        evidence_text = evidence.format_for_prompt()
        if is_fallback:
            return (
                f"You are CodeLore AI, an institutional memory assistant.\n"
                f"The user asked: \"{query}\"\n\n"
                f"We retrieved the following commits, but our review determined that the git history "
                f"does not clearly explain the 'why' behind this decision.\n\n"
                f"{evidence_text}\n\n"
                f"Please write an honest, transparent answer explaining that the commit history does not "
                f"provide a definitive rationale for this decision. You may briefly mention what adjacent changes "
                f"were observed in the commits, but do NOT speculate or invent reasons. Cite any referenced commit hashes in brackets."
            )
        return (
            f"You are CodeLore AI, an institutional memory assistant.\n"
            f"A developer is asking: \"{query}\"\n\n"
            f"Based strictly on the following chronological git history evidence, explain WHY this was written or changed this way:\n\n"
            f"{evidence_text}\n\n"
            f"Guidelines:\n"
            f"1. Directly explain the rationale, problem, or constraints that drove the decision.\n"
            f"2. You MUST cite the commit hash for every factual claim or change mentioned (e.g. [`87f9cdd`]).\n"
            f"3. Do not invent facts not supported by the commit messages, diffs, or files.\n"
            f"4. Keep the explanation concise, professional, and clear."
        )

    def synthesize(
        self,
        query: str,
        evidence: EvidenceChain,
        is_fallback: bool = False,
    ) -> SynthesizedAnswer:
        """Synthesizes a cited answer from the evidence chain."""
        if evidence.is_empty():
            return SynthesizedAnswer(
                query=query,
                answer=(
                    f"**No Institutional Memory Found**\n\n"
                    f"After searching the repository history, no commit messages or diffs were found "
                    f"that explain: \"{query}\"."
                ),
                is_grounded=True,
                citations=[],
                is_fallback=True,
            )

        raw_response = self.provider.generate_text(
            prompt=self.build_prompt(query, evidence, is_fallback),
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
        )

        val_result = self.formatter.validate_and_format(raw_response, evidence)

        return SynthesizedAnswer(
            query=query,
            answer=val_result.formatted_answer,
            is_grounded=val_result.is_grounded,
            citations=val_result.valid_citations,
            is_fallback=is_fallback,
        )
