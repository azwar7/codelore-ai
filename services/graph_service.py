"""Graph service for graph topology, node lookup, neighbor traversal, and context resolution."""

from pathlib import Path
from typing import Any, Optional
import networkx as nx

from config import GRAPH_PERSIST_PATH, TARGET_REPO_PATH
from graph.graph_queries import GraphQueries
from graph.graph_store import GraphStore
from reporting.hotspot_finder import HotspotFinder


class GraphService:
    """Manages knowledge graph access, metadata retrieval, node validation, and context extraction."""

    def __init__(self, data_path: Optional[Path] = None, orchestrator: Any = None):
        self.data_path = data_path or GRAPH_PERSIST_PATH
        self.orchestrator = orchestrator
        self._graph: Optional[nx.MultiDiGraph] = None
        self._queries: Optional[GraphQueries] = None
        self._cached_vis_data: Optional[dict[str, Any]] = None

    def _ensure_graph(self) -> nx.MultiDiGraph:
        """Loads and returns the NetworkX knowledge graph."""
        if self.orchestrator is not None and self.orchestrator.graph is not None:
            self._graph = self.orchestrator.graph
            if self._queries is None or self._queries.graph is not self._graph:
                self._queries = GraphQueries(self._graph)
            return self._graph

        if self._graph is None:
            if self.data_path.exists():
                self._graph = GraphStore.load(self.data_path)
            else:
                from orchestrator import CodeLoreOrchestrator
                orch = self.orchestrator or CodeLoreOrchestrator()
                orch.index(force_refresh=False)
                self._graph = orch.graph or nx.MultiDiGraph()
            if self.orchestrator is not None:
                self.orchestrator.graph = self._graph
            self._queries = GraphQueries(self._graph)
        return self._graph

    @property
    def queries(self) -> GraphQueries:
        self._ensure_graph()
        return self._queries  # type: ignore

    def validate_node(self, node_id: str) -> bool:
        """Checks if a node ID exists in the knowledge graph."""
        g = self._ensure_graph()
        return node_id in g

    def get_node(self, node_id: str) -> Optional[dict[str, Any]]:
        """Retrieves comprehensive details for a specific graph node, including its immediate relationships."""
        g = self._ensure_graph()
        if node_id not in g:
            # Try fuzzy match if commit hash was provided without prefix
            if f"commit:{node_id}" in g:
                node_id = f"commit:{node_id}"
            else:
                return None

        node_data = dict(g.nodes[node_id])
        ntype = node_data.get("type", "unknown")

        # Ingoing edges
        in_edges = []
        for u, v, k, d in g.in_edges(node_id, data=True, keys=True):
            in_edges.append({
                "source": u,
                "target": v,
                "type": d.get("type", "EDGE"),
                "change_type": d.get("change_type"),
                "label": d.get("type"),
            })

        # Outgoing edges
        out_edges = []
        for u, v, k, d in g.out_edges(node_id, data=True, keys=True):
            out_edges.append({
                "source": u,
                "target": v,
                "type": d.get("type", "EDGE"),
                "change_type": d.get("change_type"),
                "label": d.get("type"),
            })

        # Connected node IDs
        connected_ids = list(set([e["source"] for e in in_edges] + [e["target"] for e in out_edges]))
        connected_nodes = []
        for cid in connected_ids[:30]:
            if cid in g:
                cdata = g.nodes[cid]
                connected_nodes.append({
                    "id": cid,
                    "type": cdata.get("type", "unknown"),
                    "label": cdata.get("name") or cdata.get("hash", cid[:10]),
                })

        return {
            "id": node_id,
            "type": ntype,
            "data": node_data,
            "in_edges": in_edges,
            "out_edges": out_edges,
            "connected_nodes": connected_nodes,
            "connections_count": len(connected_ids),
        }

    def resolve_node_context(self, node_id: str) -> dict[str, Any]:
        """Extracts focused, rich contextual information for a selected node to augment RAG."""
        g = self._ensure_graph()
        node = self.get_node(node_id)
        if not node:
            return {"node_id": node_id, "found": False}

        ntype = node["type"]
        d = node["data"]
        context_str = ""

        if ntype == "commit":
            chash = d.get("hash", node_id.replace("commit:", ""))
            author = d.get("author", "Unknown")
            date = d.get("date", "")
            msg = d.get("message", "")
            files = d.get("files_changed", [])
            context_str = (
                f"Selected Commit: {chash[:10]}\n"
                f"Author: {author}\n"
                f"Date: {date}\n"
                f"Commit Message: {msg}\n"
                f"Files Changed: {', '.join(files[:6])}"
            )
        elif ntype == "function":
            name = d.get("name", "")
            file_path = d.get("file_path", "")
            history = self.queries.get_function_history(node_id)
            history_summary = []
            for h in history[:5]:
                history_summary.append(f"- Commit {h['commit_hash'][:8]} ({h['date'][:10]}): {h['message'][:60]}")
            context_str = (
                f"Selected Symbol/Function: {name}\n"
                f"Parent File: {file_path}\n"
                f"Recent Modification History ({len(history)} revisions total):\n"
                + ("\n".join(history_summary) if history_summary else "No modification records")
            )
        elif ntype == "file":
            path = d.get("path", "")
            # Find symbols inside this file
            contained_symbols = []
            for out_edge in node["out_edges"]:
                if out_edge["type"] == "CONTAINS":
                    contained_symbols.append(out_edge["target"])
            context_str = (
                f"Selected File: {path}\n"
                f"Contained Symbols ({len(contained_symbols)}): {', '.join(contained_symbols[:8])}"
            )
        elif ntype == "developer":
            name = d.get("name", "")
            email = d.get("email", "")
            context_str = f"Selected Developer: {name} ({email})"

        return {
            "node_id": node_id,
            "type": ntype,
            "found": True,
            "label": d.get("name") or d.get("hash", node_id),
            "summary_text": context_str,
            "details": d,
        }

    def get_counts(self) -> dict[str, int]:
        """Node and edge counts without building the visualization payload."""
        if self._cached_vis_data:
            return self._cached_vis_data["counts"]
        g = self._ensure_graph()
        counts = {
            "total_nodes": g.number_of_nodes(),
            "total_edges": g.number_of_edges(),
            "commits": 0,
            "functions": 0,
            "files": 0,
            "devs": 0,
        }
        type_key = {"commit": "commits", "function": "functions", "file": "files", "developer": "devs"}
        for _, data in g.nodes(data=True):
            key = type_key.get(data.get("type"))
            if key:
                counts[key] += 1
        return counts

    def get_full_graph_data(self) -> dict[str, Any]:
        """Returns structured nodes and links for the web frontend visualization."""
        if self._cached_vis_data:
            return self._cached_vis_data

        g = self._ensure_graph()
        data = nx.node_link_data(g, edges="links")
        raw_nodes = data.get("nodes", [])
        raw_links = data.get("links", [])

        # 1. Chronological commit order
        commit_nodes = [n for n in raw_nodes if n.get("type") == "commit"]
        commit_nodes.sort(key=lambda c: c.get("date", ""))
        commit_order_map = {c["id"]: idx for idx, c in enumerate(commit_nodes)}

        # 2. Intro map
        node_intro_map = {}
        for idx, c in enumerate(commit_nodes):
            node_intro_map[c["id"]] = idx

        for l in raw_links:
            source = l.get("source")
            target = l.get("target")
            ltype = l.get("type")
            if ltype == "MODIFIED" and source in commit_order_map:
                c_idx = commit_order_map[source]
                if target not in node_intro_map or c_idx < node_intro_map[target]:
                    node_intro_map[target] = c_idx

        for l in raw_links:
            source = l.get("source")
            target = l.get("target")
            ltype = l.get("type")
            if ltype == "CONTAINS" and target in node_intro_map:
                f_intro = node_intro_map[target]
                if source not in node_intro_map or f_intro < node_intro_map[source]:
                    node_intro_map[source] = f_intro

        # Timeline commits
        timeline_commits = [
            {
                "index": idx,
                "id": c["id"],
                "hash": c.get("hash", ""),
                "short_hash": c.get("hash", "")[:8],
                "date": c.get("date", ""),
                "author": c.get("author", "unknown"),
                "message": c.get("message", "").splitlines()[0] if c.get("message") else "",
                "full_message": c.get("message", ""),
                "files_changed": c.get("files_changed", []),
                "files_changed_count": len(c.get("files_changed", [])),
            }
            for idx, c in enumerate(commit_nodes)
        ]

        vis_nodes = []
        for n in raw_nodes:
            nid = n.get("id", "")
            ntype = n.get("type", "unknown")
            intro_idx = node_intro_map.get(nid, 0)

            if ntype == "commit":
                chash = n.get("hash", "")[:8]
                msg = n.get("message", "").splitlines()[0] if n.get("message") else ""
                short_msg = msg[:32] + "..." if len(msg) > 32 else msg
                vis_nodes.append({
                    "id": nid,
                    "label": f"[{chash}] {short_msg}",
                    "group": "commit",
                    "introduced_at": commit_order_map.get(nid, 0),
                    "data": {
                        "type": "Commit",
                        "hash": n.get("hash", ""),
                        "author": n.get("author", ""),
                        "date": n.get("date", ""),
                        "message": n.get("message", ""),
                        "files_changed": n.get("files_changed", []),
                    },
                })
            elif ntype == "function":
                vis_nodes.append({
                    "id": nid,
                    "label": n.get("name", "function"),
                    "group": "function",
                    "introduced_at": intro_idx,
                    "data": {
                        "type": "Function",
                        "name": n.get("name", "function"),
                        "file_path": n.get("file_path", ""),
                    },
                })
            elif ntype == "file":
                fpath = n.get("path", "file")
                vis_nodes.append({
                    "id": nid,
                    "label": fpath.split("/")[-1].split("\\")[-1],
                    "group": "file",
                    "introduced_at": intro_idx,
                    "data": {"type": "File", "path": fpath},
                })
            elif ntype == "developer":
                vis_nodes.append({
                    "id": nid,
                    "label": f"{n.get('name', 'Developer')} (Dev)",
                    "group": "developer",
                    "introduced_at": 0,
                    "data": {
                        "type": "Developer",
                        "name": n.get("name", "Developer"),
                        "email": n.get("email", ""),
                    },
                })

        vis_edges = []
        for i, link in enumerate(raw_links):
            ltype = link.get("type", "EDGE")
            source = link.get("source")
            target = link.get("target")
            if ltype == "PRECEDES":
                introduced = commit_order_map.get(target, 0)
            elif ltype == "MODIFIED":
                introduced = commit_order_map.get(source, 0)
            elif ltype == "CONTAINS":
                introduced = max(node_intro_map.get(source, 0), node_intro_map.get(target, 0))
            elif ltype == "AUTHORED":
                introduced = commit_order_map.get(target, 0)
            else:
                introduced = 0
            vis_edges.append({
                "id": f"e_{i}",
                "from": source,
                "to": target,
                "group": ltype,
                "introduced_at": introduced,
            })

        counts = {
            "total_nodes": len(vis_nodes),
            "total_edges": len(vis_edges),
            "commits": sum(1 for n in vis_nodes if n["group"] == "commit"),
            "functions": sum(1 for n in vis_nodes if n["group"] == "function"),
            "files": sum(1 for n in vis_nodes if n["group"] == "file"),
            "devs": sum(1 for n in vis_nodes if n["group"] == "developer"),
        }

        self._cached_vis_data = {
            "nodes": vis_nodes,
            "edges": vis_edges,
            "counts": counts,
            "timeline_commits": timeline_commits,
        }
        return self._cached_vis_data

    def get_suggested_hotspots(self, top_n: int = 6) -> list[dict[str, Any]]:
        """Returns top code hotspots for suggested questions in chat."""
        g = self._ensure_graph()
        finder = HotspotFinder(g)
        hotspots = finder.find_hotspots(top_n=top_n)
        return [
            {
                "symbol_name": h.symbol_name,
                "file_path": h.file_path,
                "revisions": h.revision_count,
                "suggested_question": h.suggested_question,
            }
            for h in hotspots
        ]
