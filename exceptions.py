"""Custom exception hierarchy for CodeLore AI.

Defines dedicated domain exceptions for each layer: Ingestion, Graph,
Semantic/Vector, Retrieval, Agentic, Generation, Reporting, and Providers.
"""


class CodeLoreError(Exception):
    """Base exception for all CodeLore AI errors."""

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | Details: {self.details}"
        return self.message


class ProviderError(CodeLoreError):
    """Raised when an LLM or Embedding provider call fails or returns invalid responses."""
    pass


class SchemaValidationError(CodeLoreError):
    """Raised when structured JSON output fails schema or parsing validation."""
    pass


class DatabaseError(CodeLoreError):
    """Raised when an interaction with the vector store or metadata database fails."""
    pass


class IngestionError(CodeLoreError):
    """Raised during git extraction or diff/AST parsing failure."""
    pass


class GraphError(CodeLoreError):
    """Raised when graph construction, serialization, or traversal fails."""
    pass


class RetrievalError(CodeLoreError):
    """Raised when hybrid retrieval fails to find sufficient entry points or evidence."""
    pass


class ReportGenerationError(CodeLoreError):
    """Raised when repo narrative report generation or hotspot analysis fails."""
    pass
