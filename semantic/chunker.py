"""Commit-level semantic chunker.

Converts structured CommitRecord objects into rich semantic chunks with
structural metadata (touched functions, changed files, author, date).
"""

from dataclasses import dataclass
from typing import Any
import json

from ingestion.models import CommitRecord


@dataclass
class CommitChunk:
    """A semantic text chunk representing a commit with attached metadata."""
    chunk_id: str
    commit_hash: str
    text: str
    metadata: dict[str, Any]


class CommitChunker:
    """Chunks commits into structured text representations for vector embedding and BM25."""

    def create_chunk(self, record: CommitRecord) -> CommitChunk:
        """Transforms a CommitRecord into a rich searchable text chunk."""
        # Gather all distinct function/symbol names modified in this commit
        symbols = sorted(list({fc.function_name for fc in record.function_changes if fc.function_name}))
        files_str = ", ".join(record.files_changed[:8])
        symbols_str = ", ".join(symbols[:12]) if symbols else "None"

        # Construct structured semantic text
        lines = [
            f"Commit: {record.hash[:10]}",
            f"Author: {record.author_name}",
            f"Date: {record.date}",
            f"Message: {record.message}",
            f"Files Changed: {files_str}",
            f"Symbols Touched: {symbols_str}",
            f"Summary: {record.diff_summary}",
        ]
        text = "\n".join(lines)

        metadata = {
            "commit_hash": record.hash,
            "author": record.author_name,
            "date": record.date,
            "symbols": json.dumps(symbols),
            "files": json.dumps(record.files_changed),
            "short_hash": record.hash[:8],
        }

        return CommitChunk(
            chunk_id=f"chunk:{record.hash}",
            commit_hash=record.hash,
            text=text,
            metadata=metadata,
        )

    def chunk_all(self, records: list[CommitRecord]) -> list[CommitChunk]:
        """Chunks a list of CommitRecords."""
        return [self.create_chunk(r) for r in records]
