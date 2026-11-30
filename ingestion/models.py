"""Domain models for git ingestion and diff parsing."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class ChangeType(str, Enum):
    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"


@dataclass
class DiffHunk:
    """Represents a single unified diff hunk."""
    old_start: int
    old_lines: int
    new_start: int
    new_lines: int
    header: str
    diff_text: str = ""


@dataclass
class FunctionChange:
    """Represents a change to a specific function or code symbol in a commit."""
    commit_hash: str
    file_path: str
    function_name: str
    change_type: ChangeType
    line_start: int = 0
    line_end: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "commit_hash": self.commit_hash,
            "file_path": self.file_path,
            "function_name": self.function_name,
            "change_type": self.change_type.value,
            "line_start": self.line_start,
            "line_end": self.line_end,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FunctionChange":
        return cls(
            commit_hash=data["commit_hash"],
            file_path=data["file_path"],
            function_name=data["function_name"],
            change_type=ChangeType(data["change_type"]),
            line_start=data.get("line_start", 0),
            line_end=data.get("line_end", 0),
        )


@dataclass
class CommitRecord:
    """Structured record of a single git commit."""
    hash: str
    author_name: str
    author_email: str
    date: str
    message: str
    files_changed: list[str] = field(default_factory=list)
    diff_summary: str = ""
    raw_diff: str = ""
    function_changes: list[FunctionChange] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hash": self.hash,
            "author_name": self.author_name,
            "author_email": self.author_email,
            "date": self.date,
            "message": self.message,
            "files_changed": self.files_changed,
            "diff_summary": self.diff_summary,
            "raw_diff": self.raw_diff,
            "function_changes": [fc.to_dict() for fc in self.function_changes],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CommitRecord":
        return cls(
            hash=data["hash"],
            author_name=data["author_name"],
            author_email=data["author_email"],
            date=data["date"],
            message=data["message"],
            files_changed=data.get("files_changed", []),
            diff_summary=data.get("diff_summary", ""),
            raw_diff=data.get("raw_diff", ""),
            function_changes=[
                FunctionChange.from_dict(fc) for fc in data.get("function_changes", [])
            ],
        )
