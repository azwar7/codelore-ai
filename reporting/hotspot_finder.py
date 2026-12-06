"""Hotspot finder detecting heavily revised code symbols to generate starter questions."""

from dataclasses import dataclass
from typing import Any
import networkx as nx

from graph.graph_queries import GraphQueries


@dataclass
class HotspotItem:
    """A heavily modified code symbol with revision count and suggested exploration question."""
    symbol_name: str
    file_path: str
    revision_count: int
    suggested_question: str


class HotspotFinder:
    """Discovers code hotspots from PRECEDES and MODIFIED edges in the knowledge graph."""

    def __init__(self, graph: nx.MultiDiGraph):
        self.queries = GraphQueries(graph)

    def find_hotspots(self, top_n: int = 8) -> list[HotspotItem]:
        """Returns the top N most revised functions with auto-generated archaeological questions."""
        raw_hotspots = self.queries.get_hotspots(top_n=top_n, exclude_module_root=True)
        items: list[HotspotItem] = []

        for h in raw_hotspots:
            name = h["name"]
            fpath = h["file_path"]
            count = h["revision_count"]

            suggested = f"Why was {name} modified {count} times across the project history?"

            items.append(
                HotspotItem(
                    symbol_name=name,
                    file_path=fpath,
                    revision_count=count,
                    suggested_question=suggested,
                )
            )

        return items
