"""Self-correction retry controller coordinating the Retrieve-Judge-Rewrite loop."""

from dataclasses import dataclass, field
from typing import Any, Optional

from config import MAX_RETRIES
from retrieval.evidence_assembler import EvidenceAssembler, EvidenceChain, EvidenceItem
from retrieval.hybrid_retriever import HybridRetriever
from .query_rewriter import QueryRewriter
from .self_correction import JudgeVerdict, RetrievalJudge


@dataclass
class IterationLog:
    """Detailed log for a single iteration in the agentic loop."""
    iteration: int
    query_used: str
    commits_found: list[str]
    verdict_sufficient: bool
    judge_reason: str


@dataclass
class AgenticLoopResult:
    """Result of the complete self-correction agentic loop."""
    query: str
    final_evidence: EvidenceChain
    is_sufficient: bool
    honest_fallback: bool
    iterations_count: int
    iteration_logs: list[IterationLog] = field(default_factory=list)


class RetryController:
    """Coordinates iterative retrieval, LLM judging, and query rewriting."""

    def __init__(
        self,
        retriever: HybridRetriever,
        judge: Optional[RetrievalJudge] = None,
        rewriter: Optional[QueryRewriter] = None,
        max_retries: int = MAX_RETRIES,
    ):
        self.retriever = retriever
        self.judge = judge or RetrievalJudge()
        self.rewriter = rewriter or QueryRewriter()
        self.max_retries = max_retries
        self.assembler = EvidenceAssembler()

    def run(self, query: str) -> AgenticLoopResult:
        """Executes the self-correcting agentic loop."""
        current_query = query
        attempted_queries: list[str] = [query]
        iteration_logs: list[IterationLog] = []

        cumulative_commits_by_hash: dict[str, Any] = {}
        all_entry_points: list[str] = []
        last_verdict: Optional[JudgeVerdict] = None

        for attempt in range(1, self.max_retries + 1):
            # 1. Retrieve evidence with current query
            step_chain = self.retriever.retrieve(current_query)

            # 2. Merge into cumulative evidence
            all_entry_points.extend(step_chain.entry_points)
            for item in step_chain.items:
                if item.commit_hash not in cumulative_commits_by_hash:
                    cumulative_commits_by_hash[item.commit_hash] = item

            # 3. Assemble unified cumulative evidence chain
            cumulative_chain = self.assembler.assemble(
                query=query,
                commit_records_by_hash=cumulative_commits_by_hash,
                entry_points=list(set(all_entry_points)),
            )

            # 4. Judge sufficiency
            verdict = self.judge.evaluate(query, cumulative_chain)
            last_verdict = verdict

            log_entry = IterationLog(
                iteration=attempt,
                query_used=current_query,
                commits_found=[item.commit_hash for item in step_chain.items],
                verdict_sufficient=verdict.sufficient,
                judge_reason=verdict.reason,
            )
            iteration_logs.append(log_entry)

            if verdict.sufficient:
                return AgenticLoopResult(
                    query=query,
                    final_evidence=cumulative_chain,
                    is_sufficient=True,
                    honest_fallback=False,
                    iterations_count=attempt,
                    iteration_logs=iteration_logs,
                )

            # If not sufficient and retries remain, rewrite query
            if attempt < self.max_retries:
                rewrite_res = self.rewriter.rewrite(
                    original_query=query,
                    prior_queries=attempted_queries,
                    judge_reason=verdict.reason,
                    missing_aspects=verdict.missing_aspects,
                )
                current_query = rewrite_res.rewritten_query
                attempted_queries.append(current_query)

        # Retries exhausted -> honest fallback
        final_chain = self.assembler.assemble(
            query=query,
            commit_records_by_hash=cumulative_commits_by_hash,
            entry_points=list(set(all_entry_points)),
        )

        return AgenticLoopResult(
            query=query,
            final_evidence=final_chain,
            is_sufficient=False,
            honest_fallback=True,
            iterations_count=self.max_retries,
            iteration_logs=iteration_logs,
        )
