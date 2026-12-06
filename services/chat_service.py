"""Chat service managing multi-turn sessions, RAG execution, and streaming SSE formatting."""

import json
from typing import Any, Iterator, Optional

from services.graph_service import GraphService
from services.rag_service import RAGService
from services.session_service import ChatMessage, ChatSession, SessionService


class ChatService:
    """Coordinates sessions, RAG processing, and SSE streaming for both CLI and browser interfaces."""

    def __init__(
        self,
        session_service: Optional[SessionService] = None,
        rag_service: Optional[RAGService] = None,
        graph_service: Optional[GraphService] = None,
    ):
        self.session_service = session_service or SessionService()
        self.graph_service = graph_service or GraphService()
        self.rag_service = rag_service or RAGService(graph_service=self.graph_service)

    def send_message(
        self,
        message: str,
        session_id: Optional[str] = None,
        selected_node: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Processes a single conversational turn synchronously."""
        session = self.session_service.get_or_create_session(session_id)

        # 1. Store user message
        user_msg = self.session_service.add_message(
            session_id=session.session_id,
            role="user",
            content=message,
            selected_node=selected_node,
        )

        # 2. Extract conversation context
        context = [
            {"role": m.role, "content": m.content}
            for m in session.messages[-5:-1]
        ]

        # 3. Execute RAG
        rag_res = self.rag_service.answer_question(
            question=message,
            selected_node=selected_node,
            conversation_context=context,
        )

        # 4. Store assistant message
        asst_msg = self.session_service.add_message(
            session_id=session.session_id,
            role="assistant",
            content=rag_res.answer,
            citations=rag_res.citations,
            graph_actions=rag_res.graph_actions,
            is_grounded=rag_res.is_grounded,
            is_fallback=rag_res.is_fallback,
            evidence_count=len(rag_res.evidence_items),
            evidence=rag_res.evidence_items,
        )

        return {
            "session_id": session.session_id,
            "user_message": user_msg.to_dict(),
            "message": asst_msg.to_dict(),
            "graph_actions": rag_res.graph_actions,
            "citations": rag_res.citations,
            "evidence": rag_res.evidence_items,
            "is_grounded": rag_res.is_grounded,
            "is_fallback": rag_res.is_fallback,
            "iteration_logs": rag_res.iteration_logs,
        }

    def send_message_stream(
        self,
        message: str,
        session_id: Optional[str] = None,
        selected_node: Optional[dict[str, Any]] = None,
    ) -> Iterator[str]:
        """Yields Server-Sent Events (SSE) for streaming responses."""
        session = self.session_service.get_or_create_session(session_id)

        # 1. Store user message
        self.session_service.add_message(
            session_id=session.session_id,
            role="user",
            content=message,
            selected_node=selected_node,
        )

        # Send initial event with session_id
        init_payload = {
            "type": "init",
            "session_id": session.session_id,
            "session_title": session.title,
        }
        yield f"data: {json.dumps(init_payload)}\n\n"

        context = [
            {"role": m.role, "content": m.content}
            for m in session.messages[-5:-1]
        ]

        accumulated_tokens = []
        final_meta = {}

        for event in self.rag_service.stream_answer(
            question=message,
            selected_node=selected_node,
            conversation_context=context,
        ):
            etype = event.get("type")
            if etype == "token":
                accumulated_tokens.append(event.get("content", ""))
            elif etype == "done":
                final_meta = event

            yield f"data: {json.dumps(event)}\n\n"

        # Record assistant message into session
        full_content = "".join(accumulated_tokens)
        asst_msg = self.session_service.add_message(
            session_id=session.session_id,
            role="assistant",
            content=full_content,
            citations=final_meta.get("citations", []),
            graph_actions=final_meta.get("graph_actions", []),
            is_grounded=final_meta.get("is_grounded", True),
            is_fallback=final_meta.get("is_fallback", False),
            evidence_count=len(final_meta.get("evidence_items", [])),
            evidence=final_meta.get("evidence_items", []),
        )

        completed_payload = {
            "type": "message_saved",
            "message_id": asst_msg.id,
            "session_id": session.session_id,
        }
        yield f"data: {json.dumps(completed_payload)}\n\n"
