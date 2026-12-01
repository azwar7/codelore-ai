"""Persistence for the knowledge graph."""

import json
from pathlib import Path
import networkx as nx

from config import GRAPH_PERSIST_PATH
from exceptions import GraphError


class GraphStore:
    """Handles serialization and deserialization of the NetworkX knowledge graph."""

    @staticmethod
    def save(graph: nx.MultiDiGraph, file_path: Path = GRAPH_PERSIST_PATH) -> None:
        """Serializes the graph to JSON node-link format on disk."""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            # edges='edges' format is compatible with networkx MultiDiGraph
            data = nx.node_link_data(graph, edges="links")
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            raise GraphError(f"Failed to serialize knowledge graph to {file_path}: {e}")

    @staticmethod
    def load(file_path: Path = GRAPH_PERSIST_PATH) -> nx.MultiDiGraph:
        """Loads and reconstructs the NetworkX MultiDiGraph from JSON file."""
        if not file_path.exists():
            raise GraphError(f"Graph persistence file not found at {file_path}")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return nx.node_link_graph(data, directed=True, multigraph=True, edges="links")
        except Exception as e:
            raise GraphError(f"Failed to deserialize knowledge graph from {file_path}: {e}")
