"""Graph traversal and analytical query operations."""

from typing import Any, Optional
import networkx as nx

from exceptions import GraphError


class GraphQueries:
    """Provides analytical and traversal queries on the knowledge graph."""

    def __init__(self, graph: nx.MultiDiGraph):
        self.graph = graph

    def find_symbol_nodes(self, symbol_name: str) -> list[str]:
        """Finds all function/symbol node IDs matching the given name."""
        matches: list[str] = []
        clean_name = symbol_name.strip().lower()
        for node_id, data in self.graph.nodes(data=True):
            if data.get("type") == "function":
                func_name = data.get("name", "").lower()
                if clean_name == func_name or clean_name in func_name:
                    matches.append(node_id)
        return matches

    def get_function_history(self, symbol_query: str) -> list[dict[str, Any]]:
        """Retrieves chronological commit history for a specific function/symbol."""
        target_nodes = self.find_symbol_nodes(symbol_query)
        if not target_nodes:
            # Check if symbol_query is directly a node ID
            if symbol_query in self.graph:
                target_nodes = [symbol_query]
            else:
                return []

        history: list[dict[str, Any]] = []
        seen_commits: set[str] = set()

        for target_node in target_nodes:
            # Find all commits that modified this function (incoming MODIFIED edges)
            for u, v, k, edge_data in self.graph.in_edges(target_node, data=True, keys=True):
                if edge_data.get("type") == "MODIFIED":
                    commit_data = self.graph.nodes.get(u, {})
                    chash = commit_data.get("hash", u.replace("commit:", ""))
                    if chash not in seen_commits:
                        seen_commits.add(chash)
                        history.append({
                            "commit_hash": chash,
                            "date": commit_data.get("date", ""),
                            "author": commit_data.get("author", ""),
                            "message": commit_data.get("message", ""),
                            "change_type": edge_data.get("change_type", "modified"),
                            "line_start": edge_data.get("line_start", 0),
                            "line_end": edge_data.get("line_end", 0),
                            "symbol": target_node,
                        })

        # Sort chronologically by date
        history.sort(key=lambda x: x.get("date", ""))
        return history

    def get_neighbors(self, node_id: str, depth: int = 2) -> dict[str, Any]:
        """Expands outward from node_id up to depth hops across bidirectional connections."""
        if node_id not in self.graph:
            raise GraphError(f"Node '{node_id}' does not exist in graph")

        visited_nodes: set[str] = {node_id}
        current_layer: set[str] = {node_id}

        for _ in range(depth):
            next_layer: set[str] = set()
            for n in current_layer:
                # Outgoing neighbors (exclude developer nodes)
                for succ in self.graph.successors(n):
                    if succ.startswith("dev:"):
                        continue
                    if succ not in visited_nodes:
                        visited_nodes.add(succ)
                        next_layer.add(succ)
                # Incoming predecessors (exclude developer nodes)
                for pred in self.graph.predecessors(n):
                    if pred.startswith("dev:"):
                        continue
                    if pred not in visited_nodes:
                        visited_nodes.add(pred)
                        next_layer.add(pred)
            current_layer = next_layer
            if not current_layer:
                break

        subgraph_nodes = {n: dict(self.graph.nodes[n]) for n in visited_nodes}
        subgraph_edges = []
        for u, v, k, d in self.graph.edges(visited_nodes, data=True, keys=True):
            if v in visited_nodes:
                subgraph_edges.append({"source": u, "target": v, "key": k, **d})

        return {"nodes": subgraph_nodes, "edges": subgraph_edges}

    def get_hotspots(self, top_n: int = 10, exclude_module_root: bool = True) -> list[dict[str, Any]]:
        """Identifies functions with the highest revision count across repo history."""
        function_counts: dict[str, int] = {}

        for u, v, k, data in self.graph.edges(data=True, keys=True):
            if data.get("type") == "MODIFIED":
                target_func = v
                if exclude_module_root and ":[module]" in target_func:
                    continue
                function_counts[target_func] = function_counts.get(target_func, 0) + 1

        sorted_funcs = sorted(function_counts.items(), key=lambda x: x[1], reverse=True)[:top_n]
        hotspots: list[dict[str, Any]] = []

        for symbol_id, count in sorted_funcs:
            node_data = self.graph.nodes.get(symbol_id, {})
            hotspots.append({
                "symbol_id": symbol_id,
                "name": node_data.get("name", symbol_id),
                "file_path": node_data.get("file_path", ""),
                "revision_count": count,
            })

        return hotspots
