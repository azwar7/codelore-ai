"""BM25 lexical index for code symbol and commit message retrieval."""

import re
from typing import Any
from rank_bm25 import BM25Plus

from semantic.chunker import CommitChunk


def tokenize_code_and_text(text: str) -> list[str]:
    """Tokenizes text while preserving code symbols, camelCase, and snake_case tokens."""
    raw_tokens = re.findall(r"[A-Za-z0-9_.]+", text.lower())
    sub_tokens: list[str] = []
    for token in raw_tokens:
        sub_tokens.append(token)
        # Split on dot (e.g. company.delete -> company, delete)
        if "." in token:
            sub_tokens.extend([p for p in token.split(".") if p])
        # Split on underscore (e.g. calculate_total -> calculate, total)
        if "_" in token:
            sub_tokens.extend([p for p in token.split("_") if p])
    return sub_tokens


class BM25Indexer:
    """Indexes commit chunks for fast, exact symbol and keyword search."""

    def __init__(self, chunks: list[CommitChunk]):
        self.chunks = chunks
        self.corpus_tokens = [tokenize_code_and_text(c.text) for c in chunks]
        self._vocab: set[str] = set()
        for tokens in self.corpus_tokens:
            self._vocab.update(tokens)
        self.bm25 = BM25Plus(self.corpus_tokens) if self.corpus_tokens else None

    def query(self, query_text: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Queries the index and returns top-k matching chunks with scores."""
        if not self.bm25 or not self.chunks:
            return []

        tokens = tokenize_code_and_text(query_text)
        if not tokens:
            return []

        matching_tokens = [t for t in tokens if t in self._vocab]
        if not matching_tokens:
            return []

        raw_scores = self.bm25.get_scores(tokens)
        max_score = max(raw_scores) if len(raw_scores) > 0 and max(raw_scores) > 0 else 1.0

        top_indices = sorted(range(len(raw_scores)), key=lambda i: raw_scores[i], reverse=True)[:top_k]

        results: list[dict[str, Any]] = []
        for idx in top_indices:
            score = float(raw_scores[idx])
            if score <= 0:
                continue
            chunk = self.chunks[idx]
            results.append({
                "chunk_id": chunk.chunk_id,
                "commit_hash": chunk.commit_hash,
                "text": chunk.text,
                "metadata": chunk.metadata,
                "score": score / max_score if max_score > 0 else 0.0,
                "raw_score": score,
            })

        return results
