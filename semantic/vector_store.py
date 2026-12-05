"""Vector store implementation with ChromaDB and resilient fallback."""

from pathlib import Path
from typing import Any, Optional
import json
import numpy as np

from config import CHROMA_PERSIST_DIR
from exceptions import DatabaseError
from .chunker import CommitChunk


class VectorStore:
    """Vector database wrapper for commit chunks with similarity search."""

    def __init__(self, persist_dir: Path = CHROMA_PERSIST_DIR, collection_name: str = "codelore_commits"):
        self.persist_dir = Path(persist_dir)
        self.collection_name = collection_name
        self.use_chroma = False
        self._chroma_client = None
        self._collection = None

        # Fallback in-memory index
        self._fallback_ids: list[str] = []
        self._fallback_texts: list[str] = []
        self._fallback_metadatas: list[dict[str, Any]] = []
        self._fallback_embeddings: list[list[float]] = []

        self._init_backend()

    def _init_backend(self) -> None:
        """Attempts to initialize ChromaDB; falls back to numpy store if unavailable."""
        try:
            import chromadb
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self._chroma_client = chromadb.PersistentClient(path=str(self.persist_dir))
            self._collection = self._chroma_client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            self.use_chroma = True
        except (ImportError, Exception):
            self.use_chroma = False

    def add_chunks(self, chunks: list[CommitChunk], embeddings: list[list[float]]) -> None:
        """Stores chunks and their corresponding embedding vectors."""
        if not chunks:
            return

        if len(chunks) != len(embeddings):
            raise DatabaseError("Chunks and embeddings lists must be of identical length")

        ids = [c.chunk_id for c in chunks]
        documents = [c.text for c in chunks]
        metadatas = [c.metadata for c in chunks]

        if self.use_chroma and self._collection is not None:
            try:
                self._collection.upsert(
                    ids=ids,
                    documents=documents,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )
                return
            except Exception as e:
                # If collection had different dimension (e.g. switching models), recreate it
                try:
                    self._chroma_client.delete_collection(self.collection_name)
                    self._collection = self._chroma_client.create_collection(
                        name=self.collection_name,
                        metadata={"hnsw:space": "cosine"},
                    )
                    self._collection.upsert(
                        ids=ids,
                        documents=documents,
                        embeddings=embeddings,
                        metadatas=metadatas,
                    )
                    return
                except Exception:
                    self.use_chroma = False

        # In-memory fallback
        for cid, doc, meta, emb in zip(ids, documents, metadatas, embeddings):
            if cid in self._fallback_ids:
                idx = self._fallback_ids.index(cid)
                self._fallback_texts[idx] = doc
                self._fallback_metadatas[idx] = meta
                self._fallback_embeddings[idx] = emb
            else:
                self._fallback_ids.append(cid)
                self._fallback_texts.append(doc)
                self._fallback_metadatas.append(meta)
                self._fallback_embeddings.append(emb)

    def query(self, query_embedding: list[float], top_k: int = 5) -> list[dict[str, Any]]:
        """Queries for the top_k most similar commit chunks."""
        if self.use_chroma and self._collection is not None:
            try:
                res = self._collection.query(
                    query_embeddings=[query_embedding],
                    n_results=top_k,
                    include=["documents", "metadatas", "distances"],
                )
                hits: list[dict[str, Any]] = []
                if res and res.get("ids") and res["ids"][0]:
                    for i, cid in enumerate(res["ids"][0]):
                        dist = res["distances"][0][i] if "distances" in res else 0.0
                        hits.append({
                            "chunk_id": cid,
                            "text": res["documents"][0][i],
                            "metadata": res["metadatas"][0][i],
                            "score": 1.0 - float(dist),  # Cosine similarity
                        })
                return hits
            except Exception:
                self.use_chroma = False

        # Cosine similarity calculation via numpy
        if not self._fallback_embeddings:
            return []

        q_vec = np.array(query_embedding, dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return []

        doc_matrix = np.array(self._fallback_embeddings, dtype=np.float32)
        doc_norms = np.linalg.norm(doc_matrix, axis=1)
        doc_norms[doc_norms == 0] = 1e-9

        scores = np.dot(doc_matrix, q_vec) / (doc_norms * q_norm)
        top_indices = np.argsort(scores)[::-1][:top_k]

        results: list[dict[str, Any]] = []
        for idx in top_indices:
            results.append({
                "chunk_id": self._fallback_ids[idx],
                "text": self._fallback_texts[idx],
                "metadata": self._fallback_metadatas[idx],
                "score": float(scores[idx]),
            })

        return results
