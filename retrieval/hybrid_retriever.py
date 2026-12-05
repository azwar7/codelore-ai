"""Hybrid retriever combining semantic search, lexical search, and multi-hop graph expansion."""

from typing import Any, Optional
import networkx as nx

from config import MAX_GRAPH_HOPS, TOP_K_RETRIEVAL
from exceptions import RetrievalError
from graph.graph_queries import GraphQueries
from ingestion.models import CommitRecord
from .entry_point_resolver import EntryPointResolver
from .evidence_assembler import EvidenceAssembler, EvidenceChain


class HybridRetriever:
    """Orchestrates seed resolution, graph traversal along PRECEDES/MODIFIED, and evidence assembly."""

    def __init__(
        self,
        resolver: EntryPointResolver,
        graph: nx.MultiDiGraph,
        commit_records: list[CommitRecord],
    ):
        self.resolver = resolver
        self.graph = graph
        self.queries = GraphQueries(graph)
        self.assembler = EvidenceAssembler()
        self.records_by_hash: dict[str, CommitRecord] = {r.hash: r for r in commit_records}

    def retrieve(self, query: str, top_k: int = TOP_K_RETRIEVAL, max_hops: int = MAX_GRAPH_HOPS) -> EvidenceChain:
        """Retrieves an ordered evidence chain by resolving seeds and expanding graph relationships."""
        seeds = self.resolver.resolve(query, top_k=top_k)
        if not seeds:
            return EvidenceChain(query=query, items=[], entry_points=[])

        entry_point_hashes = [s.commit_hash for s in seeds]
        gathered_commits: dict[str, Any] = {}

        # 1. Add direct seed commits (top 5)
        for seed in seeds[:top_k]:
            chash = seed.commit_hash
            if chash in self.records_by_hash:
                rec = self.records_by_hash[chash]
                gathered_commits[chash] = rec

                # 2. Scope PRECEDES history to the exact file and function of this commit
                for fc in rec.function_changes:
                    scoped_id = f"func:{fc.file_path}::{fc.function_name}"
                    history = self.queries.get_function_history(scoped_id)
                    for h_item in history[-max_hops:]:
                        h_hash = h_item["commit_hash"]
                        if h_hash in self.records_by_hash:
                            gathered_commits[h_hash] = self.records_by_hash[h_hash]

        # 3. Assemble chronological evidence chain
        return self.assembler.assemble(
            query=query,
            commit_records_by_hash=gathered_commits,
            entry_points=entry_point_hashes,
        )
