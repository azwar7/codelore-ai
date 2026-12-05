"""Hybrid entry point resolver combining BM25 lexical and vector semantic search."""

from dataclasses import dataclass
import json
from typing import Any, Optional

from exceptions import RetrievalError
from semantic.embedder import Embedder
from semantic.vector_store import VectorStore
from .bm25_indexer import BM25Indexer


@dataclass
class ResolvedEntryPoint:
    commit_hash: str
    score: float
    symbols: list[str]
    source: str  # 'hybrid', 'bm25', or 'vector'


class EntryPointResolver:
    """Combines BM25 and Vector search to pinpoint starting seeds in the knowledge graph."""

    def __init__(
        self,
        bm25_indexer: BM25Indexer,
        vector_store: VectorStore,
        embedder: Optional[Embedder] = None,
    ):
        self.bm25_indexer = bm25_indexer
        self.vector_store = vector_store
        self.embedder = embedder

    def resolve(self, query: str, top_k: int = 5) -> list[ResolvedEntryPoint]:
        """Runs hybrid search and resolves top seed commits and symbols."""
        bm25_hits = self.bm25_indexer.query(query, top_k=top_k * 2)

        vector_hits: list[dict[str, Any]] = []
        if self.embedder:
            try:
                q_emb = self.embedder.embed_text(query)
                vector_hits = self.vector_store.query(q_emb, top_k=top_k * 2)
            except Exception:
                # If embedding fails or offline, rely gracefully on BM25
                vector_hits = []

        # Reciprocal Rank Fusion (RRF) with k=60
        rrf_scores: dict[str, float] = {}
        commit_symbols: dict[str, set[str]] = {}
        hit_sources: dict[str, set[str]] = {}

        for rank, hit in enumerate(bm25_hits):
            chash = hit["commit_hash"]
            rrf_scores[chash] = rrf_scores.get(chash, 0.0) + (1.0 / (60 + rank + 1))
            hit_sources.setdefault(chash, set()).add("bm25")
            raw_syms = hit.get("metadata", {}).get("symbols", "[]")
            try:
                syms = json.loads(raw_syms) if isinstance(raw_syms, str) else raw_syms
                commit_symbols.setdefault(chash, set()).update(syms)
            except Exception:
                pass

        for rank, hit in enumerate(vector_hits):
            chash = hit.get("metadata", {}).get("commit_hash", "")
            if not chash:
                continue
            rrf_scores[chash] = rrf_scores.get(chash, 0.0) + (1.0 / (60 + rank + 1))
            hit_sources.setdefault(chash, set()).add("vector")
            raw_syms = hit.get("metadata", {}).get("symbols", "[]")
            try:
                syms = json.loads(raw_syms) if isinstance(raw_syms, str) else raw_syms
                commit_symbols.setdefault(chash, set()).update(syms)
            except Exception:
                pass

        if not rrf_scores:
            return []

        sorted_commits = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        results: list[ResolvedEntryPoint] = []
        for chash, score in sorted_commits:
            srcs = hit_sources.get(chash, set())
            source_label = "hybrid" if len(srcs) > 1 else list(srcs)[0]
            results.append(
                ResolvedEntryPoint(
                    commit_hash=chash,
                    score=score,
                    symbols=sorted(list(commit_symbols.get(chash, set()))),
                    source=source_label,
                )
            )

        return results
