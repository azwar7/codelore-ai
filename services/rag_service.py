"""Reusable Graph RAG service connecting CodeLore orchestrator, retrieval, and action dispatch."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from agentic.retry_controller import AgenticLoopResult, RetryController
from config import MAX_RETRIES
from generation.answer_synthesizer import SYSTEM_INSTRUCTION, AnswerSynthesizer, SynthesizedAnswer
from orchestrator import CodeLoreOrchestrator
from services.graph_service import GraphService


@dataclass
class RAGResult:
    """Consolidated result from RAG execution."""
    query: str
    answer: str
    is_grounded: bool
    is_fallback: bool
    citations: list[str]
    graph_actions: list[dict[str, Any]] = field(default_factory=list)
    evidence_items: list[dict[str, Any]] = field(default_factory=list)
    iteration_logs: list[dict[str, Any]] = field(default_factory=list)


class RAGService:
    """Core reusable Graph RAG service used by both CLI and FastAPI."""

    def __init__(self, orchestrator: Optional[CodeLoreOrchestrator] = None, graph_service: Optional[GraphService] = None):
        self.orchestrator = orchestrator or CodeLoreOrchestrator()
        self.graph_service = graph_service or GraphService()

    def _prepare_enriched_query(
        self,
        question: str,
        selected_node: Optional[dict[str, Any]] = None,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> tuple[str, str]:
        """Combines user question with selected graph node context and recent conversation context."""
        enriched = question.strip()
        context_prefix = ""

        # Node context enrichment
        if selected_node and "id" in selected_node:
            node_ctx = self.graph_service.resolve_node_context(selected_node["id"])
            if node_ctx.get("found"):
                label = node_ctx.get("label", "")
                ntype = node_ctx.get("type", "")
                summary = node_ctx.get("summary_text", "")
                context_prefix = f"Regarding {ntype} '{label}' ({summary}): "
                enriched = f"{label} {question}"

        # Conversation context enrichment if follow-up
        if conversation_context and len(conversation_context) > 0:
            last_turns = conversation_context[-2:]
            history_summary = " ".join([t.get("content", "")[:60] for t in last_turns if t.get("role") == "user"])
            if history_summary and not any(term in question.lower() for term in ["commit", "function", "why", "who"]):
                enriched = f"{history_summary} {enriched}"

        return enriched, context_prefix

    def _extract_graph_actions(
        self,
        citations: list[str],
        evidence_chain: Any,
        selected_node: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Constructs and validates structured graph actions based on retrieved evidence and citations."""
        actions: list[dict[str, Any]] = []
        seen_targets: set[str] = set()

        # 1. Primary actions from valid citations
        for cit in citations:
            clean_hash = cit.strip().lower()
            commit_node_id = f"commit:{clean_hash}"
            if self.graph_service.validate_node(commit_node_id):
                if commit_node_id not in seen_targets:
                    seen_targets.add(commit_node_id)
                    actions.append({
                        "action": "focus_node",
                        "node_id": commit_node_id,
                        "label": f"Commit {clean_hash[:8]}",
                        "reason": "Cited evidence commit",
                    })
                    actions.append({
                        "action": "highlight_node",
                        "node_id": commit_node_id,
                        "color": "#2583FF",
                    })
                    actions.append({
                        "action": "navigate_commit",
                        "commit_hash": clean_hash,
                    })

        # 2. If no citation actions, check primary evidence items
        if not actions and hasattr(evidence_chain, "items"):
            for item in evidence_chain.items[:2]:
                chash = getattr(item, "commit_hash", "")
                if chash:
                    node_id = f"commit:{chash}"
                    if self.graph_service.validate_node(node_id) and node_id not in seen_targets:
                        seen_targets.add(node_id)
                        actions.append({
                            "action": "focus_node",
                            "node_id": node_id,
                            "label": f"Commit {chash[:8]}",
                            "reason": "Primary retrieved commit",
                        })
                        actions.append({
                            "action": "highlight_node",
                            "node_id": node_id,
                            "color": "#2583FF",
                        })
                        actions.append({
                            "action": "navigate_commit",
                            "commit_hash": chash,
                        })

        # 3. Actions for functions or files touched
        if hasattr(evidence_chain, "items"):
            for item in evidence_chain.items[:3]:
                for func in getattr(item, "functions_modified", []):
                    func_nodes = self.graph_service.queries.find_symbol_nodes(func)
                    for fn_id in func_nodes[:1]:
                        if fn_id not in seen_targets and self.graph_service.validate_node(fn_id):
                            seen_targets.add(fn_id)
                            actions.append({
                                "action": "highlight_relationships",
                                "node_id": fn_id,
                                "label": func,
                                "color": "#22D3EE",
                            })

        # 4. If a specific node was selected by the user, ensure it remains highlighted
        if selected_node and "id" in selected_node:
            sid = selected_node["id"]
            if self.graph_service.validate_node(sid):
                actions.append({
                    "action": "highlight_relationships",
                    "node_id": sid,
                    "label": selected_node.get("label", sid),
                    "color": "#38BDF8",
                })

        return actions

    def answer_question(
        self,
        question: str,
        selected_node: Optional[dict[str, Any]] = None,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> RAGResult:
        """Executes full RAG workflow synchronously."""
        self.orchestrator._ensure_ready_for_queries()
        self.orchestrator._ensure_provider()

        search_query, prefix = self._prepare_enriched_query(question, selected_node, conversation_context)

        # 1. Run agentic self-correction loop
        retry_controller = RetryController(
            retriever=self.orchestrator.retriever,
            max_retries=MAX_RETRIES,
        )
        loop_result: AgenticLoopResult = retry_controller.run(search_query)

        # 2. Synthesize answer
        synthesizer = AnswerSynthesizer(provider=self.orchestrator.provider)
        answer: SynthesizedAnswer = synthesizer.synthesize(
            query=f"{prefix}{question}" if prefix else question,
            evidence=loop_result.final_evidence,
            is_fallback=loop_result.honest_fallback,
        )

        # 3. Build structured graph actions
        actions = self._extract_graph_actions(
            citations=answer.citations,
            evidence_chain=loop_result.final_evidence,
            selected_node=selected_node,
        )

        # 4. Evidence list for UI display
        evidence_list = []
        for item in loop_result.final_evidence.items:
            evidence_list.append({
                "commit_hash": item.commit_hash,
                "author": item.author,
                "date": item.date,
                "message": item.message,
                "files_changed": item.files_changed,
                "functions_modified": item.functions_modified,
                "diff_snippet": item.diff_snippet,
            })

        iteration_logs = [
            {
                "iteration": log.iteration,
                "query_used": log.query_used,
                "commits_found": log.commits_found,
                "verdict_sufficient": log.verdict_sufficient,
                "judge_reason": log.judge_reason,
            }
            for log in loop_result.iteration_logs
        ]

        return RAGResult(
            query=question,
            answer=answer.answer,
            is_grounded=answer.is_grounded,
            is_fallback=answer.is_fallback,
            citations=answer.citations,
            graph_actions=actions,
            evidence_items=evidence_list,
            iteration_logs=iteration_logs,
        )

    def stream_answer(
        self,
        question: str,
        selected_node: Optional[dict[str, Any]] = None,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> Iterator[dict[str, Any]]:
        """Yields streaming events for real-time progressive response in SSE."""
        self.orchestrator._ensure_ready_for_queries()
        self.orchestrator._ensure_provider()

        search_query, prefix = self._prepare_enriched_query(question, selected_node, conversation_context)

        yield {
            "type": "status",
            "stage": "retrieval",
            "message": "Traversing knowledge graph & searching git commits...",
        }

        # 1. Self-Correction Loop
        retry_controller = RetryController(
            retriever=self.orchestrator.retriever,
            max_retries=MAX_RETRIES,
        )
        loop_result: AgenticLoopResult = retry_controller.run(search_query)

        yield {
            "type": "status",
            "stage": "synthesis",
            "message": f"Found {len(loop_result.final_evidence.items)} evidence commits. Synthesizing rationale...",
            "iterations": len(loop_result.iteration_logs),
        }

        # 2. Build synthesis prompt
        evidence = loop_result.final_evidence
        query_text = f"{prefix}{question}" if prefix else question

        if evidence.is_empty():
            full_msg = (
                f"**No Institutional Memory Found**\n\n"
                f"After searching the repository history, no commit messages or diffs were found "
                f"that explain: \"{question}\"."
            )
            for word in full_msg.split(" "):
                yield {"type": "token", "content": word + " "}

            yield {
                "type": "done",
                "citations": [],
                "graph_actions": [],
                "is_grounded": True,
                "is_fallback": True,
                "evidence_items": [],
            }
            return

        is_fallback = loop_result.honest_fallback
        synthesizer = AnswerSynthesizer(provider=self.orchestrator.provider)
        prompt = synthesizer.build_prompt(query_text, evidence, is_fallback)

        # 3. Stream tokens
        accumulated_text = []
        for token in self.orchestrator.provider.generate_text_stream(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
        ):
            accumulated_text.append(token)
            yield {"type": "token", "content": token}

        full_raw_text = "".join(accumulated_text)

        val_result = synthesizer.formatter.validate_and_format(full_raw_text, evidence)

        # 5. Graph actions
        actions = self._extract_graph_actions(
            citations=val_result.valid_citations,
            evidence_chain=evidence,
            selected_node=selected_node,
        )

        evidence_list = [
            {
                "commit_hash": item.commit_hash,
                "author": item.author,
                "date": item.date,
                "message": item.message,
                "files_changed": item.files_changed,
                "functions_modified": item.functions_modified,
                "diff_snippet": item.diff_snippet,
            }
            for item in evidence.items
        ]

        yield {
            "type": "done",
            "citations": val_result.valid_citations,
            "graph_actions": actions,
            "is_grounded": val_result.is_grounded,
            "is_fallback": is_fallback,
            "evidence_items": evidence_list,
        }
