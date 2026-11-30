"""Ingestion package for extracting git history and diffs."""

from .models import CommitRecord, FunctionChange, ChangeType, DiffHunk

__all__ = ["CommitRecord", "FunctionChange", "ChangeType", "DiffHunk"]
