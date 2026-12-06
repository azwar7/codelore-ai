"""Multi-turn conversation session service with disk caching."""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Optional
import uuid

from config import DATA_DIR

SESSIONS_DIR = DATA_DIR / "sessions"


@dataclass
class ChatMessage:
    """A single message turn in the conversation."""
    id: str
    role: str  # "user" | "assistant" | "system"
    content: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    selected_node: Optional[dict[str, Any]] = None
    citations: list[str] = field(default_factory=list)
    graph_actions: list[dict[str, Any]] = field(default_factory=list)
    is_grounded: bool = True
    is_fallback: bool = False
    evidence_count: int = 0
    evidence: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChatMessage":
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            role=data.get("role", "user"),
            content=data.get("content", ""),
            timestamp=data.get("timestamp", datetime.now(timezone.utc).isoformat()),
            selected_node=data.get("selected_node"),
            citations=data.get("citations", []),
            graph_actions=data.get("graph_actions", []),
            is_grounded=data.get("is_grounded", True),
            is_fallback=data.get("is_fallback", False),
            evidence_count=data.get("evidence_count", 0),
            evidence=data.get("evidence", []),
        )


@dataclass
class ChatSession:
    """A multi-turn conversation session."""
    session_id: str
    title: str = "New Conversation"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    messages: list[ChatMessage] = field(default_factory=list)
    active_node: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": [m.to_dict() for m in self.messages],
            "active_node": self.active_node,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChatSession":
        messages = [ChatMessage.from_dict(m) for m in data.get("messages", [])]
        return cls(
            session_id=data.get("session_id", str(uuid.uuid4())),
            title=data.get("title", "New Conversation"),
            created_at=data.get("created_at", datetime.now(timezone.utc).isoformat()),
            updated_at=data.get("updated_at", datetime.now(timezone.utc).isoformat()),
            messages=messages,
            active_node=data.get("active_node"),
        )


class SessionService:
    """Thread-safe session manager with in-memory cache and persistent JSON storage."""

    def __init__(self, storage_dir: Optional[Path] = None):
        self.storage_dir = storage_dir or SESSIONS_DIR
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, ChatSession] = {}
        self._load_all()

    def _get_path(self, session_id: str) -> Path:
        # Sanitize session_id for filesystem safety
        safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))
        return self.storage_dir / f"{safe_id}.json"

    def _load_all(self) -> None:
        """Loads cached sessions from disk."""
        for path in self.storage_dir.glob("*.json"):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    session = ChatSession.from_dict(data)
                    self._sessions[session.session_id] = session
            except Exception:
                continue

    def save_session(self, session: ChatSession) -> None:
        """Saves a session to memory and disk."""
        session.updated_at = datetime.now(timezone.utc).isoformat()
        self._sessions[session.session_id] = session
        path = self._get_path(session.session_id)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(session.to_dict(), f, indent=2)
        except Exception:
            pass

    def create_session(self, title: str = "New Conversation", session_id: Optional[str] = None) -> ChatSession:
        """Creates and stores a new conversation session."""
        sid = session_id or str(uuid.uuid4())[:8]
        session = ChatSession(session_id=sid, title=title)
        self.save_session(session)
        return session

    def get_session(self, session_id: str) -> Optional[ChatSession]:
        """Retrieves a session by ID."""
        if session_id in self._sessions:
            return self._sessions[session_id]
        path = self._get_path(session_id)
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    session = ChatSession.from_dict(data)
                    self._sessions[session.session_id] = session
                    return session
            except Exception:
                return None
        return None

    def get_or_create_session(self, session_id: Optional[str] = None) -> ChatSession:
        """Returns existing session or creates a new one."""
        if session_id:
            existing = self.get_session(session_id)
            if existing:
                return existing
            return self.create_session(session_id=session_id)
        return self.create_session()

    def list_sessions(self) -> list[dict[str, Any]]:
        """Returns sorted list of active sessions (most recently updated first)."""
        sessions = list(self._sessions.values())
        sessions.sort(key=lambda s: s.updated_at, reverse=True)
        return [
            {
                "session_id": s.session_id,
                "title": s.title,
                "created_at": s.created_at,
                "updated_at": s.updated_at,
                "message_count": len(s.messages),
                "last_message": s.messages[-1].content[:60] if s.messages else None,
            }
            for s in sessions
        ]

    def delete_session(self, session_id: str) -> bool:
        """Deletes a session from memory and disk."""
        if session_id in self._sessions:
            del self._sessions[session_id]
        path = self._get_path(session_id)
        if path.exists():
            try:
                path.unlink()
                return True
            except Exception:
                return False
        return True

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        selected_node: Optional[dict[str, Any]] = None,
        citations: Optional[list[str]] = None,
        graph_actions: Optional[list[dict[str, Any]]] = None,
        is_grounded: bool = True,
        is_fallback: bool = False,
        evidence_count: int = 0,
        evidence: Optional[list[dict[str, Any]]] = None,
    ) -> ChatMessage:
        """Appends a message to the specified session."""
        session = self.get_or_create_session(session_id)
        msg_id = str(uuid.uuid4())[:8]
        msg = ChatMessage(
            id=msg_id,
            role=role,
            content=content,
            selected_node=selected_node,
            citations=citations or [],
            graph_actions=graph_actions or [],
            is_grounded=is_grounded,
            is_fallback=is_fallback,
            evidence_count=evidence_count,
            evidence=evidence or [],
        )
        session.messages.append(msg)

        # Auto-generate title from first user message if default
        if session.title == "New Conversation" and role == "user":
            cleaned = content.strip().splitlines()[0]
            session.title = cleaned[:45] + ("..." if len(cleaned) > 45 else "")

        if selected_node:
            session.active_node = selected_node

        self.save_session(session)
        return msg
