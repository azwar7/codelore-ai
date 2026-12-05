"""Citation formatting and grounding validator for LLM synthesized answers."""

import re
from dataclasses import dataclass
from typing import Optional

from retrieval.evidence_assembler import EvidenceChain


@dataclass
class GroundingValidationResult:
    """Result of grounding check on synthesized answer."""
    is_grounded: bool
    valid_citations: list[str]
    hallucinated_citations: list[str]
    formatted_answer: str


class CitationFormatter:
    """Extracts, validates, and standardizes commit citations in generated answers."""

    # Matches commit citations like [commit:1234567], [1234567], commit 12345678, `12345678`
    CITATION_REGEX = re.compile(
        r"\[?(?:commit:)?\b([0-9a-f]{7,40})\b\]?",
        re.IGNORECASE,
    )

    def validate_and_format(self, raw_answer: str, evidence: EvidenceChain) -> GroundingValidationResult:
        """Checks every cited commit hash against the evidence chain and cleans formatting."""
        valid_hashes = {h.lower() for h in evidence.get_commit_hashes()}
        # Also store short prefixes (7+ chars)
        short_to_full = {h[:7].lower(): h for h in valid_hashes}

        cited_matches = self.CITATION_REGEX.findall(raw_answer)
        valid_citations: list[str] = []
        hallucinated_citations: list[str] = []

        formatted_answer = raw_answer

        for cite in set(cited_matches):
            cite_lower = cite.lower()
            matched_full_hash = None

            # Check full match
            if cite_lower in valid_hashes:
                matched_full_hash = cite_lower
            else:
                # Check prefix match
                for full_h in valid_hashes:
                    if full_h.startswith(cite_lower) or cite_lower.startswith(full_h[:7]):
                        matched_full_hash = full_h
                        break

            if matched_full_hash:
                valid_citations.append(matched_full_hash[:8])
                # Normalize citation tag in text
                pattern = re.compile(rf"\[?(?:commit:)?\b{re.escape(cite)}\b\]?", re.IGNORECASE)
                formatted_answer = pattern.sub(f"[`{matched_full_hash[:8]}`]", formatted_answer)
            else:
                # Verify if it's really a hex hash and not just a random hex-like word
                if len(cite) >= 7 and all(c in "0123456789abcdefABCDEF" for c in cite):
                    hallucinated_citations.append(cite)

        is_grounded = len(hallucinated_citations) == 0

        return GroundingValidationResult(
            is_grounded=is_grounded,
            valid_citations=sorted(list(set(valid_citations))),
            hallucinated_citations=sorted(list(set(hallucinated_citations))),
            formatted_answer=formatted_answer,
        )
