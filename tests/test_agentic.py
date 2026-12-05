"""Tests for the agentic self-correction loop."""

import pytest
from unittest.mock import MagicMock

from agentic.self_correction import JudgeVerdict, RetrievalJudge
from agentic.query_rewriter import QueryRewriter, RewrittenQuery
from agentic.retry_controller import RetryController
from retrieval.evidence_assembler import EvidenceChain, EvidenceItem


def test_judge_verdict_with_mock_provider():
    mock_provider = MagicMock()
    mock_provider.generate_structured.return_value = JudgeVerdict(
        sufficient=True,
        reason="Commit 87f9cdd directly removes company.delete",
        missing_aspects=[],
    )

    judge = RetrievalJudge(provider=mock_provider)
    chain = EvidenceChain(
        query="Why was company.delete removed?",
        items=[
            EvidenceItem(
                commit_hash="87f9cdd",
                author="Azwar",
                date="2026-09-06",
                message="fix(leads): completely remove company.delete",
            )
        ],
    )
    verdict = judge.evaluate("Why was company.delete removed?", chain)
    assert verdict.sufficient is True
    assert "company.delete" in verdict.reason


def test_retry_controller_immediate_success():
    mock_retriever = MagicMock()
    mock_retriever.retrieve.return_value = EvidenceChain(
        query="Why was company.delete removed?",
        items=[
            EvidenceItem(
                commit_hash="87f9cdd",
                author="Azwar",
                date="2026-09-06",
                message="fix(leads): completely remove company.delete",
            )
        ],
        entry_points=["87f9cdd"],
    )

    mock_judge = MagicMock()
    mock_judge.evaluate.return_value = JudgeVerdict(
        sufficient=True,
        reason="Found explaining commit",
    )

    mock_rewriter = MagicMock()

    controller = RetryController(
        retriever=mock_retriever,
        judge=mock_judge,
        rewriter=mock_rewriter,
        max_retries=3,
    )

    result = controller.run("Why was company.delete removed?")
    assert result.is_sufficient is True
    assert result.honest_fallback is False
    assert result.iterations_count == 1
    assert mock_rewriter.rewrite.call_count == 0


def test_retry_controller_exhaustion_honest_fallback():
    mock_retriever = MagicMock()
    mock_retriever.retrieve.return_value = EvidenceChain(
        query="Unanswerable question",
        items=[],
        entry_points=[],
    )

    mock_judge = MagicMock()
    mock_judge.evaluate.return_value = JudgeVerdict(
        sufficient=False,
        reason="No relevant commits found",
        missing_aspects=["All context"],
    )

    mock_rewriter = MagicMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(
        rewritten_query="reformulated search terms",
        search_focus="broader terms",
    )

    controller = RetryController(
        retriever=mock_retriever,
        judge=mock_judge,
        rewriter=mock_rewriter,
        max_retries=3,
    )

    result = controller.run("Unanswerable question")
    assert result.is_sufficient is False
    assert result.honest_fallback is True
    assert result.iterations_count == 3
    assert mock_rewriter.rewrite.call_count == 2
