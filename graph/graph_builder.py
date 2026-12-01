"""Knowledge Graph builder using NetworkX MultiDiGraph.

Constructs structural graph with:
- Nodes: Function, File, Commit, Developer
- Edges:
  - AUTHORED (Developer -> Commit)
  - CONTAINS (File -> Function)
  - MODIFIED (Commit -> Function)
  - PRECEDES (Commit_A -> Commit_B for the same function, chronologically)
"""

from collections import defaultdict
from typing import Optional
import networkx as nx

from exceptions import GraphError
from ingestion.models import CommitRecord


class GraphBuilder:
    """Builds a NetworkX MultiDiGraph from extracted git commit records."""

    def __init__(self):
        self.graph = nx.MultiDiGraph()

    def build(self, records: list[CommitRecord]) -> nx.MultiDiGraph:
        """Constructs the complete knowledge graph from chronological commit records."""
        if not records:
            raise GraphError("Cannot build knowledge graph from empty commit records list")

        self.graph.clear()
        # Track function revision history for PRECEDES edges: symbol_id -> list of commit_hash
        symbol_commit_history: dict[str, list[str]] = defaultdict(list)

        for rec in records:
            commit_id = f"commit:{rec.hash}"
            dev_id = f"dev:{rec.author_email or rec.author_name}"

            # 1. Add Commit Node
            self.graph.add_node(
                commit_id,
                type="commit",
                hash=rec.hash,
                author=rec.author_name,
                email=rec.author_email,
                date=rec.date,
                message=rec.message,
                files_changed=rec.files_changed,
            )

            # 2. Add Developer Node & AUTHORED edge
            self.graph.add_node(
                dev_id,
                type="developer",
                name=rec.author_name,
                email=rec.author_email,
            )
            self.graph.add_edge(dev_id, commit_id, key="AUTHORED", type="AUTHORED")

            # 3. Add Files & File->Function CONTAINS edges
            for fpath in rec.files_changed:
                file_id = f"file:{fpath}"
                self.graph.add_node(file_id, type="file", path=fpath)

            # 4. Add Functions, MODIFIED edges, and track chronological succession
            for fc in rec.function_changes:
                symbol_id = f"func:{fc.file_path}::{fc.function_name}"
                file_id = f"file:{fc.file_path}"

                # Ensure function node exists
                if symbol_id not in self.graph:
                    self.graph.add_node(
                        symbol_id,
                        type="function",
                        name=fc.function_name,
                        file_path=fc.file_path,
                    )

                # Ensure CONTAINS edge from File to Function
                if not self.graph.has_edge(file_id, symbol_id, key="CONTAINS"):
                    self.graph.add_edge(file_id, symbol_id, key="CONTAINS", type="CONTAINS")

                # Add MODIFIED edge: commit -> function
                self.graph.add_edge(
                    commit_id,
                    symbol_id,
                    key=f"MODIFIED:{fc.function_name}",
                    type="MODIFIED",
                    change_type=fc.change_type.value,
                    line_start=fc.line_start,
                    line_end=fc.line_end,
                )

                if commit_id not in symbol_commit_history[symbol_id]:
                    symbol_commit_history[symbol_id].append(commit_id)

        # 5. Build PRECEDES edges: commit_t -> commit_{t+1} for the same function
        for symbol_id, commit_chain in symbol_commit_history.items():
            for i in range(len(commit_chain) - 1):
                prev_c = commit_chain[i]
                next_c = commit_chain[i + 1]
                self.graph.add_edge(
                    prev_c,
                    next_c,
                    key=f"PRECEDES:{symbol_id}",
                    type="PRECEDES",
                    symbol=symbol_id,
                )

        return self.graph
